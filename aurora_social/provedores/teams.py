# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor Microsoft Teams usando a CLI Rust oficial osodevops/ms-teams-cli.

A CLI é um processo externo independente: este provedor NUNCA reescreve,
copia ou reaproveita o código dela. Toda a comunicação é por subprocesso
com ``--output json`` (o envelope {"success", "data", "error"} documentado).

Por que esta CLI: ela cobre responder, reagir, apagar, reuniões (criar,
listar, link de entrada, presença), administração de equipes/canais/membros,
anexos, presença, notificações e webhooks.

O que NENHUMA CLI de usuário faz: chamada de áudio/vídeo (o Teams exige APIs
de bot/aplicação). A chamada é aberta no navegador (motor oculto do Aurora,
controlado por CDP); aqui ficam a criação da reunião e o link de entrada.

Conta pessoal: o Graph/IC3 (base da CLI) só aceita conta institucional
(work/school). Conta pessoal (Teams Free) entra pela página real do Teams
no navegador: Ferramentas > Microsoft Teams > Entrar com conta pessoal.

Configuração (uma vez):
    auth login --device-code     # conta institucional (work/school)
Depois o Aurora reusa a sessão que a CLI guarda no cofre do sistema.
"""

import json
import logging
import os
import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.provedores.base import Provedor

log = logging.getLogger("aurora_social.provedores.teams")

# Sem janela de console no Windows: é uma chamada que roda em segundo plano.
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


EXECUTAVEIS = ("teams-osodev.exe", "teams.exe", "teams")


def _encontrar_cli():
    """Localiza o executável da CLI (pasta do projeto, depois o PATH)."""
    base = Path(__file__).resolve().parents[2]          # raiz do projeto
    for candidato in [base / "ferramentas" / "bin" / n for n in EXECUTAVEIS] + \
            [Path.home() / ".local" / "bin" / n for n in EXECUTAVEIS]:
        if candidato.is_file():
            return str(candidato)
    for nome in EXECUTAVEIS:
        achado = shutil.which(nome)
        if achado:
            return achado
    return ""


def _json_de_saida(texto):
    """A CLI emite JSON quando o stdout é um pipe; se vier texto, devolve
    None em vez de estourar."""
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


class ProvedorTeams(Provedor):
    """Microsoft Teams pela CLI oficial (subprocesso JSON)."""

    servico = "teams"

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 cli="", perfil="", motor=None):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = pasta_sessoes or "."
        self._cli = cli or _encontrar_cli()
        self._perfil = perfil
        # MotorNavegador compartilhado com o Meet (Chrome oculto + CDP): a
        # chamada do Teams é a página real dele no navegador.
        self.motor = motor
        self._rodando = False
        self._thread = None
        self._lock = threading.Lock()
        self._conversas = {}       # id -> Conversa (chats e canais)
        self._eu = ""
        self._listener = None      # Popen do `listen` (webhooks), se ativo

    # ------------------------------------------------------------ processo
    def _comando(self, *args):
        cmd = [self._cli, "--output", "json", "--quiet"]
        if self._perfil:
            cmd += ["--profile", self._perfil]
        return cmd + [str(a) for a in args]
    def _desembrulhar(self, dados):
        """A CLI às vezes aninha o envelope duas vezes ({data:{data:{...}}})
        (visto no `auth status`): tira a camada repetida."""
        while isinstance(dados, dict) and set(dados) >= {"success", "data"} \
                and isinstance(dados.get("data"), dict) \
                and "success" in dados["data"]:
            dados = dados["data"]
        return dados

    def _rodar(self, *args, timeout=120, entrada=None):
        """Executa a CLI e devolve o `data` do envelope (None em erro)."""
        if not self._cli or not os.path.isfile(self._cli):
            log.error("CLI do Teams não encontrada: %r", self._cli)
            return None
        try:
            r = subprocess.run(
                self._comando(*args), input=entrada,
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, creationflags=_SEM_JANELA,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("teams %s falhou: %s", " ".join(str(a) for a in args), exc)
            return None
        envelope = _json_de_saida(r.stdout)
        if r.returncode != 0:
            # `auth status` devolve o diagnostico com exit 1 quando nao ha
            # login: para comandos de LEITURA o corpo ainda e a resposta.
            if isinstance(envelope, dict) and envelope.get("success") is True \
                    and args[:1] in (("auth",), ("config",), ("user",),
                                     ("presence",)):
                return self._desembrulhar(envelope.get("data"))
            erro = ((envelope or {}).get("error") or {})
            log.warning("teams %s saiu %s: %s", " ".join(str(a) for a in args),
                        r.returncode,
                        (erro.get("message") or r.stderr or "")[:300])
            return None
        if isinstance(envelope, dict) and "data" in envelope:
            return self._desembrulhar(envelope["data"])
        return envelope

    def _rodar_erro(self, *args, timeout=120, entrada=None):
        """Como _rodar, mas devolve (dados, mensagem_de_erro)."""
        if not self._cli or not os.path.isfile(self._cli):
            return None, "A CLI do Teams não está instalada"
        try:
            r = subprocess.run(
                self._comando(*args), input=entrada,
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, creationflags=_SEM_JANELA,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, str(exc)
        envelope = _json_de_saida(r.stdout)
        if r.returncode == 0:
            if isinstance(envelope, dict) and "data" in envelope:
                return envelope["data"], ""
            return envelope, ""
        erro = ((envelope or {}).get("error") or {})
        return None, (erro.get("message") or (r.stderr or "").strip()[:300])

    # ------------------------------------------------------ ciclo de vida
    def iniciar(self):
        if self._rodando:
            return
        self._rodando = True
        self._thread = threading.Thread(target=self._acompanhar,
                                       name="teams-%s" % self.conta.id,
                                       daemon=True)
        self._thread.start()

    # ------------------------------------------------- sessao e perfis
    def status_da_sessao(self):
        """Mapa da sessão (autenticado, perfil), como a CLI informa."""
        return self._rodar("auth", "status") or {}

    def diagnosticar_auth(self):
        return self._rodar("auth", "doctor") or {}

    def perfis(self):
        return _lista(self._rodar("auth", "list"), "profiles")

    def trocar_perfil(self, nome):
        return self._rodar("auth", "switch", nome) is not None

    def iniciar_sessao(self, device_code=False):
        """Login institucional pelo Graph.

        O token vem de um login OAuth 2.0 legítimo do Microsoft Graph (a CLI
        oficial é usada só para o que a Teams API não cobre, como os escopos
        que o Graph não expõe ao usuário). Sem login, o Graph responde 401.
        """
        if device_code:
            # caminho complementar: a CLI faz o fluxo de código de dispositivo
            args = ["auth", "login", "--device-code"]
            return self._rodar(*args, timeout=600) is not None
        # caminho principal: o navegador do OAuth do Graph da própria CLI
        return self._rodar("auth", "login", timeout=600) is not None

    def entrar_pessoal(self, visivel=False):
        """Conta pessoal (Teams Free): o Graph/IC3 da CLI só aceita conta
        institucional, mas a página real do Teams aceita conta pessoal.
        Abre ela no motor (navegador) para o login e as conversas.

        [visivel] mostra a janela: o login, o código e o MFA são do usuário.
        """
        url = "https://teams.live.com/v2/"
        if self.motor is not None:
            self.motor.abrir(url)
            if visivel:
                self.motor.mostrar()
        else:
            webbrowser.open(url)
        return url

    def sair(self):
        return self._rodar("auth", "logout") is not None

    def _acompanhar(self):
        if not self._cli or not os.path.isfile(self._cli):
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "A CLI do Teams não está instalada"))
            return
        if self._sessao_ok():
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()
        else:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "Entre pelo Teams: Ferramentas > Microsoft Teams > Entrar"))

    def _sessao_ok(self):
        """A CLI tem sessão válida? (auth status / user me)"""
        dados = self._rodar("auth", "status")
        if isinstance(dados, dict):
            if dados.get("authenticated") is False or dados.get("signed_in") is False:
                return False
        quem = self._rodar("user", "me")
        if isinstance(quem, dict):
            self._eu = (quem.get("displayName") or quem.get("mail")
                        or quem.get("userPrincipalName") or "")
            if self._eu:
                self.barramento.publicar(ev.ContaPronta(self.conta.id, self._eu, ""))
            return True
        return False

    def parar(self):
        self._rodando = False
        self._thread = None

    # ----------------------------------------------------------- conversas
    def equipes(self, limite=50):
        return _lista(self._rodar("team", "list", "--page-size", limite), "teams")

    def canais(self, equipe_id, limite=50):
        return _lista(self._rodar("channel", "list", equipe_id,
                                  "--page-size", limite), "channels")

    def membros_da_equipe(self, equipe_id):
        return _lista(self._rodar("team", "members", "list", equipe_id), "members")

    def buscar_pessoas(self, texto, limite=20):
        return _lista(self._rodar("search", "users", texto,
                                  "--page-size", limite), "users")

    def chats(self, limite=50):
        return _lista(self._rodar("chat", "list", "--page-size", limite), "chats")

    def criar_chat(self, destinatario):
        """Cria (ou reusa) uma conversa 1:1 com a pessoa."""
        return self._rodar("chat", "create", "--chat-type", "oneOnOne",
                           "--members", destinatario)

    def mensagens(self, conversa_id, limite=50, cursor=""):
        if conversa_id.startswith("chat:"):
            args = ["message", "list", "--chat", conversa_id[5:],
                    "--page-size", limite]
        else:
            _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
            args = ["message", "list", "--team", tid, "--channel", cid,
                    "--page-size", limite]
        return self._rodar(*args) or {}

    def atualizar_conversas(self):
        conversas = []
        for c in self.chats(limite=50):
            cid = "chat:" + str(c.get("id") or "")
            nome = (c.get("topic") or c.get("title")
                    or c.get("displayName") or _participantes(c) or cid)
            conv = Conversa(conta_id=self.conta.id, id=cid, nome=nome,
                            servico="teams",
                            tipo="grupo" if c.get("chatType") in ("group", "meeting")
                            else "privada",
                            data=_timestamp(c.get("lastUpdatedDateTime") or ""),
                            nao_lidas=int(c.get("unreadCount") or 0))
            conversas.append(conv)
            self._conversas[cid] = conv
        for t in self.equipes():
            tid = t.get("id") or t.get("displayName") or ""
            for ch in self.canais(tid):
                cid = "canal:%s:%s" % (tid, ch.get("id"))
                conv = Conversa(conta_id=self.conta.id, id=cid,
                                nome="%s / %s" % (t.get("displayName") or tid,
                                                 ch.get("displayName") or ch.get("id")),
                                servico="teams", tipo="canal")
                conversas.append(conv)
                self._conversas[cid] = conv
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def carregar_mensagens(self, conversa_id, limite=50):
        mensagens = []
        dados = self.mensagens(conversa_id, limite)
        for m in _lista(dados, "messages"):
            autor = ((m.get("from") or {}).get("user") or {}).get("displayName") \
                if isinstance(m.get("from"), dict) else (m.get("sender") or "")
            mensagens.append(Mensagem(
                conta_id=self.conta.id, conversa_id=conversa_id,
                id=str(m.get("id") or ""), autor=autor or "",
                minha=bool(autor and self._eu and autor == self._eu),
                data=_timestamp(m.get("createdDateTime") or ""),
                texto=(m.get("body") or {}).get("content", "")
                if isinstance(m.get("body"), dict) else str(m.get("body") or ""),
            ))
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, mensagens))

    # ------------------------------------------------------------- envio
    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        """Envia pelo `message send`; o corpo vai por `--stdin` (sem limite
        de argumento) e o erro estruturado vira EnvioFalhou."""
        if conversa_id.startswith("chat:"):
            args = ["message", "send", "--chat", conversa_id[5:]]
        else:
            _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
            args = ["message", "send", "--team", tid, "--channel", cid]
        args += ["--stdin"]
        dados, erro = self._rodar_erro(*args, entrada=texto)
        if dados is None:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto,
                erro or "A CLI do Teams recusou o envio"))
            return
        msg = Mensagem(conta_id=self.conta.id, conversa_id=conversa_id,
                       id=str((dados or {}).get("id") or ""), minha=True,
                       autor=self._eu, texto=texto)
        self.barramento.publicar(ev.MensagemNova(msg, enviada_daqui=True))

    def responder(self, conversa_id, mensagem_id, texto):
        """Responde: thread de canal (`message reply`) ou citação no chat."""
        if conversa_id.startswith("chat:"):
            return self._rodar("message", "send", "--chat", conversa_id[5:],
                               "--quote", mensagem_id, "--body", texto)
        _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
        return self._rodar("message", "reply", "--team", tid, "--channel", cid,
                           "--message-id", mensagem_id, "--body", texto)

    def reagir(self, conversa_id, mensagem_id, reacao="like", remover=False):
        verbo = "unreact" if remover else "react"
        if conversa_id.startswith("chat:"):
            return self._rodar("message", verbo, "--chat", conversa_id[5:],
                               "--message-id", mensagem_id, "--reaction", reacao)
        _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
        return self._rodar("message", verbo, "--team", tid, "--channel", cid,
                           "--message-id", mensagem_id, "--reaction", reacao)

    def apagar_mensagem(self, mensagem, para_todos=False):
        if not mensagem:
            return False
        conv = getattr(mensagem, "conversa_id", "")
        msg_id = getattr(mensagem, "id", "")
        if conv.startswith("chat:"):
            args = ["message", "delete", "--chat", conv[5:], "--message", msg_id]
        else:
            _, tid, cid = (conv.split(":", 2) + ["", ""])[:3]
            args = ["message", "delete", "--team", tid, "--channel", cid,
                    "--message", msg_id]
        return self._rodar(*args, "--yes") is not None

    def editar_mensagem(self, conversa_id, mensagem_id, texto):
        if conversa_id.startswith("chat:"):
            return self._rodar("message", "update", "--chat", conversa_id[5:],
                               "--message", mensagem_id, "--body", texto)
        _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
        return self._rodar("message", "update", "--team", tid, "--channel", cid,
                           "--message", mensagem_id, "--body", texto)

    def fixar_mensagem(self, conversa_id, mensagem_id, fixar=True):
        verbo = "pin" if fixar else "unpin"
        return self._rodar("message", verbo, "--chat",
                           conversa_id[5:] if conversa_id.startswith("chat:")
                           else conversa_id, "--message", mensagem_id)

    # -------------------------------------------- anexos de mensagem
    def _args_da_mensagem(self, conversa_id, mensagem_id):
        if conversa_id.startswith("chat:"):
            return ["--chat", conversa_id[5:], mensagem_id]
        _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
        return ["--team", tid, "--channel", cid, mensagem_id]

    def anexos_da_mensagem(self, conversa_id, mensagem_id):
        return _lista(self._rodar("message", "attachments", "list",
                                  *self._args_da_mensagem(conversa_id,
                                                          mensagem_id)),
                      "attachments")

    def baixar_anexo(self, conversa_id, mensagem_id, destino):
        return self._rodar("message", "attachments", "download",
                           *self._args_da_mensagem(conversa_id, mensagem_id),
                           "--path", destino) is not None

    def apagar_anexo(self, conversa_id, mensagem_id):
        return self._rodar("message", "attachments", "delete",
                           *self._args_da_mensagem(conversa_id, mensagem_id),
                           "--yes") is not None

    # ------------------------------------------------------- busca e avisos
    def buscar_mensagens(self, texto, limite=20):
        return _lista(self._rodar("search", "messages", "--query", texto,
                                  "--top", limite), "messages")

    def buscar_equipes(self, texto):
        return _lista(self._rodar("search", "teams", texto), "teams")

    def notificar(self, usuario_id, texto, atividade="", previa=""):
        """Activity notification para um usuário. A CLI exige
        --activity-type (que tem que existir no manifesto do app) e
        --preview, por isso os padrões."""
        args = ["notify", "send", "--user", usuario_id, "--topic", texto,
                "--activity-type", atividade or "taskCreated",
                "--preview", previa or texto[:80]]
        return self._rodar(*args)

    def tags(self, equipe_id):
        return _lista(self._rodar("tag", "list", equipe_id), "tags")

    # ------------------------------------- administração de equipe e canal
    def criar_equipe(self, nome, descricao=""):
        args = ["team", "create", "--name", nome]
        if descricao:
            args += ["--description", descricao]
        return self._rodar(*args)

    def arquivar_equipe(self, equipe_id, arquivar=True):
        return self._rodar("team", "archive" if arquivar else "unarchive",
                           equipe_id)

    def membros_da_equipe_add(self, equipe_id, usuario_id, funcao="member"):
        return self._rodar("team", "members", "add", equipe_id,
                           "--user-id", usuario_id, "--role", funcao)

    def membros_da_equipe_remove(self, equipe_id, membro_id):
        return self._rodar("team", "members", "remove", equipe_id, membro_id)

    def criar_canal(self, equipe_id, nome, descricao="", tipo="standard"):
        args = ["channel", "create", equipe_id, "--name", nome]
        if descricao:
            args += ["--description", descricao]
        if tipo and tipo != "standard":
            args += ["--membership-type", tipo]
        return self._rodar(*args)

    def apagar_canal(self, equipe_id, canal_id):
        return self._rodar("channel", "delete", equipe_id, canal_id, "--yes")

    def membros_do_canal(self, equipe_id, canal_id):
        return _lista(self._rodar("channel", "members", "list", equipe_id,
                                  canal_id), "members")

    # ------------------------------------------------- abas e apps do canal
    def abas_do_canal(self, equipe_id, canal_id):
        return _lista(self._rodar("tab", "list", "--team", equipe_id,
                                  "--channel", canal_id), "tabs")

    def criar_aba(self, equipe_id, canal_id, app_id, nome, content_url):
        return self._rodar("tab", "create", "--team", equipe_id,
                           "--channel", canal_id, "--app-id", app_id,
                           "--name", nome, "--content-url", content_url)

    def apagar_aba(self, equipe_id, canal_id, aba_id):
        return self._rodar("tab", "delete", "--team", equipe_id,
                           "--channel", canal_id, "--tab-id", aba_id)

    def apps_da_equipe(self, equipe_id):
        return _lista(self._rodar("app", "list", equipe_id), "apps")

    def instalar_app(self, equipe_id, app_id):
        return self._rodar("app", "install", equipe_id, "--app-id", app_id)

    # --------------------------------------------- assinaturas (webhooks)
    def assinaturas(self):
        return _lista(self._rodar("subscribe", "list"), "subscriptions")

    def criar_assinatura(self, recurso, webhook, tipos="created",
                         expiracao="", estado=""):
        """Assina mudanças de um recurso; o Teams chama [webhook].
        As assinaturas do Graph expiram (máx. ~1h sem lifecycle URL)."""
        args = ["subscribe", "create", "--resource", recurso,
                "--change-type", tipos, "--webhook-url", webhook]
        if expiracao:
            args += ["--expiration", expiracao]
        if estado:
            args += ["--client-state", estado]
        return self._rodar(*args)

    def renovar_assinatura(self, assinatura_id, expiracao=""):
        args = ["subscribe", "renew", assinatura_id]
        if expiracao:
            args += ["--expiration", expiracao]
        return self._rodar(*args)

    def apagar_assinatura(self, assinatura_id):
        return self._rodar("subscribe", "delete", assinatura_id, "--yes")

    def ouvir_notificacoes(self, porta=8080, estado=""):
        """Sobe o listener de webhook da CLI em segundo plano.

        Devolve o Popen (o chamador acompanha as linhas JSON do stdout).
        Use `parar_listener` para encerrar.
        """
        args = [self._cli, "--output", "json", "listen", "--port", str(porta)]
        if estado:
            args += ["--client-state", estado]
        proc = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            creationflags=_SEM_JANELA)
        self._listener = proc
        return proc

    def parar_listener(self):
        proc = getattr(self, "_listener", None)
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._listener = None

    # ------------------------------------------------------------- arquivos
    def listar_arquivos(self, equipe_id, canal_id):
        return _lista(self._rodar("file", "list", "--team", equipe_id,
                                  "--channel", canal_id), "files")

    def baixar_arquivo(self, equipe_id, canal_id, arquivo_id, destino):
        """Baixa o arquivo do canal para [destino] (pasta ou arquivo)."""
        return self._rodar("file", "download", "--team", equipe_id,
                           "--channel", canal_id, "--file-id", arquivo_id,
                           "--path", destino) is not None

    def enviar_arquivo(self, equipe_id, canal_id, caminho):
        return self._rodar("file", "upload", "--team", equipe_id,
                           "--channel", canal_id, "--file", caminho) is not None

    # ----------------------------------------------------------- reuniões
    def criar_reuniao(self, assunto="", inicio="", fim=""):
        args = ["meeting", "create", "--subject", assunto or "Reunião"]
        if inicio:
            args += ["--start", inicio]
        if fim:
            args += ["--end", fim]
        return self._rodar(*args)

    def reunioes(self):
        return _lista(self._rodar("meeting", "list"), "meetings")

    def link_da_reuniao(self, meeting_id):
        return (self._rodar("meeting", "join-url", meeting_id) or {}).get("joinUrl", "")

    def presenca_da_reuniao(self, meeting_id):
        return self._rodar("meeting", "attendance", meeting_id) or {}

    def presenca(self):
        return self._rodar("presence", "get") or {}

    def definir_presenca(self, estado):
        return self._rodar("presence", "set", estado)

    def marcar_como_lida(self, conversa_id):
        return

    # a chamada do Teams não tem mídia pela CLI: o link abre no navegador
    @property
    def suporta_chamada_por_link(self):
        return True

    def criar_link_de_chamada(self, video=False):
        """Cria a reunião pela CLI e devolve o link de entrada."""
        reuniao = self.criar_reuniao()
        if not isinstance(reuniao, dict):
            return "", "Não consegui criar a reunião (confira o login do Teams)."
        mid = reuniao.get("id") or ""
        link = reuniao.get("joinUrl") or (self.link_da_reuniao(mid) if mid else "")
        if not link:
            return "", "A reunião foi criada, mas a CLI não devolveu o link."
        return link, ""

    def entrar_chamada_por_link(self, codigo, video=False, microfone="",
                                saida=""):
        texto = (codigo or "").strip()
        if not texto:
            return
        if not texto.startswith("http"):
            texto = "https://teams.microsoft.com/l/meetup-join/" + texto
        if self.motor is not None:
            self.motor.abrir(texto)
        else:
            webbrowser.open(texto)

    # ------------------------------------------------ instalação da CLI
    @staticmethod
    def instalar_cli():
        """Instala a CLI (Scoop/cargo) se ela não estiver presente.
        Devolve o caminho encontrado ou \"\"."""
        achado = _encontrar_cli()
        if achado:
            return achado
        for cmd in (["scoop", "install", "teams"],
                    ["cargo", "install", "--git",
                     "https://github.com/osodevops/ms-teams-cli"]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=1800, creationflags=_SEM_JANELA)
                except (OSError, subprocess.TimeoutExpired):
                    continue
                achado = _encontrar_cli()
                if achado:
                    return achado
        return ""


# ------------------------------------------------------------ utilidades
def _lista(dados, chave):
    """A CLI devolve a coleção ora como lista pura, ora {chave: [...]}."""
    if isinstance(dados, list):
        return dados
    if isinstance(dados, dict):
        for k in (chave, "items", "value", "data"):
            valor = dados.get(k)
            if isinstance(valor, list):
                return valor
    return []


def _timestamp(valor):
    """ISO 8601 da Microsoft -> epoch; qualquer outra coisa -> 0."""
    if not valor:
        return 0.0
    import datetime
    try:
        texto = str(valor).replace("Z", "+00:00")
        return datetime.datetime.fromisoformat(texto).timestamp()
    except ValueError:
        return 0.0


def _participantes(chat):
    nomes = []
    for m in chat.get("members") or []:
        nome = (m.get("displayName") or m.get("display_name")
                or m.get("email") or "")
        if nome:
            nomes.append(nome)
    return ", ".join(nomes[:4])
