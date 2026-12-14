# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O painel dos servidores do Discord: a árvore de guilds e os canais.

O clique num canal de TEXTO abre a conversa na janela principal (o mesmo
caminho das outras conversas, com a fala pelo NVDA). O clique num canal de
VOZ pede ao provedor para entrar nele.

O provedor precisa estar conectado (a conta Discord ativa pelo token).
"""
import logging

import wx

log = logging.getLogger("aurora_social.discord")


class PainelDiscord(wx.Frame):
    """A janela dos servidores do Discord, do provedor passado."""

    def __init__(self, janela, provedor):
        self.janela = janela
        self.provedor = provedor
        super().__init__(None, title="Discord - servidores e canais",
                         size=(400, 660))
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        topo = wx.BoxSizer(wx.HORIZONTAL)
        topo.Add(wx.StaticText(painel, label="Servidores da sua conta:"),
                 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        recarregar = wx.Button(painel, label="Recarregar")
        recarregar.Bind(wx.EVT_BUTTON, lambda e: self._montar())
        topo.Add(recarregar, 0, wx.LEFT, 8)
        sizer.Add(topo, 0, wx.TOP | wx.BOTTOM, 4)
        self.arvore = wx.TreeCtrl(painel, style=wx.TR_HAS_BUTTONS
                                  | wx.TR_HIDE_ROOT)
        sizer.Add(self.arvore, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        self.arvore.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self._ao_ativar)
        painel.SetSizer(sizer)
        self._montar()

    def _montar(self):
        """A árvore: um ramo por servidor, com os canais dentro."""
        self.arvore.DeleteAllItems()
        raiz = self.arvore.AddRoot("Servidores")
        guilds = self.provedor._guilds if self.provedor else {}
        for gid, g in sorted(guilds.items(), key=lambda x: x[1]["nome"].lower()):
            servidor = self.arvore.AppendItem(raiz, g["nome"])
            texto = self.arvore.AppendItem(servidor, "Canais de texto")
            voz = self.arvore.AppendItem(servidor, "Canais de voz")
            for canal in g["canais"]:
                pai = texto if canal["tipo"] == "texto" else voz
                rotulo = canal["nome"]
                item = self.arvore.AppendItem(pai, rotulo)
                self.arvore.SetItemData(item, canal)
        self.arvore.ExpandAll()

    def _ao_ativar(self, evento):
        canal = self.arvore.GetItemData(evento.GetItem())
        if canal is None:
            return
        if canal["tipo"] == "texto":
            self._abrir_canal_de_texto(canal)
        else:
            self._entrar_no_canal_de_voz(canal)

    def _abrir_canal_de_texto(self, canal):
        """O canal de texto é uma conversa do Aurora: abre na janela
        principal pelo mesmo caminho das outras (com a fala)."""
        conv = self.janela.banco.conversa(self.provedor.conta.id,
                                          canal["id"]) \
            if hasattr(self.janela.banco, "conversa") else None
        if conv is None:
            wx.MessageBox("Ainda não há mensagens neste canal. Espere "
                          "chegar uma mensagem ou envie pelo histórico.",
                          "Discord", wx.OK | wx.ICON_INFORMATION)
            return
        self.janela.CallAfter(self.janela._abrir_conversa_de, conv)
        self.Close()

    def _entrar_no_canal_de_voz(self, canal):
        try:
            self.provedor._entrar_voz(canal["id"])
            wx.MessageBox(f"Entrando no canal de voz {canal['nome']}. "
                          "O microfone do computador vai para a sala.",
                          "Discord", wx.OK | wx.ICON_INFORMATION)
        except Exception as e:
            log.exception("erro ao entrar no canal de voz")
            wx.MessageBox(f"Não consegui entrar no canal de voz: {e}",
                          "Discord", wx.OK | wx.ICON_ERROR)
