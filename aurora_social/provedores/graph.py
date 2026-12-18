# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Cliente do Microsoft Graph do Aurora Social.

Fala direto com https://graph.microsoft.com/v1.0 (mensagens, equipes, canais,
contatos e reuniões) e usa a CLI oficial do Teams só para o que o Graph não
atende, mantendo-a como processo externo.

Token: vem da própria CLI (`teams auth token --format json`), que guarda a
sessão no cofre do sistema. Quando ele expira, `teams auth refresh` renova
sem pedir login. Nada de senha: o login continua sendo o do usuário, no
navegador, feito uma vez pela CLI.

Escopos: o que a conta tiver consentido (Chat.ReadWrite, Team.ReadBasic.All,
ChannelMessage.Read.All só com admin consent, OnlineMeetings.* para reuniões,
Contacts.Read). Um 403 vira "sem permissão" claro em vez de erro genérico.
"""

import json
import logging
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("aurora_social.provedores.graph")

GRAPH = "https://graph.microsoft.com/v1.0"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErroGraph(Exception):
    def __init__(self, status, mensagem):
        super().__init__(mensagem)
        self.status = status


def _cli_padrao():
    from aurora_social.provedores.teams import _encontrar_cli
    return _encontrar_cli()


class ClienteGraph:
    """Chamadas ao Graph com o token da CLI do Teams e cache curto."""

    def __init__(self, cli="", perfil="", timeout=30, motor=None):
        self.cli = cli or _cli_padrao()
        self.perfil = perfil
        self.timeout = timeout
        self._token = ""
        self._expira = 0.0
        self._cache = {}
        self._cache_s = 30
        # MotorNavegador (a página do Teams logada): fonte PRIMÁRIA do token.
        # A CLI fica de reserva (integração complementar).
        self.motor = motor

    # ------------------------------------------------------------- token
    def _token_valido(self):
        if self._token and time.time() < self._expira:
            return self._token
        token, expira = self._token_da_pagina()
        if not token:
            token, expira = self._ler_token()
        self._token, self._expira = token, expira
        return token

    def _token_da_pagina(self):
        """Token do Graph direto da página do Teams logada (motor CDP).

        A página guarda os tokens MSAL no armazenamento local; leio a entrada
        cujo escopo é graph.microsoft.com e devolvo só o token (o valor nunca
        aparece em log). Sem motor ou sem entrada do Graph, devolve ("", 0).
        """
        if self.motor is None:
            return "", 0.0
        js = """
        (() => {
          for (const k of Object.keys(localStorage)) {
            if (!/graph\\.microsoft\\.com/i.test(k)) continue;
            try {
              const v = JSON.parse(localStorage.getItem(k));
              if (v && v.secret) return JSON.stringify({s: v.secret, e: v.expiresOn || ''});
            } catch (e) {}
          }
          return '';
        })()
        """
        bruto = self.motor.executar_js(js) or ""
        if not bruto:
            return "", 0.0
        try:
            dado = json.loads(bruto)
        except ValueError:
            return "", 0.0
        token = dado.get("s") or ""
        if not token:
            return "", 0.0
        expira = time.time() + 3000
        try:                                    # "expiresOn" em epoch, às vezes string
            valor = dado.get("e")
            if valor:
                n = float(valor)
                expira = n / 1000 if n > 10_000_000_000 else n
        except (TypeError, ValueError):
            pass
        return token, expira

    def _comando(self, *args):
        cmd = [self.cli, "--output", "json", "--quiet"]
        if self.perfil:
            cmd += ["--profile", self.perfil]
        return cmd + list(args)

    def _ler_token(self):
        """Lê o token pela CLI; se expirou, pede refresh e tenta de novo."""
        for tentativa in (1, 2):
            try:
                r = subprocess.run(
                    self._comando("auth", "token", "--format", "json"),
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=60, creationflags=SEM_JANELA)
            except (OSError, subprocess.TimeoutExpired) as exc:
                log.warning("CLI do Teams falhou ao dar o token: %s", exc)
                return "", 0.0
            dados = _json(r.stdout) or {}
            token = (dados.get("access_token") or dados.get("token")
                     or dados.get("accessToken") or "")
            expira = dados.get("expires_on") or dados.get("expiresOn") or 0
            try:
                expira = float(expira)
                if expira > 10_000_000:          # epoch em segundos
                    expira = min(expira, time.time() + 3500)
                elif expira > 1_000_000_000:      # epoch absoluto
                    pass
                else:                            # segundos restantes
                    expira = time.time() + expira
            except (TypeError, ValueError):
                expira = time.time() + 3000
            if token:
                return token, expira
            if tentativa == 1:
                subprocess.run(self._comando("auth", "refresh"),
                               capture_output=True, text=True, timeout=120,
                               creationflags=SEM_JANELA)
        return "", 0.0

    # -------------------------------------------------------------- HTTP
    def _requisicao(self, metodo, caminho, corpo=None, params=None):
        token = self._token_valido()
        if not token:
            raise ErroGraph(401, "sem sessão do Teams: entre pela interface")
        url = GRAPH + caminho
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
                espera = int(exc.headers.get("Retry-After") or 10)
                time.sleep(espera)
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
        """A reunião online a partir do link (meeting join URL)."""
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
        """Anexos/hostedContents de uma mensagem de chat."""
        d = self.mensagem_do_chat(chat_id, mensagem_id) or {}
        return d.get("attachments") or [], d.get("hostedContents") or []

    def fixar_ou_desafixar_chat(self, chat_id, fixar=True):
        """Pin/unpin do chat na lista (a API é do chat, não da mensagem)."""
        metodo = "POST" if fixar else "DELETE"
        return self._requisicao(
            metodo, "/me/chats/%s/pinnedMessages" % chat_id,
            {"message@odata.bind":
             "https://graph.microsoft.com/v1.0/me/chats('%s')/messages('x')" % chat_id}
            if fixar else None)

    def marcar_chat_lido(self, chat_id):
        corpo = {"lastMessageReadDateTime": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        return self._requisicao(
            "POST", "/me/chats/%s/markChatReadForUser" % chat_id, corpo)

    def membros_do_chat(self, chat_id):
        return (self._requisicao("GET", "/me/chats/%s/members" % chat_id) or {}).get(
            "value") or []

    def criar_chat(self, membros_ids, topico=""):
        """Cria (ou reusa) um chat. 1:1 = um membro; grupo = 2+ membros."""
        membros = [{"@odata.type": "#microsoft.graph.aadUserConversationMember",
                    "roles": ["owner"],
                    "user@odata.bind": "https://graph.microsoft.com/v1.0/users('%s')" % m}
                   for m in membros_ids]
        corpo = {"chatType": "oneOnOne" if len(membros_ids) == 1 else "group",
                 "members": membros}
        if topico and len(membros_ids) > 1:
            corpo["topic"] = topico
        return self._requisicao("POST", "/chats", corpo)

    def equipe_criada_por_mim(self, equipe_id):
        """Arquiva/desarquiva uma equipe (só com papel de dono)."""
        return self._requisicao(
            "POST", "/teams/%s/archive" % equipe_id,
            {"shouldSetSpoSiteReadOnlyForMembers": False})

    def canais_criados(self, equipe_id):
        return (self._requisicao(
            "GET", "/teams/%s/allChannels" % equipe_id) or {}).get("value") or []


def _json(texto):
    try:
        return json.loads((texto or "").strip())
    except ValueError:
        return None
