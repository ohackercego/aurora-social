# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela de adição da conta do Google Meet.

Pede o que o OAuth do Google precisa e deixa os escopos serem colados à mão:

- Id do cliente OAuth (obrigatório: vem do Google Cloud do projeto).
- Segredo do cliente (opcional: alguns clientes do Google o exigem na troca
  do token, mesmo em app instalado; o PKCE é a proteção real).
- Escopos (opcional, um por linha ou separados por espaço): o padrão são os
  da Meet REST API v2. Escopos novos podem ser colados aqui, por exemplo os
  da Media API (captura de áudio/vídeo), que exigem acesso aprovado pelo
  Google.

Acessibilidade: rótulo completo em cada campo, campo de escopos com várias
linhas, Tab entre os campos e foco no primeiro.
"""
import wx

ESCOPOS_PADRAO = (
    "https://www.googleapis.com/auth/meetings.space.created "
    "https://www.googleapis.com/auth/meetings.space.readonly"
)


class DialogoMeet(wx.Dialog):

    def __init__(self, pai):
        super().__init__(pai, title="Adicionar o Google Meet")
        self.client_id = ""
        self.client_secret = ""
        self.escopos = ""
        self._montar()

    def _montar(self):
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        explicacao = wx.StaticText(
            painel,
            label="O Meet usa a API oficial do Google. Crie o cliente OAuth no "
                  "Google Cloud (gratuito) e cole os dados aqui. O login "
                  "acontece no navegador, na página do Google; o Aurora nunca "
                  "vê a sua senha.")
        explicacao.Wrap(520)
        sizer.Add(explicacao, 0, wx.ALL | wx.EXPAND, 12)

        rot_id = wx.StaticText(painel, label="Id do cliente &OAuth:")
        self.campo_id = wx.TextCtrl(painel)
        sizer.Add(rot_id, 0, wx.LEFT | wx.RIGHT, 12)
        sizer.Add(self.campo_id, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)

        rot_segredo = wx.StaticText(
            painel, label="Segredo do cliente (se o Google pedir):")
        self.campo_segredo = wx.TextCtrl(painel, style=wx.TE_PASSWORD)
        sizer.Add(rot_segredo, 0, wx.LEFT | wx.RIGHT, 12)
        sizer.Add(self.campo_segredo, 0,
                  wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)

        rot_escopos = wx.StaticText(
            painel, label="&Escopos (opcional; um por linha ou por espaço):")
        self.campo_escopos = wx.TextCtrl(
            painel, value=ESCOPOS_PADRAO,
            style=wx.TE_MULTILINE, size=(-1, 80))
        sizer.Add(rot_escopos, 0, wx.LEFT | wx.RIGHT, 12)
        sizer.Add(self.campo_escopos, 0,
                  wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)

        self.botao_ok = wx.Button(painel, wx.ID_OK, "Adicionar a conta")
        self.botao_cancelar = wx.Button(painel, wx.ID_CANCEL, "Cancelar")
        self.botao_ok.SetDefault()
        for b in (self.botao_ok, self.botao_cancelar):
            sizer.Add(b, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)
        self.botao_ok.Bind(wx.EVT_BUTTON, self._ao_adicionar)

        painel.SetSizer(sizer)
        externo = wx.BoxSizer(wx.VERTICAL)
        externo.Add(painel, 1, wx.EXPAND)
        self.SetSizerAndFit(externo)
        self.SetEscapeId(wx.ID_CANCEL)
        self.campo_id.SetFocus()

    def _ao_adicionar(self, evento):
        self.client_id = self.campo_id.GetValue().strip()
        self.client_secret = self.campo_segredo.GetValue().strip()
        self.escopos = " ".join(self.campo_escopos.GetValue().split())
        if not self.client_id:
            wx.MessageBox("Informe o id do cliente OAuth do Google.",
                          "Adicionar o Google Meet", wx.OK | wx.ICON_WARNING,
                          self)
            self.campo_id.SetFocus()
            return
        self.EndModal(wx.ID_OK)
