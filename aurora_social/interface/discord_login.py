# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O login do Discord: QR Code escaneado pelo celular (o caminho facil)
ou token colado — SEM webview.

A aba "Escanear QR" roda o protocolo oficial de login remoto do Discord
(WebSocket + RSA, veja discord_qr.py): o app mostra o QR na janela
nativa, o usuario escaneia com o aplicativo do Discord no celular,
confirma, e o token chega sozinho. A aba "Colar token" fica como
alternativa para quem ja tem o token em maos. A operacao do Discord
depois disso e toda nativa (wx), igual a das outras conversas.
"""
import wx

from aurora_social.interface.discord_qr import LoginQrDiscord


class DialogoLoginDiscord(wx.Dialog):
    """O login do Discord: duas abas nativas, Escanear QR e Colar token."""

    def __init__(self, pai):
        super().__init__(pai, title="Conectar ao Discord", size=(560, 560))
        self.token = ""
        self.sessao_qr = None
        self._ok = False
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        aviso = wx.StaticText(painel, label=(
            "Aviso: o Discord proibe automacao de contas de usuario. Use a "
            "sua propria conta e assuma o risco de suspensao."))
        aviso.Wrap(520)
        sizer.Add(aviso, 0, wx.ALL, 10)

        abas = wx.Notebook(painel)
        aba_qr = wx.Panel(abas)
        aba_token = wx.Panel(abas)
        abas.AddPage(aba_qr, "Escanear QR")
        abas.AddPage(aba_token, "Colar token")
        sizer.Add(abas, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self._montar_aba_qr(aba_qr)
        self._montar_aba_token(aba_token)

        linha = wx.BoxSizer(wx.HORIZONTAL)
        botao_cancelar = wx.Button(painel, wx.ID_CANCEL, "Cancelar")
        botao_cancelar.Bind(wx.EVT_BUTTON, self._cancelar)
        linha.Add(botao_cancelar, 0)
        sizer.Add(linha, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        painel.SetSizer(sizer)
        self.Bind(wx.EVT_CLOSE, self._cancelar)

    # ------------------------------------------------- aba 1: o QR
    def _montar_aba_qr(self, aba):
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.status_qr = wx.StaticText(aba, label=(
            "Toque em ESCANEAR QR e abra o Discord no celular."))
        self.status_qr.Wrap(500)
        sizer.Add(self.status_qr, 0, wx.ALL, 8)
        self.area_qr = wx.ScrolledWindow(aba, size=(300, 300),
                                         style=wx.BORDER_SUNKEN)
        self.area_qr.SetScrollRate(4, 4)
        sizer.Add(self.area_qr, 1, wx.EXPAND | wx.ALL, 8)
        botao = wx.Button(aba, label="ESCANEAR QR")
        botao.Bind(wx.EVT_BUTTON, self._iniciar_qr)
        sizer.Add(botao, 0, wx.ALIGN_CENTER | wx.BOTTOM, 8)
        aba.SetSizer(sizer)

    def _iniciar_qr(self, evento):
        if self.sessao_qr:
            self.sessao_qr.cancelar()
        self._limpar_qr()
        self.status_qr.SetLabel("Conectando ao Discord...")
        self.sessao_qr = LoginQrDiscord(ao_qr=self._mostrar_qr,
                                        ao_status=self._status_qr)

    def _limpar_qr(self):
        for filho in self.area_qr.GetChildren():
            filho.Destroy()
        self.area_qr.Layout()

    def _mostrar_qr(self, imagem):
        if imagem is None:
            if self.sessao_qr and self.sessao_qr.token:
                self.token = self.sessao_qr.token
                self.EndModal(wx.ID_OK)     # login concluido pelo QR
            return
        wx.CallAfter(self._desenhar_qr, imagem)

    def _desenhar_qr(self, imagem):
        self._limpar_qr()
        import io
        foto = wx.Image(io.BytesIO(imagem))
        escala = min(280 / foto.GetWidth(), 280 / foto.GetHeight())
        foto = foto.Scale(int(foto.GetWidth() * escala),
                          int(foto.GetHeight() * escala),
                          wx.IMAGE_QUALITY_HIGH)
        quadro = wx.StaticBitmap(self.area_qr, bitmap=wx.Bitmap(foto))
        self.area_qr.Layout()

    def _status_qr(self, texto):
        wx.CallAfter(self.status_qr.SetLabel, texto)

    # ------------------------------------------------- aba 2: o token
    def _montar_aba_token(self, aba):
        sizer = wx.BoxSizer(wx.VERTICAL)
        aviso = wx.StaticText(aba, label=(
            "Alternativa: cole o token da conta.\n"
            "1. Abra o site do Discord no navegador e entre na conta.\n"
            "2. Aperte F12 e va em Application > Local Storage > "
            "https://discord.com.\n"
            "3. Copie o valor da chave \"token\" e cole abaixo."))
        aviso.Wrap(500)
        sizer.Add(aviso, 0, wx.ALL, 8)
        sizer.Add(wx.StaticText(aba, label="Token da conta:"),
                  0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.campo = wx.TextCtrl(aba, style=wx.TE_PASSWORD)
        sizer.Add(self.campo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        botao_ok = wx.Button(aba, wx.ID_OK, "Conectar")
        botao_ok.SetDefault()
        botao_ok.Bind(wx.EVT_BUTTON, self._conectar)
        sizer.Add(botao_ok, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        aba.SetSizer(sizer)

    def _conectar(self, evento):
        self.token = self.campo.GetValue().strip()
        if not self.token:
            wx.MessageBox("Cole o token da conta para conectar.", "Discord",
                          wx.OK | wx.ICON_WARNING, self)
            return
        self._ok = True
        self.EndModal(wx.ID_OK)

    # ------------------------------------------------- o fechamento
    def _cancelar(self, evento):
        if self.sessao_qr:
            self.sessao_qr.cancelar()
        if self._ok or self.token:
            self.EndModal(wx.ID_OK)
        else:
            self.EndModal(wx.ID_CANCEL)
