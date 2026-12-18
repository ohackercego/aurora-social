# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela de entrada no Microsoft Teams.

Dois botões em vez de Sim/Não, com o texto que explica cada caminho:

- Entrar com conta institucional: OAuth 2.0 do Microsoft Graph (empresa ou
  escola). O login, o SSO e o MFA acontecem na página da Microsoft, no
  navegador; o app nunca vê a senha. Alguns tenants pedem aprovação do
  administrador para o aplicativo.
- Entrar com conta pessoal: a página do Teams Free (teams.live.com), também
  no navegador, com o login/MFA na tela.

Acessibilidade: rótulos completos, navegação por Tab, foco no primeiro botão
e o texto descritivo lido pelo leitor de tela.
"""
import wx


class DialogoLoginTeams(wx.Dialog):

    def __init__(self, pai, client_id_atual=""):
        super().__init__(pai, title="Entrar no Microsoft Teams")
        self.modo = ""
        self.client_id = ""
        self._montar(client_id_atual)

    def _montar(self, client_id_atual):
        painel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        explicacao = wx.StaticText(
            painel,
            label="Escolha como entrar. Nos dois caminhos o login, o SSO e a "
                  "verificação em duas etapas acontecem no navegador, na "
                  "página da Microsoft; o Aurora Social nunca vê a sua "
                  "senha.\n\n"
                  "Conta institucional: usa a API do Microsoft Graph, que "
                  "não aceita contas pessoais. Se a sua organização exigir, "
                  "um administrador precisa aprovar o aplicativo.\n\n"
                  "Conta pessoal: abre o Teams Free, onde a conta pessoal "
                  "entra normalmente.")
        explicacao.Wrap(520)
        sizer.Add(explicacao, 0, wx.ALL | wx.EXPAND, 12)

        rotulo = wx.StaticText(painel, label="Id do &aplicativo (client id) "
                                           "do Entra, para a conta institucional:")
        self.campo_client_id = wx.TextCtrl(painel, value=client_id_atual or "")
        sizer.Add(rotulo, 0, wx.LEFT | wx.RIGHT, 12)
        sizer.Add(self.campo_client_id, 0,
                  wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)

        self.botao_institucional = wx.Button(
            painel, wx.ID_ANY, "Entrar com conta &institucional (Graph)")
        self.botao_pessoal = wx.Button(
            painel, wx.ID_ANY, "Entrar com conta &pessoal (Teams Free)")
        self.botao_cancelar = wx.Button(painel, wx.ID_CANCEL, "Cancelar")
        for b in (self.botao_institucional, self.botao_pessoal,
                  self.botao_cancelar):
            sizer.Add(b, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 12)
            b.Bind(wx.EVT_BUTTON, self._ao_clicar)

        painel.SetSizer(sizer)
        externo = wx.BoxSizer(wx.VERTICAL)
        externo.Add(painel, 1, wx.EXPAND)
        self.SetSizerAndFit(externo)
        self.SetEscapeId(wx.ID_CANCEL)
        self.campo_client_id.SetFocus()

    def _ao_clicar(self, evento):
        botao = evento.GetEventObject()
        if botao is self.botao_institucional:
            self.modo = "institucional"
            self.client_id = self.campo_client_id.GetValue().strip()
            self.EndModal(wx.ID_OK)
        elif botao is self.botao_pessoal:
            self.modo = "pessoal"
            self.EndModal(wx.ID_OK)
        else:
            self.EndModal(wx.ID_CANCEL)
