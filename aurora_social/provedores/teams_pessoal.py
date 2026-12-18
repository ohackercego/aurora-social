# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Teams pessoal (Teams Free) pela página real, controlada por CDP.

A conta pessoal não entra pelo Microsoft Graph (a CLI institucional recusa
token de consumidor), mas a página do Teams aceita a conta pessoal
normalmente. Aqui a página roda num Chrome controlado pelo MotorNavegador
(websocket do CDP) e o Aurora dirige os botões dela pelos nomes acessíveis
(aria-label/innerText), em português e inglês.

O login é do usuário: o Aurora abre a página no navegador visível, ele entra
com a conta pessoal (código/MFA na tela dele) e a sessão fica no perfil do
Chrome. Depois disso esta classe lê e opera a página já autenticada.
"""

import logging

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.provedores.base import Provedor

log = logging.getLogger("aurora_social.provedores.teams_pessoal")

URL_TEAMS_PESSOAL = "https://teams.live.com/v2/"

# ação -> trechos do nome acessível do botão (PT e EN), medidos na página
BOTOES = {
    "chat": ("chat",),
    "reunir": ("reunir", "meet"),
    "reunir_agora": ("reunir agora", "meet now"),
    "contatos": ("contatos", "contacts"),
    "calendario": ("calendário", "calendar"),
    "atividade": ("atividade", "activity"),
    "nova_mensagem": ("nova mensagem", "new message"),
    "enviar": ("enviar", "send"),
    "anexar": ("anexar arquivos", "attach files"),
    "emoji": ("emojis", "emojis, gifs"),
    "microfone": ("mudo", "mute"),
    "mais_opcoes_chat": ("mais opções de chat", "more chat options"),
    "atualizar": ("atualizar", "refresh"),
}


class ProvedorTeamsPessoal(Provedor):
    """Teams Free: a página real do Teams no navegador controlado."""

    servico = "teams"
    suporta_chamadas = True

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 motor=None):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = pasta_sessoes or "."
        self.motor = motor
        self._rodando = False
        self._thread = None

    # ------------------------------------------------------------ pagina
    def _js(self, expressao):
        if self.motor is None:
            return None
        return self.motor.executar_js(expressao)

    def abrir(self, visivel=True):
        """Abre (ou reusa) a página pessoal do Teams no navegador."""
        if self.motor is None:
            return ""
        self.motor.abrir(URL_TEAMS_PESSOAL)
        if visivel:
            self.motor.mostrar()
        return URL_TEAMS_PESSOAL

    def esta_logado(self):
        """A página já está autenticada? (o título tem 'Chat |' quando está)"""
        titulo = self._js("document.title") or ""
        return "Chat" in titulo or "chat" in titulo.lower()

    def clicar(self, acao):
        """Clica o botão da [acao] pelo nome acessível. True se achou."""
        nomes = BOTOES.get(acao)
        if not nomes:
            return False
        import json as _json
        js = """
        (() => {
          const alvos = %s.map(n => n.toLowerCase());
          const els = [...document.querySelectorAll('button,[role=button],[role=treeitem],[role=tab]')];
          for (const e of els) {
            const rot = ((e.getAttribute('aria-label')||'') + ' ' +
                         (e.innerText||'') + ' ' +
                         (e.getAttribute('title')||'')).toLowerCase().trim();
            if (!rot) continue;
            if (alvos.some(a => rot === a || rot.startsWith(a))) { e.click(); return rot.slice(0,80); }
          }
          return '';
        })()
        """ % _json.dumps(list(nomes))
        return bool(self._js(js))

    def escrever_e_enviar(self, texto):
        """Foca a caixa, digita como teclado de verdade e aperta Enter.

        Evento de JavaScript não entrega a mensagem no Teams (o texto some da
        caixa e não chega na conversa); o CDP `Input.insertText` +
        `Input.dispatchKeyEvent` é a entrada real.
        """
        if self.motor is None:
            return False
        focado = self._js("""
        (() => {
          const caixas = [...document.querySelectorAll('[contenteditable=true],[role=textbox],textarea')];
          const caixa = caixas.find(e => /mensagem|message|digite|type/i.test(e.getAttribute('aria-label')||'')) || caixas[0];
          if (!caixa) return '';
          caixa.focus();
          return (caixa.getAttribute('aria-label') || 'caixa');
        })()
        """)
        if not focado:
            return False
        if not self.motor.digitar_texto(texto):
            return False
        return bool(self.motor.pressionar_tecla("Enter"))

    def abrir_reuniao(self):
        """Clica em 'Reunir agora' (cria a reunião na página do Teams)."""
        if self.clicar("reunir_agora"):
            return True
        return self.clicar("reunir")

    def corpo_dos_chats(self):
        """Títulos dos chats na lista lateral (para as conversas).

        A lista do Teams Free não usa role=listitem: os chats aparecem como
        linhas clicáveis ("Favoritos", "Chats", nomes). Lê os títulos pelos
        seletores que o Teams usa hoje e cai no texto da lista quando faltam.
        """
        titulos = self._js("""
        (() => {
          const vistos = [];
          const push = t => { t = (t || '').trim(); if (t && !vistos.includes(t)) vistos.push(t); };
          // a árvore de conversas do Teams Free é [role=tree][aria-label=Chats]
          const arv = document.querySelector('[role=tree]');
          if (!arv) return [];
          arv.querySelectorAll('[role=treeitem]').forEach(e => {
            const rot = (e.getAttribute('aria-label') || e.innerText || '').split('\\n')[0];
            push(rot);
          });
          return vistos.slice(0, 30);
        })()
        """)
        if titulos:
            return titulos
        # último recurso: a primeira coluna do texto do corpo
        texto = self._js("document.body && document.body.innerText") or ""
        return [linha.strip() for linha in texto.split("\n")[1:40]
                if linha.strip()][:20]

    # a árvore da janela chama estes dois: no Teams pessoal são as conversas
    # da página (não há equipes/canais separados como no Teams institucional)
    def equipes(self, limite=50):
        return []

    def chats(self, limite=50):
        return [{"id": t, "topic": t} for t in self.corpo_dos_chats()[:limite]]

    def abrir_conversa(self, nome):
        """Clica na conversa [nome] na lista lateral da página."""
        import json as _json
        js = """
        (() => {
          const alvo = %s;
          const itens = [...document.querySelectorAll('[role=listitem],[role=treeitem],li')];
          for (const it of itens) {
            const rot = (it.getAttribute('aria-label') || it.innerText || '').trim();
            if (rot.startsWith(alvo)) { it.click(); return rot.slice(0, 80); }
          }
          return '';
        })()
        """ % _json.dumps(nome)
        return bool(self._js(js))

    # -------------------------------------------------- interface Provedor
    def iniciar(self):
        if self._rodando:
            return
        self._rodando = True
        if self.motor is not None:
            # abre ou reaproveita a página do Teams (o perfil é o da conta):
            # sem isso a árvore não tem de onde ler as conversas
            try:
                self.motor.abrir(URL_TEAMS_PESSOAL)
            except Exception:                  # noqa: BLE001
                log.exception("não consegui abrir a página do Teams")
        if self.esta_logado():
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()
        else:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "Entre na conta pessoal: a janela do Teams abre para o login"))

    def parar(self):
        self._rodando = False

    def atualizar_conversas(self):
        conversas = []
        for titulo in self.corpo_dos_chats():
            conversas.append(Conversa(
                conta_id=self.conta.id, id="teams-pessoal:" + titulo[:40],
                nome=titulo, servico="teams", tipo="privada"))
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def carregar_mensagens(self, conversa_id, limite=50):
        # a página já mostra a conversa; aqui só devolve o que está visível
        texto = self._js("""
        [...document.querySelectorAll('[data-tid*=messageBody], [role=listitem]')]
          .map(e => (e.innerText||'').trim()).filter(Boolean).slice(-%d)
        """ % limite) or []
        msgs = [Mensagem(conta_id=self.conta.id, conversa_id=conversa_id,
                         id="vis-%d" % i, texto=t)
                for i, t in enumerate(texto)]
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, msgs))

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        if self.escrever_e_enviar(texto):
            self.barramento.publicar(ev.MensagemNova(
                Mensagem(conta_id=self.conta.id, conversa_id=conversa_id,
                         id="", minha=True, texto=texto), enviada_daqui=True))
        else:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto,
                "Não achei a caixa de mensagem do Teams na página"))

    def marcar_como_lida(self, conversa_id):
        return
