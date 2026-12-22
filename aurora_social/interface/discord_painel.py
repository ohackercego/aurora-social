# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""A janela do Discord no padrao do Aurora Social: 3 camadas.

- A arvore (a esquerda): os servidores e, em cada um, os canais.
- A lista de canais (o meio): os canais de texto do servidor selecionado.
- A lista de mensagens (a direita): as mensagens do canal selecionado.
- O rodape: a caixa de texto para escrever e o botao enviar.

A interface e NATIVA (wx) — igual a das conversas de WhatsApp, Telegram e
Signal; nenhuma webview. A fala segue o mesmo motor das outras telas.
"""
import logging

import wx

from aurora_social.acessibilidade.fala import Fala

log = logging.getLogger("aurora_social.discord")


class PainelDiscord(wx.Frame):
    """A janela do Discord (a arvore, os canais, as mensagens e o envio)."""

    def __init__(self, janela, provedor):
        self.janela = janela
        self.provedor = provedor
        self.fala = Fala()
        super().__init__(None, title="Discord - servidores, canais e "
                                     "mensagens", size=(1100, 700))
        painel = wx.Panel(self)
        raiz = wx.BoxSizer(wx.VERTICAL)

        topo = wx.BoxSizer(wx.HORIZONTAL)
        topo.Add(wx.StaticText(painel, label="Servidores:"), 0,
                 wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        recarregar = wx.Button(painel, label="Recarregar")
        recarregar.Bind(wx.EVT_BUTTON, lambda e: self._montar_arvore())
        topo.Add(recarregar, 0, wx.LEFT, 8)
        self.rotulo_servidor = wx.StaticText(painel, label="")
        topo.Add(self.rotulo_servidor, 1, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        raiz.Add(topo, 0, wx.TOP | wx.BOTTOM, 4)

        camadas = wx.BoxSizer(wx.HORIZONTAL)

        coluna_arvore = wx.BoxSizer(wx.VERTICAL)
        coluna_arvore.Add(wx.StaticText(painel, label="Servidores e canais"),
                          0, wx.BOTTOM, 2)
        self.arvore = wx.TreeCtrl(painel, size=(280, 0),
                                  style=wx.TR_HAS_BUTTONS | wx.TR_HIDE_ROOT)
        self.arvore.Bind(wx.EVT_TREE_SEL_CHANGED, self._ao_selecionar)
        self.arvore.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self._ao_ativar)
        coluna_arvore.Add(self.arvore, 1, wx.EXPAND)
        camadas.Add(coluna_arvore, 0, wx.EXPAND | wx.LEFT, 8)

        coluna_canais = wx.BoxSizer(wx.VERTICAL)
        coluna_canais.Add(wx.StaticText(painel, label="Canais de texto"), 0,
                          wx.BOTTOM, 2)
        self.canais = wx.ListBox(painel, size=(220, 0))
        self.canais.Bind(wx.EVT_LISTBOX, self._ao_escolher_canal)
        coluna_canais.Add(self.canais, 1, wx.EXPAND)
        camadas.Add(coluna_canais, 0, wx.EXPAND | wx.LEFT, 8)

        coluna_msgs = wx.BoxSizer(wx.VERTICAL)
        coluna_msgs.Add(wx.StaticText(painel, label="Mensagens do canal"), 0,
                        wx.BOTTOM, 2)
        self.mensagens = wx.ListBox(painel, style=wx.LB_ALWAYS_SB)
        coluna_msgs.Add(self.mensagens, 1, wx.EXPAND)
        camadas.Add(coluna_msgs, 1, wx.EXPAND | wx.LEFT, 8)

        raiz.Add(camadas, 1, wx.EXPAND)

        rodape = wx.BoxSizer(wx.HORIZONTAL)
        rodape.Add(wx.StaticText(painel, label="Mensagem:"), 0,
                   wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        self.campo = wx.TextCtrl(painel, style=wx.TE_PROCESS_ENTER)
        self.campo.Bind(wx.EVT_TEXT_ENTER, lambda e: self._enviar())
        rodape.Add(self.campo, 1, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 6)
        self.botao_enviar = wx.Button(painel, label="Enviar")
        self.botao_enviar.Bind(wx.EVT_BUTTON, lambda e: self._enviar())
        rodape.Add(self.botao_enviar, 0, wx.LEFT | wx.RIGHT, 6)
        raiz.Add(rodape, 0, wx.EXPAND | wx.TOP | wx.BOTTOM, 6)

        painel.SetSizer(raiz)
        self.Centre()
        self._montar_arvore()
        try:
            self.arvore.SetFocus()
        except Exception:
            pass
        try:
            self.fala.falar(
                "Painel do Discord. Servidores e canais, "
                "canais de texto e mensagens do canal. "
                "Use as setas para navegar.", interromper=True)
        except Exception:
            pass

    # ---------- camada 1: a arvore ----------
    def _montar_arvore(self):
        """A arvore: um ramo por servidor, com os canais dentro."""
        self.arvore.DeleteAllItems()
        self.canais.Clear()
        self.mensagens.Clear()
        self.rotulo_servidor.SetLabel("")
        raiz = self.arvore.AddRoot("Servidores")
        guilds = self.provedor._guilds if self.provedor else {}
        for gid, g in sorted(guilds.items(),
                             key=lambda x: x[1]["nome"].lower()):
            servidor = self.arvore.AppendItem(raiz, g["nome"])
            for canal in g["canais"]:
                rotulo = ("# " if canal["tipo"] == "texto" else "🔊 ")
                item = self.arvore.AppendItem(servidor, rotulo + canal["nome"])
                self.arvore.SetItemData(item, {"guild": g, "canal": canal})
        self.arvore.ExpandAll()
        self.fala.falar(
            "Discord: %d servidores." % len(guilds), interromper=True)

    def _ao_selecionar(self, evento):
        dados = self.arvore.GetItemData(evento.GetItem())
        if dados is None:
            return
        guild, canal = dados["guild"], dados["canal"]
        if canal["tipo"] != "texto":
            return
        self._preencher_canais(guild, canal["id"])

    def _ao_ativar(self, evento):
        dados = self.arvore.GetItemData(evento.GetItem())
        if dados is None:
            return
        guild, canal = dados["guild"], dados["canal"]
        if canal["tipo"] == "texto":
            self._preencher_canais(guild, canal["id"])
            self._abrir_canal(canal)
        else:
            self._entrar_no_canal_de_voz(canal)

    # ---------- camada 2: a lista de canais ----------
    def _preencher_canais(self, guild, canal_escolhido=None):
        self.canais.Clear()
        self._canais_atuais = [c for c in guild["canais"]
                               if c["tipo"] == "texto"]
        for canal in self._canais_atuais:
            self.canais.Append("# " + canal["nome"])
        if canal_escolhido:
            for i, canal in enumerate(self._canais_atuais):
                if canal["id"] == canal_escolhido:
                    self.canais.SetSelection(i)
                    break
        self.rotulo_servidor.SetLabel(guild["nome"])

    def _ao_escolher_canal(self, evento):
        i = self.canais.GetSelection()
        if i >= 0 and i < len(self._canais_atuais):
            self._abrir_canal(self._canais_atuais[i])

    # ---------- camada 3: a lista de mensagens ----------
    def _abrir_canal(self, canal):
        self._canal_atual = canal
        self.mensagens.Clear()
        self.fala.falar("Canal %s." % canal["nome"], interromper=True)
        try:
            msgs = self.provedor.carregar_mensagens(canal["id"], 50)
        except Exception:
            log.exception("erro ao ler o canal %s", canal["nome"])
            msgs = []
        for m in msgs:
            self.mensagens.Append("%s: %s" % (m.autor, m.texto or "[mídia]"))
        if msgs:
            self.mensagens.SetSelection(self.mensagens.GetCount() - 1)
        else:
            self.mensagens.Append("(sem mensagens ainda)")
        try:
            self.provedor.marcar_como_lida(canal["id"])
        except Exception:
            pass

    # ---------- o envio ----------
    def _enviar(self):
        texto = self.campo.GetValue().strip()
        if not texto or not getattr(self, "_canal_atual", None):
            return
        try:
            self.provedor.enviar_texto(self._canal_atual["id"], texto)
        except Exception as e:
            log.exception("erro ao enviar")
            self.fala.falar("Não consegui enviar: %s" % e)
            wx.MessageBox("Não consegui enviar: %s" % e, "Discord",
                          wx.OK | wx.ICON_ERROR, self)
            return
        self.campo.Clear()
        self.mensagens.Append("Você: %s" % texto)
        self.mensagens.SetSelection(self.mensagens.GetCount() - 1)

    def _entrar_no_canal_de_voz(self, canal):
        try:
            self.provedor._entrar_voz(canal["id"])
            self.fala.falar("Entrando no canal de voz %s." % canal["nome"],
                            interromper=True)
        except Exception as e:
            log.exception("erro ao entrar no canal de voz")
            wx.MessageBox("Não consegui entrar no canal de voz: %s" % e,
                          "Discord", wx.OK | wx.ICON_ERROR)
