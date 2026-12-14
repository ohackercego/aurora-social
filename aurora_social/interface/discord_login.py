# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O assistente de login do Discord: uma janela abre o discord.com/login.

O usuário entra como preferir (QR escaneado pelo celular, senha, passkey -
todas as vias do site oficial). Depois que o login fecha, o token da sessão
fica no localStorage do Discord web e o assistente o captura (o mesmo valor
que o usuário veria pelo F12) e devolve ao chamador, que grava na conta.

Este webview é APENAS para o login: a operação do Discord fica na
interface nativa do Aurora Social.
"""
import wx
import wx.html2

URL_LOGIN = "https://discord.com/login"
TOKEN_SCRIPT = ("(function(){ try { var t = localStorage.getItem('token');"
                " if (t && t[0] == '\"') { t = JSON.parse(t); }"
                " return t || ''; } catch(e) { return ''; } })()")


class DialogoLoginDiscord(wx.Dialog):
    """A janela de login. Ao fechar com sucesso, devolve o token."""

    def __init__(self, pai):
        super().__init__(pai, title="Discord - entrar com a sua conta",
                         size=(430, 660))
        sizer = wx.BoxSizer(wx.VERTICAL)
        aviso = wx.StaticText(
            self, label="Logue no Discord como preferir: escaneie o código "
                        "QR com o aplicativo do celular, ou digite e-mail e "
                        "senha. Assim que o login fechar, o Aurora Social "
                        "pega o acesso sozinho e esta janela fecha.")
        aviso.Wrap(396)
        sizer.Add(aviso, 0, wx.ALL, 8)
        self.web = wx.html2.WebView.New(self)
        sizer.Add(self.web, 1, wx.EXPAND | wx.ALL, 4)
        self.SetSizer(sizer)
        self.web.LoadURL(URL_LOGIN)
        self.token = ""
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._procurar_token, self.timer)
        self.timer.Start(2000)          # procura o token a cada 2 s

    def _procurar_token(self, evento):
        def fim(resultado, sucesso):
            token = (resultado or "").strip().strip('"')
            if sucesso and token:
                self.timer.Stop()
                self.token = token
                self.EndModal(wx.ID_OK)
        try:
            self.web.RunScript(TOKEN_SCRIPT, fim)
        except Exception:
            pass                        # o webview pode estar navegando
