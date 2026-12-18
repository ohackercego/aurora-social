# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor Microsoft Teams (conta institucional) pela API do Graph.

TUDO pela Microsoft Graph REST API v1.0, sem CLI: conversas, mensagens
(enviar/responder/reagir/apagar), equipes, canais, contatos, reuniões e
calendário. O login é o OAuth 2.0 de código de dispositivo do Entra, feito
dentro do app (o SSO e o MFA acontecem na página da Microsoft): ver
aurora_social/provedores/graph.py.

Conta pessoal (Teams Free) NÃO usa este provedor: o Graph não aceita token de
consumidor. Ela vai pelo navegador (aurora_social/provedores/teams_pessoal.py).
"""

import logging
import threading

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.provedores.base import Provedor
from aurora_social.provedores.graph import ClienteGraph, ErroGraph

log = logging.getLogger("aurora_social.provedores.teams")


class ProvedorTeams(Provedor):
    """Microsoft Teams institucional, tudo pelo Graph."""

    servico = "teams"

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 perfil="", motor=None, client_id=""):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = pasta_sessoes or "."
        self._perfil = perfil
        # a chamada de mídia não existe no Graph para usuário: ela abre no
        # navegador (motor oculto). O Graph cuida do resto.
        self.motor = motor
        self.graph = ClienteGraph(
            pasta_sessoes=self.pasta_sessoes, client_id=client_id,
            pedir=self.pedir, conta=conta)
        self._rodando = False
        self._thread = None
        self._conversas = {}
        self._eu = ""

    # ------------------------------------------------------ ciclo de vida
    def iniciar(self):
        if self._rodando:
            return
        self._rodando = True
        self._thread = threading.Thread(target=self._acompanhar,
                                       name="teams-%s" % self.conta.id,
                                       daemon=True)
        self._thread.start()

    def _acompanhar(self):
        try:
            quem = self.graph.eu()
        except ErroGraph as exc:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "Entre no Teams pelo Graph: %s" % exc))
            return
        self._eu = quem.get("displayName") or quem.get("userPrincipalName") or ""
        self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
        if self._eu:
            self.barramento.publicar(ev.ContaPronta(self.conta.id, self._eu, ""))
        self.atualizar_conversas()

    def parar(self):
        self._rodando = False
        self._thread = None

    # ---------------------------------------------------------- login
    def iniciar_sessao(self, device_code=True):
        """Abre o OAuth de código de dispositivo do Entra, na janela."""
        try:
            token = self.graph._entrar()
        except Exception as exc:               # noqa: BLE001
            log.warning("login do Graph falhou: %s", exc)
            return False
        if token:
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()
            return True
        return False

    def sair(self):
        try:
            self.graph._arquivo() and __import__("os").remove(self.graph._arquivo())
        except OSError:
            pass
        self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.PRECISA_LOGIN))
        return True

    def status_da_sessao(self):
        dados = self.graph._ler()
        return {"autenticado": bool(dados.get("access_token")),
                "expira": dados.get("expira", 0)}

    # ----------------------------------------------------------- conversas
    def chats(self, limite=50):
        return self.graph.chats(limite)

    def equipes(self, limite=50):
        return self.graph.equipes()[:limite]

    def canais(self, equipe_id, limite=50):
        return self.graph.canais(equipe_id)[:limite]

    def buscar_pessoas(self, texto, limite=20):
        return self.graph.buscar_pessoas(texto)[:limite]

    def criar_chat(self, destinatario_id):
        return self.graph.criar_chat([destinatario_id])

    def atualizar_conversas(self):
        conversas = []
        try:
            for c in self.graph.chats(limite=50):
                cid = "chat:" + str(c.get("id") or "")
                nome = (c.get("topic") or c.get("title")
                        or _participantes(c) or cid)
                conv = Conversa(conta_id=self.conta.id, id=cid, nome=nome,
                                servico="teams",
                                tipo="grupo" if c.get("chatType") in
                                ("group", "meeting") else "privada",
                                data=_timestamp(c.get("lastUpdatedDateTime") or ""))
                conversas.append(conv)
                self._conversas[cid] = conv
            for t in self.graph.equipes():
                tid = t.get("id") or ""
                for ch in self.graph.canais(tid) if tid else []:
                    cid = "canal:%s:%s" % (tid, ch.get("id"))
                    conv = Conversa(conta_id=self.conta.id, id=cid,
                                    nome="%s / %s" % (t.get("displayName") or tid,
                                                     ch.get("displayName") or ""),
                                    servico="teams", tipo="canal")
                    conversas.append(conv)
                    self._conversas[cid] = conv
        except ErroGraph as exc:
            log.warning("conversas do Teams: %s", exc)
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def carregar_mensagens(self, conversa_id, limite=50):
        mensagens = []
        try:
            if conversa_id.startswith("chat:"):
                itens = self.graph.mensagens_do_chat(conversa_id[5:], limite)
            else:
                _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
                itens = self.graph.mensagens_do_canal(tid, cid, limite)
        except ErroGraph as exc:
            log.warning("mensagens do Teams: %s", exc)
            itens = []
        for m in itens:
            autor = ((m.get("from") or {}).get("user") or {}).get("displayName") \
                if isinstance(m.get("from"), dict) else ""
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
        try:
            if conversa_id.startswith("chat:"):
                dados = self.graph.enviar_no_chat(conversa_id[5:], texto)
            else:
                _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
                dados = self.graph.enviar_no_canal(tid, cid, texto)
        except ErroGraph as exc:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto, str(exc)))
            return
        msg = Mensagem(conta_id=self.conta.id, conversa_id=conversa_id,
                       id=str((dados or {}).get("id") or ""), minha=True,
                       autor=self._eu, texto=texto)
        self.barramento.publicar(ev.MensagemNova(msg, enviada_daqui=True))

    def responder(self, conversa_id, mensagem_id, texto):
        if not conversa_id.startswith("chat:"):
            return None
        try:
            return self.graph.responder_no_chat(conversa_id[5:], mensagem_id,
                                                texto)
        except ErroGraph as exc:
            log.warning("responder no Teams: %s", exc)
            return None

    def reagir(self, conversa_id, mensagem_id, reacao="like", remover=False):
        if remover or not conversa_id.startswith("chat:"):
            return None
        try:
            return self.graph.reagir(conversa_id[5:], mensagem_id, reacao)
        except ErroGraph as exc:
            log.warning("reagir no Teams: %s", exc)
            return None

    def apagar_mensagem(self, mensagem, para_todos=False):
        if not mensagem or not str(getattr(mensagem, "conversa_id", "")).startswith("chat:"):
            return False
        try:
            self.graph.apagar_mensagem(mensagem.conversa_id[5:], mensagem.id)
            return True
        except ErroGraph as exc:
            log.warning("apagar no Teams: %s", exc)
            return False

    def marcar_como_lida(self, conversa_id):
        if conversa_id.startswith("chat:"):
            try:
                self.graph.marcar_chat_lido(conversa_id[5:])
            except ErroGraph:
                pass

    # -------------------------------------------------------- reuniões
    def criar_reuniao(self, assunto="", inicio="", fim=""):
        import datetime
        agora = datetime.datetime.now(datetime.timezone.utc)
        inicio = inicio or agora.strftime("%Y-%m-%dT%H:%M:%SZ")
        fim = fim or (agora + datetime.timedelta(hours=1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        try:
            return self.graph.criar_reuniao(assunto or "Reunião", inicio, fim)
        except ErroGraph as exc:
            log.warning("criar reunião no Teams: %s", exc)
            return None

    def reunioes(self):
        import datetime
        agora = datetime.datetime.now(datetime.timezone.utc)
        inicio = agora.strftime("%Y-%m-%dT%H:%M:%SZ")
        fim = (agora + datetime.timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            return self.graph.eventos_do_calendario(inicio, fim)
        except ErroGraph as exc:
            log.warning("reuniões do Teams: %s", exc)
            return []

    # a chamada de mídia não existe no Graph para usuário: abre no navegador
    @property
    def suporta_chamada_por_link(self):
        return True

    def criar_link_de_chamada(self, video=False):
        reuniao = self.criar_reuniao()
        link = (reuniao or {}).get("joinWebUrl") or ""
        if not link:
            return "", "Não consegui criar a reunião (confira o login do Teams)."
        return link, ""

    def entrar_chamada_por_link(self, codigo, video=False, microfone="",
                                saida=""):
        import webbrowser
        texto = (codigo or "").strip()
        if not texto:
            return
        if not texto.startswith("http"):
            texto = "https://teams.microsoft.com/l/meetup-join/" + texto
        if self.motor is not None:
            self.motor.abrir(texto)
        else:
            webbrowser.open(texto)


# ------------------------------------------------------------ utilidades
def _timestamp(valor):
    if not valor:
        return 0.0
    import datetime
    try:
        return datetime.datetime.fromisoformat(
            str(valor).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _participantes(chat):
    nomes = []
    for m in chat.get("members") or []:
        nome = (m.get("displayName") or m.get("email") or "")
        if nome:
            nomes.append(nome)
    return ", ".join(nomes[:4])
