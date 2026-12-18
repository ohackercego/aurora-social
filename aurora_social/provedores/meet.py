# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor Google Meet pela Google Meet REST API v2 (oficial).

Autenticação: OAuth 2.0 com PKCE pelo navegador do sistema. O usuário entra
com a própria conta (pessoal, profissional, educacional ou institucional) e
o MFA/SSO acontece lá, no Google, nunca aqui: o app só recebe o código de
autorização no laço local. O refresh token fica no banco de sessões da
conta, com permissão restrita do usuário.

A API v2 cobre a GESTÃO das reuniões (spaces), membros (convites) e o
histórico (conferenceRecords: participantes, gravações, transcrições e
notas). Ela NÃO transmite áudio nem vídeo: a chamada em si é aberta no
navegador (motor de chamada local, WebRTC do próprio Meet), e a UI do
Aurora controla entrada/saída e dispositivos.

Configuração (uma vez): um projeto no Google Cloud com a Meet API ativa e
um cliente OAuth "Desktop" (sem cobrança: a Meet API é gratuita). O id do
cliente vem da tela de contas ou da variável AURORA_MEET_CLIENT_ID.
"""

import base64
import hashlib
import http.server
import json
import logging
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.provedores.base import Provedor

log = logging.getLogger("aurora_social.provedores.meet")

AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://meet.googleapis.com/v2"
ESCOPOS = [
    # criar/gerenciar reuniões e ver o histórico delas
    "https://www.googleapis.com/auth/meetings.space.created",
    # ler os registros das reuniões em que o usuário participou
    "https://www.googleapis.com/auth/meetings.space.readonly",
]


def _agora():
    return time.time()


class Cotas:
    """Controle local de chamadas à API.

    A Meet API tem limite por minuto e por projeto; estourar devolve 429.
    Aqui conta as chamadas do minuto e espera antes de estourar, além de
    respeitar o Retry-After quando o servidor pediu pausa.
    """

    def __init__(self, por_minuto=60):
        self.por_minuto = por_minuto
        self._marcas = []
        self._lock = threading.Lock()
        self.pausa_ate = 0.0

    def esperar(self):
        with self._lock:
            agora = _agora()
            if agora < self.pausa_ate:
                time.sleep(self.pausa_ate - agora)
                agora = _agora()
            self._marcas = [m for m in self._marcas if agora - m < 60]
            if len(self._marcas) >= self.por_minuto:
                time.sleep(60 - (agora - self._marcas[0]) + 0.5)
                agora = _agora()
                self._marcas = [m for m in self._marcas if agora - m < 60]
            self._marcas.append(agora)

    def pausar(self, segundos):
        with self._lock:
            self.pausa_ate = max(self.pausa_ate, _agora() + segundos)


class _ReceptorOAuth(http.server.BaseHTTPRequestHandler):
    """Recebe o redirecionamento do Google no laço local."""

    codigo = None
    erro = None

    def do_GET(self):                                     # noqa: N802
        consulta = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        _ReceptorOAuth.codigo = (consulta.get("code") or [None])[0]
        _ReceptorOAuth.erro = (consulta.get("error") or [None])[0]
        corpo = ("<html><body><h2>Pode voltar ao Aurora Social.</h2>"
                 "<p>Esta janela pode ser fechada.</p></body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *args):
        pass


class ProvedorMeet(Provedor):
    """Google Meet: reuniões, convites, histórico e chamada no navegador."""

    servico = "meet"
    # a chamada em si abre no navegador; a API não carrega áudio
    suporta_chamadas = True

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 client_id="", abrir_navegador=None, motor=None,
                 client_secret=""):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = Path(pasta_sessoes or ".")
        self.client_id = client_id or os.environ.get("AURORA_MEET_CLIENT_ID", "")
        # O Google pode exigir o segredo na troca do token mesmo em cliente
        # Desktop (ele avisa "client_secret is missing"). Em app instalado o
        # segredo não é segredo de verdade: o PKCE é a proteção real.
        self.client_secret = (client_secret
                              or os.environ.get("AURORA_MEET_CLIENT_SECRET", ""))
        # escopos colados pelo usuário (padrão: os da Meet REST API v2)
        self.escopos = list(ESCOPOS)
        self._abrir = abrir_navegador or webbrowser.open
        # MotorNavegador (Chrome oculto + CDP) quando a janela injeta um:
        # é ele que segura a chamada e responde aos botões do Aurora.
        self.motor = motor
        self._rodando = False
        self._thread = None
        self._lock = threading.Lock()
        self._cotas = Cotas()
        self._token = {"access": "", "expira": 0.0}
        self._cache = {}          # via->(momento, corpo) do GET
        self._cache_s = 60

    # ------------------------------------------------------- credenciais
    def _arquivo_token(self):
        self.pasta_sessoes.mkdir(parents=True, exist_ok=True)
        return self.pasta_sessoes / ("meet-%s.json" % self.conta.id)

    def _guardar_token(self, dados):
        f = self._arquivo_token()
        f.write_text(json.dumps(dados), encoding="utf-8")
        try:                                     # só o dono lê
            os.chmod(f, 0o600)
        except OSError:
            pass

    def _ler_token(self):
        try:
            return json.loads(self._arquivo_token().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    # ------------------------------------------------------ ciclo de vida
    def iniciar(self):
        if self._rodando:
            return
        self._rodando = True
        self._thread = threading.Thread(target=self._acompanhar,
                                       name="meet-%s" % self.conta.id,
                                       daemon=True)
        self._thread.start()

    def _acompanhar(self):
        dados = self._ler_token()
        if dados and dados.get("refresh_token"):
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()
            return
        if not self.client_id:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "Falta o id de cliente OAuth do Google (Configurações > Contas)"))
            return
        self.barramento.publicar(ev.EstadoConta(
            self.conta.id, ev.PRECISA_LOGIN, "Entrando no Google (navegador)"))
        if self._entrar_pelo_navegador():
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()

    def parar(self):
        self._rodando = False
        self._thread = None

    # -------------------------------------------------------------- OAuth
    def _entrar_pelo_navegador(self, timeout=300):
        """Abre o navegador no login do Google e recebe o código no laço local.

        O MFA/SSO é do Google, feito na página dele. PKCE: o code_verifier
        fica só aqui; o Google recebe o desafio S256.
        """
        servidor = http.server.HTTPServer(("127.0.0.1", 0), _ReceptorOAuth)
        porta = servidor.server_address[1]
        redirect = "http://127.0.0.1:%d" % porta
        verifier = secrets.token_urlsafe(64)
        desafio = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        estado = secrets.token_urlsafe(16)
        params = {
            "client_id": self.client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "scope": " ".join(self.escopos),
            "code_challenge": desafio,
            "code_challenge_method": "S256",
            "state": estado,
            "access_type": "offline",
            "prompt": "consent",
        }
        url = AUTORIZAR + "?" + urllib.parse.urlencode(params)
        _ReceptorOAuth.codigo = _ReceptorOAuth.erro = None
        thread = threading.Thread(target=servidor.handle_request, daemon=True)
        thread.start()
        log.info("abrindo o login do Google no navegador")
        self._abrir(url)
        thread.join(timeout)
        servidor.server_close()
        if _ReceptorOAuth.erro or not _ReceptorOAuth.codigo:
            log.warning("login cancelado ou sem código (%s)", _ReceptorOAuth.erro)
            return False
        return self._trocar_codigo(_ReceptorOAuth.codigo, redirect, verifier)

    def _trocar_codigo(self, codigo, redirect, verifier):
        campos = {
            "code": codigo, "client_id": self.client_id,
            "redirect_uri": redirect, "grant_type": "authorization_code",
            "code_verifier": verifier,
        }
        if self.client_secret:
            campos["client_secret"] = self.client_secret
        corpo = urllib.parse.urlencode(campos).encode()
        dados = self._post_form(TOKEN, corpo)
        if not dados or not dados.get("access_token"):
            return False
        self._guardar_token({
            "access_token": dados["access_token"],
            "refresh_token": dados.get("refresh_token", ""),
            "expira": _agora() + float(dados.get("expires_in", 3600)) - 60,
        })
        return True

    @staticmethod
    def _post_form(url, corpo):
        req = urllib.request.Request(
            url, data=corpo,
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # o corpo do erro diz o motivo exato (invalid_grant,
            # redirect_uri_mismatch, invalid_client...) - sem ele fica adivinhando
            detalhe = exc.read().decode("utf-8", "replace")[:400]
            log.warning("token do Google falhou: HTTP %s: %s", exc.code, detalhe)
            return None
        except Exception as exc:                 # noqa: BLE001
            log.warning("token do Google falhou: %s", exc)
            return None

    def _access_token(self):
        with self._lock:
            if self._token["access"] and _agora() < self._token["expira"]:
                return self._token["access"]
            dados = self._ler_token()
            if not dados:
                return ""
            if dados.get("expira", 0) > _agora() and dados.get("access_token"):
                self._token = {"access": dados["access_token"],
                               "expira": dados["expira"]}
                return dados["access_token"]
            if not dados.get("refresh_token"):
                return ""
            corpo = urllib.parse.urlencode({
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": dados["refresh_token"],
                "grant_type": "refresh_token",
            }).encode() if self.client_secret else urllib.parse.urlencode({
                "client_id": self.client_id,
                "refresh_token": dados["refresh_token"],
                "grant_type": "refresh_token",
            }).encode()
            novo = self._post_form(TOKEN, corpo)
            if not novo or not novo.get("access_token"):
                return ""
            dados["access_token"] = novo["access_token"]
            dados["expira"] = _agora() + float(novo.get("expires_in", 3600)) - 60
            self._guardar_token(dados)
            self._token = {"access": dados["access_token"],
                           "expira": dados["expira"]}
            return dados["access_token"]

    # -------------------------------------------------------------- HTTP
    def _requisicao(self, metodo, caminho, corpo=None):
        """Chamada à Meet API com cota, cache curto e tratamento de 429."""
        chave = (metodo, caminho)
        if metodo == "GET":
            guardado = self._cache.get(chave)
            if guardado and _agora() - guardado[0] < self._cache_s:
                return guardado[1]
        token = self._access_token()
        if not token:
            log.warning("sem token válido do Google")
            return None
        self._cotas.esperar()
        url = API + caminho
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(
            url, data=dados, method=metodo,
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json"})
        for tentativa in (1, 2):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    resposta = json.loads(r.read().decode("utf-8") or "{}")
                if metodo == "GET":
                    self._cache[chave] = (_agora(), resposta)
                return resposta
            except urllib.error.HTTPError as exc:
                if exc.code == 429 and tentativa == 1:
                    espera = int(exc.headers.get("Retry-After") or 30)
                    self._cotas.pausar(espera)
                    continue
                if exc.code == 401:
                    self._token = {"access": "", "expira": 0.0}
                log.warning("Meet API %s %s -> %s", metodo, caminho, exc.code)
                return None
            except Exception as exc:            # noqa: BLE001
                log.warning("Meet API %s %s falhou: %s", metodo, caminho, exc)
                return None
        return None

    # --------------------------------------------------------- reuniões
    def criar_reuniao(self, titulo=""):
        """POST /v2/spaces: cria a reunião ABERTA (sem sala de espera).

        accessType OPEN = quem tem o link entra sem pedir para participar,
        como as salas do Discord/WhatsApp/Telegram. O Meet aplica o padrão
        da organização quando o campo vai vazio (TRUSTED, com moderação).
        """
        corpo = {"config": {"accessType": "OPEN"}}
        return self._requisicao("POST", "/spaces", corpo)

    def codigo_do_link(self, link):
        """Extrai o código (abc-defg-hij) de um link do Meet."""
        import re
        achado = re.search(r"meet\.google\.com/([a-z]{3}-[a-z]{4}-[a-z]{3})",
                           link or "")
        return achado.group(1) if achado else ""

    def link_da_conversa(self, conversa_id):
        """O link da reunião guardado na conversa (space:...)."""
        if conversa_id.startswith("space:"):
            return "https://meet.google.com/" + conversa_id[6:]
        return conversa_id

    def abrir_chamada(self, conversa_id):
        """Abre a chamada no motor de navegador oculto (o Meet faz o áudio).

        A REST API não carrega mídia; a chamada é a página real do Meet, com
        microfone, câmera, dispositivos, tela, chat, legendas, reações,
        participantes e mão levantada nativos, controlados pelo Aurora.
        """
        link = self.link_da_conversa(conversa_id)
        if self.motor is not None:
            self.motor.abrir(link)
        else:
            self._abrir(link)
        return link

    # chamadas por link: o item "Criar link" do menu cria a reunião pela API
    # e abre no navegador; "Entrar por link" só abre o que o usuário colou.
    @property
    def suporta_chamada_por_link(self):
        return True

    def criar_link_de_chamada(self, video=False):
        """(link, erro). Cria o space na API e devolve o link do Meet."""
        dados = self.criar_reuniao()
        link = (dados or {}).get("meetingUri") or ""
        if not link:
            return "", "Não consegui criar a reunião (confira o login do Google)."
        codigo = self.codigo_do_link(link)
        salvo = self._ler_token() or {}
        if codigo:
            salvo["ultimo_space"] = codigo
            self._guardar_token(salvo)
        return link, ""

    def entrar_chamada_por_link(self, codigo, video=False, microfone="",
                                saida=""):
        """Abre a reunião no navegador. `codigo` pode ser o link inteiro ou
        só o código abc-defg-hij."""
        texto = (codigo or "").strip()
        if texto and "meet.google.com" not in texto:
            texto = "https://meet.google.com/" + texto
        if not texto:
            return
        self._abrir(texto)

    def encerrar(self, space_id):
        """POST /v2/{space}:endActiveConference: encerra a reunião ativa."""
        return self._requisicao("POST", "/%s:endActiveConference" % self._nome_do_space(space_id), {})

    # ------------------------------------- 100% dos recursos da Meet API v2
    # spaces (consultar/atualizar) e members (convidar/alterar/remover)
    @staticmethod
    def _nome_do_space(space_id):
        """'spaces/{id}' com um 'spaces/' so (a API recusa o dobro com 404)."""
        nome = str(space_id or "").strip("/")
        while nome.startswith("spaces/spaces/"):
            nome = "spaces/" + nome[len("spaces/spaces/"):]
        return nome if nome.startswith("spaces/") else "spaces/" + nome

    def obter_space(self, space_id):
        return self._requisicao("GET", "/%s" % self._nome_do_space(space_id))

    def atualizar_space(self, space_id, config=None):
        """PATCH /v2/spaces/{id}: muda accessType, entryPointAccess,
        moderation etc. (com updateMask nos campos enviados)."""
        corpo = {"config": config or {}}
        campos = ",".join("config." + k for k in (config or {}))
        return self._requisicao(
            "PATCH", "/%s?updateMask=%s" % (self._nome_do_space(space_id), campos), corpo)

    def membros(self, space_id):
        return self._requisicao("GET", "/%s/members" % self._nome_do_space(space_id))

    def convidar_membro(self, space_id, email, papel=""):
        """Cria o membro do space (convite por e-mail).

        O único papel que a API aceita é COHOST (ou nenhum): aí o papel
        do usuário é decidido ao entrar na reunião.
        """
        corpo = {"email": email}
        if papel:
            corpo["role"] = papel
        return self._requisicao(
            "POST", "/%s/members" % self._nome_do_space(space_id), corpo)

    def alterar_membro(self, space_id, membro, papel):
        nome = membro if "/" in str(membro) else "%s/members/%s" % (
            self._nome_do_space(space_id), membro)
        return self._requisicao(
            "PATCH", "/%s?updateMask=role" % nome, {"role": papel})

    def remover_membro(self, space_id, membro):
        nome = membro if "/" in str(membro) else "%s/members/%s" % (
            self._nome_do_space(space_id), membro)
        return self._requisicao("DELETE", "/%s" % nome)

    def convidar_membros_em_lote(self, space_id, membros):
        """POST spaces/{id}/members:batchUpdate: [{email, role}, ...]."""
        return self._requisicao(
            "POST", "/%s/members:batchUpdate" % self._nome_do_space(space_id),
            {"requests": [{"member": {"email": m.get("email"),
                                      **({"role": m["role"]} if m.get("role") else {})}}
                          for m in membros]})

    # conferenceRecords: listar/consultar e filtrar por space ou por data
    def historico(self, filtro="", limite=25):
        caminho = "/conferenceRecords"
        params = []
        if filtro:
            params.append("filter=" + urllib.parse.quote(filtro))
        if limite:
            params.append("pageSize=%d" % limite)
        if params:
            caminho += "?" + "&".join(params)
        return self._requisicao("GET", caminho)

    def registro(self, nome):
        """Um conferenceRecord (nome completo 'conferenceRecords/...')."""
        return self._requisicao("GET", "/%s" % nome.lstrip("/"))

    @staticmethod
    def _id_do_registro(conference_id):
        """Só o id do conferenceRecord (sem 'conferenceRecords/' dobrado)."""
        return str(conference_id or "").strip("/").split("/")[-1]

    def participantes(self, conference_id):
        return self._requisicao(
            "GET", "/conferenceRecords/%s/participants" % self._id_do_registro(conference_id))

    def sessoes_do_participante(self, conference_id, participant_id):
        return self._requisicao(
            "GET", "/conferenceRecords/%s/participants/%s/participantSessions"
            % (self._id_do_registro(conference_id), participant_id))

    def gravacoes(self, conference_id):
        return self._requisicao(
            "GET", "/conferenceRecords/%s/recordings" % self._id_do_registro(conference_id))

    def transcricoes(self, conference_id):
        return self._requisicao(
            "GET", "/conferenceRecords/%s/transcripts" % self._id_do_registro(conference_id))

    def entradas_da_transcricao(self, conference_id, transcript_id):
        return self._requisicao(
            "GET", "/conferenceRecords/%s/transcripts/%s/entries"
            % (self._id_do_registro(conference_id), transcript_id))

    # -------------------------------------------------- interface Provedor
    def atualizar_conversas(self):
        conversas = []
        dados = self.historico() or {}
        for r in dados.get("conferenceRecords") or []:
            cid = "space:" + str(r.get("space") or r.get("name") or "")
            conv = Conversa(conta_id=self.conta.id, id=cid,
                            nome=r.get("space") or cid, servico="meet",
                            tipo="grupo",
                            data=_iso_epoch(r.get("startTime")))
            conversas.append(conv)
        # a reunião em andamento (se a página do Meet estiver aberta) entra
        # como conversa ativa para o botão "entrar" funcionar
        salvo = self._ler_token() or {}
        if salvo.get("ultimo_space"):
            cid = "space:" + salvo["ultimo_space"]
            if not any(c.id == cid for c in conversas):
                conversas.insert(0, Conversa(
                    conta_id=self.conta.id, id=cid, nome=salvo["ultimo_space"],
                    servico="meet", tipo="grupo", data=_agora()))
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def carregar_mensagens(self, conversa_id, limite=50):
        entradas = []
        nome = conversa_id[6:] if conversa_id.startswith("space:") else conversa_id
        registro = self._requisicao("GET", "/conferenceRecords")
        for r in (registro or {}).get("conferenceRecords") or []:
            if r.get("space") != nome:
                continue
            dados = self.participantes(r["name"])
            for p in (dados or {}).get("participants") or []:
                entradas.append(Mensagem(
                    conta_id=self.conta.id, conversa_id=conversa_id,
                    id=str(p.get("name")), autor="Meet",
                    data=_iso_epoch(p.get("earliestStartTime")),
                    texto="%s entrou na reunião" % (
                        (p.get("signedinUser") or {}).get("displayName")
                        or (p.get("anonymousUser") or {}).get("displayName")
                        or p.get("phoneUser", {}).get("displayName") or "Alguém"),
                ))
            break
        entradas.sort(key=lambda m: m.data)
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, entradas[-limite:]))

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        # não há chat pela API: o chat acontece dentro da chamada no navegador
        self.barramento.publicar(ev.EnvioFalhou(
            self.conta.id, conversa_id,
            "O Meet não tem envio de texto pela API; use o chat da chamada"))

    def marcar_como_lida(self, conversa_id):
        return


def _iso_epoch(valor):
    if not valor:
        return 0.0
    import datetime
    try:
        return datetime.datetime.fromisoformat(
            str(valor).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0
