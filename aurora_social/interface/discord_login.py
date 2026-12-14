# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O login do Discord: o token colado pelo usuario, SEM webview.

O Aurora Social nao abre navegador nem webview nenhum para o Discord.
O usuario entra na conta dele no site do Discord, copia o token do
DevTools (F12 > Application > Local Storage > discord.com > "token") e
cola na caixa deste dialogo — o mesmo caminho que quem conhece clientes
alternativos ja usa. A operacao do Discord depois disso e toda nativa
(wx), igual a das outras conversas.
"""
import wx


class DialogoLoginDiscord(wx.Dialog):
    """O dialogo onde o usuario cola o token da conta dele do Discord."""

    def __init__(self, pai):
        super().__init__(pai, title="Conectar ao Discord", size=(560, 400))
        self.token = ""
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        aviso = wx.StaticText(painel, label=(
            "Aviso: o Discord proibe automacao de contas de usuario. Use a "
            "sua propria conta e assuma o risco de suspensao.\n\n"
            "Como pegar o token:\n"
            "1. Abra o site do Discord no navegador e entre na conta.\n"
            "2. Aperte F12 e va em Application (Aplicativo) > Local Storage "
            "> https://discord.com.\n"
            "3. Copie o valor da chave \"token\".\n"
            "4. Cole na caixa abaixo e toque em Conectar."))
        aviso.Wrap(520)
        sizer.Add(aviso, 0, wx.ALL, 10)

        sizer.Add(wx.StaticText(painel, label="Token da conta:"),
                  0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.campo = wx.TextCtrl(painel, style=wx.TE_PASSWORD)
        sizer.Add(self.campo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        linha = wx.BoxSizer(wx.HORIZONTAL)
        botao_ok = wx.Button(painel, wx.ID_OK, "Conectar")
        botao_ok.SetDefault()
        botao_ok.Bind(wx.EVT_BUTTON, self._conectar)
        botao_cancelar = wx.Button(painel, wx.ID_CANCEL, "Cancelar")
        linha.Add(botao_ok, 0, wx.RIGHT, 6)
        linha.Add(botao_cancelar, 0)
        sizer.Add(linha, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        painel.SetSizer(sizer)

    def _conectar(self, evento):
        self.token = self.campo.GetValue().strip()
        if not self.token:
            wx.MessageBox("Cole o token da conta para conectar.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        self.EndModal(wx.ID_OK)
