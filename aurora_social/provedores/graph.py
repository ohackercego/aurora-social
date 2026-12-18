# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Cliente do Microsoft Graph do Aurora Social (sem CLI).

Fala direto com https://graph.microsoft.com/v1.0: mensagens, equipes, canais,
contatos e reuniões.

Login: OAuth 2.0 com o fluxo de CÓDIGO DE DISPOSITIVO da Microsoft, dentro do
app. O usuário abre a página da Microsoft, digita o código, e o SSO/MFA
acontecem lá; o app nunca vê a senha. O token vem do endpoint público do
Entra (login.microsoftonline.com), não de nenhuma CLI.

Configuração: o id do cliente (app registrado no Entra) vem da
configuração da conta (campo `client_id`) ou da variável
AURORA_TEAMS_CLIENT_ID. Um cliente público com o fluxo de dispositivo
habilitado não precisa de segredo nem de servidor.

Credenciais: access token + refresh token ficam no arquivo da conta
(0600), e o access token é renovado sozinho pelo refresh token.
"""

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("aurora_social.provedores.graph")

GRAPH = "https://graph.microsoft.com/v1.0"
AUTORIDADE = "https://login.microsoftonline.com/organizations"
ESCOPOS_PADRAO = ("https://graph.microsoft.com/.default",)


class ErroGraph(Exception):
    def __init__(self, status, mensagem):
        super().__init__(mensagem)
        self.status = status


class ClienteGraph:
    """Chamadas ao Graph com OAuth de dispositivo e cache curto."""

    def __init__(self, pasta_sessoes="", client_id="", pedir=None, conta=None,
                 timeout=30):
        self.pasta = pasta_sessoes or "."
        self.client_id = client_id or os.environ.get("AURORA_TEAMS_CLIENT_ID", "")
        # pedir(conta, etapa, erro) -> texto digitado (ou None): abre o
        # diálogo da janela. É por aqui que o usuário vê o código.
        self.pedir = pedir
        self.conta = conta
        self.timeout = timeout
        self._token = ""
        self._expira = 0.0
        self._cache = {}
        self._cache_s = 30

    # ----------------------------------------------------------- credenciais
    def _arquivo(self):
        os.makedirs(self.pasta, exist_ok=True)
        return os.path.join(self.pasta, "graph-%s.json" % (
            getattr(self.conta, "id", "conta")))

    def _guardar(self, dados):
        caminho = self._arquivo()
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(dados, f)
        try:
            os.chmod(caminho, 0o600)
        except OSError:
            pass

    def _ler(self):
        try:
            with open(self._arquivo(), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    # ---------------------------------------------------------------- token
    def _token_valido(self):
        if self._token and time.time() < self._expira:
            return self._token
        dados = self._ler()
        if dados.get("access_token") and dados.get("expira", 0) > time.time():
            self._token = dados["access_token"]
            self._expira = dados["expira"]
            return self._token
        if dados.get("refresh_token"):
            token = self._renovar(dados["refresh_token"])
            if token:
                return token
        return self._entrar() or ""

    def _post_form(self, url, corpo):
        req = urllib.request.Request(
            url, data=urllib.parse.urlencode(corpo).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", "replace")[:400]
            log.warning("token do Graph recusado (%s): %s", exc.code, detalhe)
            return {"erro": detalhe}
        except Exception as exc:               # noqa: BLE001
            log.warning("token do Graph falhou: %s", exc)
            return {"erro": str(exc)}

    def _salvar_resposta(self, resposta, anterior=None):
        anterior = anterior or {}
        if not resposta.get("access_token"):
            return ""
        dados = {
            "access_token": resposta["access_token"],
            "refresh_token": resposta.get("refresh_token")
            or anterior.get("refresh_token", ""),
            "expira": time.time() + float(resposta.get("expires_in", 3600)) - 60,
            "scope": resposta.get("scope", ""),
        }
        self._guardar(dados)
        self._token = dados["access_token"]
        self._expira = dados["expira"]
        return self._token

    def _renovar(self, refresh):
        resposta = self._post_form(AUTORIDADE + "/oauth2/v2.0/token", {
            "client_id": self.client_id, "grant_type": "refresh_token",
            "refresh_token": refresh,
            "scope": " ".join(ESCOPOS_PADRAO)})
        return self._salvar_resposta(resposta, {"refresh_token": refresh})

    def _entrar(self):
        """Fluxo de código de dispositivo, todo dentro do app."""
        if not self.client_id:
            log.warning("Graph: sem client_id (configure o app no Entra)")
            return ""
        pedido = self._post_form(AUTORIDADE + "/oauth2/v2.0/devicecode", {
            "client_id": self.client_id,
            "scope": " ".join(ESCOPOS_PADRAO)})
        if not pedido.get("device_code"):
            log.warning("código de dispositivo falhou: %s",
                        str(pedido.get("erro") or pedido)[:200])
            return ""
        instrucao = ("Para entrar na sua conta Microsoft, abra %s e digite "
                     "o código %s." % (pedido.get("verification_uri"),
                                       pedido.get("user_code")))
        log.info(instrucao)
        if self.pedir is not None:
            # mostra o código no diálogo da janela (o usuário lê com o leitor)
            self.pedir(self.conta, "graph", instrucao)
        intervalo = int(pedido.get("interval", 5))
        fim = time.time() + int(pedido.get("expires_in", 900))
        while time.time() < fim:
            time.sleep(intervalo)
            resposta = self._post_form(AUTORIDADE + "/oauth2/v2.0/token", {
                "client_id": self.client_id,
                "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                "device_code": pedido.get("device_code", "")})
            if resposta.get("access_token"):
                return self._salvar_resposta(resposta)
            erro = str(resposta.get("erro", ""))
            if "authorization_pending" in erro or "slow_down" in erro:
                if "slow_down" in erro:
                    intervalo += 5
                continue
            log.warning("login do Graph encerrado: %s", erro[:200])
            return ""
        return ""

    # -------------------------------------------------------------- HTTP
    def _requisicao(self, metodo, caminho, corpo=None, params=None):
        token = self._token_valido()
        if not token:
            raise ErroGraph(401, "sem login do Graph: entre pela interface")
        url = caminho if caminho.startswith("https://") else GRAPH + caminho
        if params:
            url += "?" + urllib.parse.urlencode(params)
        chave = (metodo, url)
        if metodo == "GET" and chave in self._cache:
            momento, valor = self._cache[chave]
            if time.time() - momento < self._cache_s:
                return valor
        dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        req = urllib.request.Request(
            url, data=dados, method=metodo,
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json",
                     "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                texto = r.read().decode("utf-8") or "{}"
                valor = json.loads(texto) if texto.strip() else {}
        except urllib.error.HTTPError as exc:
            corpo_erro = exc.read().decode("utf-8", "replace")[:500]
            mensagem = corpo_erro
            try:
                mensagem = (json.loads(corpo_erro).get("error") or {}).get(
                    "message") or corpo_erro
            except ValueError:
                pass
            if exc.code == 401:
                self._token = ""
            if exc.code == 429:
                time.sleep(int(exc.headers.get("Retry-After") or 10))
            raise ErroGraph(exc.code, mensagem[:300])
        except Exception as exc:               # noqa: BLE001
            raise ErroGraph(0, str(exc))
        if metodo == "GET":
            self._cache[chave] = (time.time(), valor)
        return valor

    # ----------------------------------------------------- identidade
    def eu(self):
        return self._requisicao("GET", "/me",
                                params={"$select": "id,displayName,mail,userPrincipalName"})

    # --------------------------------------------------------- chats
    def chats(self, limite=50):
        d = self._requisicao(
            "GET", "/me/chats",
            params={"$top": limite, "$expand": "members",
                    "$orderby": "lastMessagePreview/createdDateTime desc"})
        return d.get("value") or []

    def mensagens_do_chat(self, chat_id, limite=50):
        d = self._requisicao(
            "GET", "/me/chats/%s/messages" % chat_id,
            params={"$top": limite})
        return d.get("value") or []

    def enviar_no_chat(self, chat_id, texto):
        corpo = {"body": {"contentType": "text", "content": texto}}
        return self._requisicao("POST", "/me/chats/%s/messages" % chat_id, corpo)

    def responder_no_chat(self, chat_id, mensagem_id, texto):
        corpo = {"body": {"contentType": "text", "content": texto}}
        return self._requisicao(
            "POST", "/me/chats/%s/messages/%s/replies" % (chat_id, mensagem_id),
            corpo)

    def reagir(self, chat_id, mensagem_id, reacao):
        """Reação do Graph (like, heart, laugh, surprised, sad, angry)."""
        corpo = {"reactionType": reacao}
        return self._requisicao(
            "POST", "/me/chats/%s/messages/%s/setReaction" % (chat_id, mensagem_id),
            corpo)

    def apagar_mensagem(self, chat_id, mensagem_id):
        return self._requisicao(
            "DELETE", "/me/chats/%s/messages/%s/softDelete" % (chat_id, mensagem_id))

    # ------------------------------------------------- equipes/canais
    def equipes(self):
        return (self._requisicao("GET", "/me/joinedTeams") or {}).get("value") or []

    def canais(self, equipe_id):
        return (self._requisicao(
            "GET", "/teams/%s/channels" % equipe_id) or {}).get("value") or []

    def mensagens_do_canal(self, equipe_id, canal_id, limite=50):
        return (self._requisicao(
            "GET", "/teams/%s/channels/%s/messages" % (equipe_id, canal_id),
            params={"$top": limite}) or {}).get("value") or []

    def enviar_no_canal(self, equipe_id, canal_id, texto):
        corpo = {"body": {"contentType": "text", "content": texto}}
        return self._requisicao(
            "POST", "/teams/%s/channels/%s/messages" % (equipe_id, canal_id),
            corpo)

    # ------------------------------------------------------ contatos
    def contatos(self):
        return (self._requisicao("GET", "/me/contacts") or {}).get("value") or []

    def buscar_pessoas(self, texto):
        params = {"$search": '"%s"' % texto,
                  "$select": "id,displayName,mail,userPrincipalName"}
        return (self._requisicao("GET", "/users", params=params) or {}).get(
            "value") or []

    # ------------------------------------------------------ reuniões
    def reuniao_da_url(self, url_reuniao):
        url = ("/me/onlineMeetings?$filter=%s" % urllib.parse.quote(
            "JoinWebUrl eq '%s'" % url_reuniao))
        return (self._requisicao("GET", url) or {}).get("value") or []

    def criar_reuniao(self, assunto, inicio, fim):
        corpo = {"subject": assunto,
                 "startDateTime": inicio, "endDateTime": fim}
        return self._requisicao("POST", "/me/onlineMeetings", corpo)

    def eventos_do_calendario(self, inicio, fim, limite=50):
        params = {"$top": limite,
                  "$filter": "start/dateTime ge '%s' and end/dateTime le '%s'"
                             % (inicio, fim),
                  "$orderby": "start/dateTime"}
        return (self._requisicao("GET", "/me/events", params=params) or {}).get(
            "value") or []

    # ------------------------------------------------ mais do Teams/Graph
    def equipe(self, equipe_id):
        return self._requisicao("GET", "/teams/%s" % equipe_id)

    def canal(self, equipe_id, canal_id):
        return self._requisicao("GET", "/teams/%s/channels/%s"
                                % (equipe_id, canal_id))

    def mensagem_do_chat(self, chat_id, mensagem_id):
        return self._requisicao("GET", "/me/chats/%s/messages/%s"
                                % (chat_id, mensagem_id))

    def anexos_da_mensagem(self, chat_id, mensagem_id):
        d = self.mensagem_do_chat(chat_id, mensagem_id) or {}
        return d.get("attachments") or [], d.get("hostedContents") or []

    def marcar_chat_lido(self, chat_id):
        corpo = {"lastMessageReadDateTime": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        return self._requisicao(
            "POST", "/me/chats/%s/markChatReadForUser" % chat_id, corpo)

    def membros_do_chat(self, chat_id):
        return (self._requisicao("GET", "/me/chats/%s/members" % chat_id) or {}).get(
            "value") or []

    def criar_chat(self, membros_ids, topico=""):
        membros = [{"@odata.type": "#microsoft.graph.aadUserConversationMember",
                    "roles": ["owner"],
                    "user@odata.bind": "https://graph.microsoft.com/v1.0/users('%s')" % m}
                   for m in membros_ids]
        corpo = {"chatType": "oneOnOne" if len(membros_ids) == 1 else "group",
                 "members": membros}
        if topico and len(membros_ids) > 1:
            corpo["topic"] = topico
        return self._requisicao("POST", "/chats", corpo)


def _json(texto):
    try:
        return json.loads((texto or "").strip())
    except ValueError:
        return None
