# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O login do Discord: o token da conta — importado do navegador (o caminho
fácil) ou colado a mão. SEM webview e SEM QR Code.

O QR Code (remote-auth v2) chega ao fim da troca do ticket por token, e
o Discord exige hCaptcha sempre nesse passo — sem um resolvedor pago, a
aba nunca concluía. O caminho local (importar do navegador, veja
discord_token_navegador.py) entrega o mesmo token sem captcha e sem
terceiro, então o QR saiu da interface.
"""
import wx


class DialogoLoginDiscord(wx.Dialog):
    """O login do Discord pelo token: importado do navegador ou colado."""

    def __init__(self, pai):
        super().__init__(pai, title="Conectar ao Discord", size=(560, 420))
        self.token = ""
        self._ok = False
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        aviso = wx.StaticText(painel, label=(
            "Aviso: o Discord proibe automacao de contas de usuario. Use a "
            "sua propria conta e assuma o risco de suspensao."))
        aviso.Wrap(520)
        sizer.Add(aviso, 0, wx.ALL, 10)

        sizer.Add(wx.StaticText(painel, label=(
            "Mais facil: toque em IMPORTAR DO NAVEGADOR — o app acha o "
            "token no perfil do navegador desta maquina (Chrome, Edge, "
            "Brave, Vivaldi, Opera, Firefox), so leitura.")), 0, wx.ALL, 8)
        sizer.Add(wx.StaticText(painel, label=(
            "Ou a mao: abra o site do Discord no navegador e entre na "
            "conta, aperte F12, va em Application > Local Storage > "
            "https://discord.com e copie o valor da chave \"token\".")),
                  0, wx.ALL, 8)
        sizer.Add(wx.StaticText(painel, label="Token da conta:"),
                  0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.campo = wx.TextCtrl(painel, style=wx.TE_PASSWORD)
        sizer.Add(self.campo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        botao_importar = wx.Button(painel, label="IMPORTAR DO NAVEGADOR")
        botao_importar.Bind(wx.EVT_BUTTON, self._importar_do_navegador)
        sizer.Add(botao_importar, 0, wx.ALIGN_RIGHT | wx.LEFT
                  | wx.RIGHT, 10)
        botao_ok = wx.Button(painel, wx.ID_OK, "Conectar")
        botao_ok.SetDefault()
        botao_ok.Bind(wx.EVT_BUTTON, self._conectar)
        sizer.Add(botao_ok, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        linha = wx.BoxSizer(wx.HORIZONTAL)
        botao_cancelar = wx.Button(painel, wx.ID_CANCEL, "Cancelar")
        botao_cancelar.Bind(wx.EVT_BUTTON, self._cancelar)
        linha.Add(botao_cancelar, 0)
        sizer.Add(linha, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        painel.SetSizer(sizer)
        self.Bind(wx.EVT_CLOSE, self._cancelar)

    def _conectar(self, evento):
        self.token = self.campo.GetValue().strip()
        if not self.token:
            wx.MessageBox("Cole o token da conta para conectar.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._ok = True
        self.EndModal(wx.ID_OK)

    def _importar_do_navegador(self, evento):
        """Acha o token nos navegadores locais e usa o que a pessoa
        confirmar — sem captcha, sem colar nada a mao."""
        from aurora_social.interface import discord_token_navegador
        achados = discord_token_navegador.achar_tokens()
        if not achados:
            wx.MessageBox("Não achei token do Discord nos navegadores "
                          "desta máquina.", "Importar do navegador",
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        if len(achados) > 1:
            dialogo = wx.SingleChoiceDialog(
                self, "Achei mais de um token nos navegadores. Qual usar?",
                "Importar do navegador",
                ["%s — %s..." % (rotulo, tok[:8]) for rotulo, tok
                 in achados])
            if dialogo.ShowModal() != wx.ID_OK:
                return
            rotulo, tok = achados[dialogo.GetSelection()]
        else:
            rotulo, tok = achados[0]
        if wx.MessageBox("Usar o token achado no %s? (%s...%s)"
                         % (rotulo, tok[:8], tok[-4:]),
                         "Importar do navegador",
                         wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return
        self.token = tok
        self._ok = True
        self.EndModal(wx.ID_OK)

    def _cancelar(self, evento):
        if self._ok or self.token:
            self.EndModal(wx.ID_OK)
        else:
            self.EndModal(wx.ID_CANCEL)
