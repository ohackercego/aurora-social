# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela "Dispositivos de som": a saida (onde tocam os audios e a chamada) e o
microfone (onde se grava a voz e se fala na chamada). A primeira opcao de cada
lista e "Padrão do Windows"."""
import wx

from aurora_social.midia import dispositivos


class DialogoDispositivos(wx.Dialog):
    def __init__(self, pai, microfones, saidas, microfone="", saida="",
                 notificacao=""):
        super().__init__(pai, title="Dispositivos de som",
                         style=wx.DEFAULT_DIALOG_STYLE)
        self.itens_mic, pos_mic = dispositivos.opcoes(microfones, microfone)
        self.itens_saida, pos_saida = dispositivos.opcoes(saidas, saida)
        self.itens_aviso, pos_aviso = dispositivos.opcoes(saidas, notificacao)
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(
            self, label="Vale para tocar áudios, gravar e chamadas."),
            0, wx.ALL, 12)
        # Cada rotulo e criado logo antes da sua caixa: o leitor de tela
        # associa a caixa ao texto que vem imediatamente antes dela, na ordem
        # de criacao (rotulos criados depois das caixas ficavam sem dono).
        self.escolha_saida = self._campo(
            lay, "Saída de &som (alto-falantes ou fone):",
            self.itens_saida, pos_saida, "Saída de som")
        self.escolha_mic = self._campo(
            lay, "&Microfone:", self.itens_mic, pos_mic, "Microfone")
        self.escolha_aviso = self._campo(
            lay, "Saída dos sons de a&viso do Aurora Social (mensagens novas, "
                 "toques, bipes):", self.itens_aviso, pos_aviso,
            "Saída dos sons de aviso")
        botoes = self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        if botoes is not None:
            lay.Add(botoes, 0, wx.EXPAND | wx.ALL, 12)
        self.SetSizerAndFit(lay)
        self.escolha_saida.SetFocus()

    def _campo(self, lay, rotulo, itens, posicao, nome):
        """Rotulo e caixa combinada, nesta ordem."""
        lay.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.RIGHT, 12)
        escolha = wx.Choice(self, choices=itens, name=nome)
        escolha.SetSelection(posicao)
        lay.Add(escolha, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        return escolha

    def escolhidos(self):
        """(microfone, saida, aviso): o nome, ou vazio para o padrão do
        Windows."""
        return (dispositivos.nome_escolhido(
                    self.itens_mic, self.escolha_mic.GetSelection()),
                dispositivos.nome_escolhido(
                    self.itens_saida, self.escolha_saida.GetSelection()),
                dispositivos.nome_escolhido(
                    self.itens_aviso, self.escolha_aviso.GetSelection()))


def escolher(pai, microfone="", saida="", notificacao=""):
    """Abre a janela com os dispositivos do Windows. Devolve (microfone,
    saida, aviso) ou None se a pessoa cancelar."""
    microfones, saidas = dispositivos.listar()
    dlg = DialogoDispositivos(pai, microfones, saidas, microfone, saida,
                              notificacao)
    try:
        if dlg.ShowModal() != wx.ID_OK:
            return None
        return dlg.escolhidos()
    finally:
        dlg.Destroy()
