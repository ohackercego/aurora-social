# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela para escolher para quais conversas encaminhar."""
import wx

from aurora_social.nucleo import encaminhar as enc, nova_mensagem as nm


class DialogoEncaminhar(wx.Dialog):
    """Busca por nome e lista de conversas com caixa de marcar. As marcas
    sobrevivem a uma nova busca."""

    def __init__(self, pai, destinos, rotulo_de, resumo, categorias=None,
                 titulo="Encaminhar", instrucao=None, rotulo_ok="&Encaminhar",
                 minimo=1, limite=0, marcados=(), data_de=None):
        """destinos: ver nucleo.encaminhar.destinos; rotulo_de(destino) ->
        texto da linha; resumo: o que esta sendo encaminhado; categorias:
        ver nucleo.encaminhar.categorias (sem ela nao ha o filtro Mostrar).
        titulo, instrucao, rotulo_ok, minimo, limite (0 = sem limite) e
        marcados servem a quem usa a janela para escolher outra coisa.
        data_de(destino) -> data da ultima atividade: com ela a janela tem
        os botoes de radio para ordenar (alfabetica ou mais recentes)."""
        super().__init__(pai, title=titulo,
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.todos, self.rotulo_de = destinos, rotulo_de
        self.marcados = set(marcados)       # (conta_id, conversa_id)
        self.titulo, self.minimo, self.limite = titulo, minimo, limite
        self._mostrados = []
        self.categorias = categorias
        self.modo = None
        self.data_de, self.ordem = data_de, None
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(self, label=instrucao or (
            "Encaminhar %s. Digite para buscar e marque com Espaço as "
            "conversas que vão receber." % resumo)), 0, wx.ALL, 10)
        if categorias is not None:
            lay.Add(wx.StaticText(self, label="Mostrar"), 0,
                    wx.LEFT | wx.RIGHT, 10)
            self.modo = wx.Choice(self, choices=[r for _, r in enc.MODOS],
                                  name="Mostrar")
            self.modo.SetSelection(0)
            lay.Add(self.modo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        if data_de is not None:
            self.ordem = wx.RadioBox(
                self, label="Ordenar por",
                choices=[r for _, r in nm.ORDENS], name="Ordenar por",
                majorDimension=1, style=wx.RA_SPECIFY_ROWS)
            lay.Add(self.ordem, 0, wx.EXPAND | wx.ALL, 10)
        lay.Add(wx.StaticText(self, label="Buscar conversa ou contato"), 0,
                wx.LEFT | wx.RIGHT, 10)
        self.busca = wx.TextCtrl(self, name="Buscar conversa ou contato")
        lay.Add(self.busca, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.StaticText(self, label="Conversas (Espaço marca)"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.lista = wx.CheckListBox(self, name="Conversas",
                                     size=(460, 260))
        lay.Add(self.lista, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        self.contagem = wx.StaticText(self, label="Nenhuma marcada")
        lay.Add(self.contagem, 0, wx.ALL, 10)
        botoes = self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        self.ok = self.FindWindowById(wx.ID_OK)
        self.ok.SetLabel(rotulo_ok)
        lay.Add(botoes, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetSizerAndFit(lay)
        self.busca.Bind(wx.EVT_TEXT, lambda e: self._preencher())
        if self.modo is not None:
            self.modo.Bind(wx.EVT_CHOICE, lambda e: self._preencher())
        if self.ordem is not None:
            self.ordem.Bind(wx.EVT_RADIOBOX, lambda e: self._preencher())
        self.lista.Bind(wx.EVT_CHECKLISTBOX, self._ao_marcar)
        self.Bind(wx.EVT_BUTTON, self._ok, id=wx.ID_OK)
        self._preencher()
        self.CentreOnParent()
        self.busca.SetFocus()

    def _preencher(self):
        base = self.todos
        if self.modo is not None:
            base = enc.do_modo(base, enc.MODOS[max(
                self.modo.GetSelection(), 0)][0], self.categorias)
        if self.ordem is not None:
            base = enc.ordenar(base, nm.ORDENS[max(
                self.ordem.GetSelection(), 0)][0], self.data_de)
        self._mostrados = enc.filtrar(base, self.busca.GetValue())
        self.lista.Set([self.rotulo_de(d) for d in self._mostrados])
        for i, d in enumerate(self._mostrados):
            self.lista.Check(i, (d[0], d[1]) in self.marcados)
        if self._mostrados:
            self.lista.SetSelection(0)

    def _ao_marcar(self, evt):
        i = evt.GetInt()
        if not 0 <= i < min(len(self._mostrados), self.lista.GetCount()):
            return          # a lista foi refeita antes do aviso chegar
        chave = (self._mostrados[i][0], self._mostrados[i][1])
        if self.lista.IsChecked(i):
            self.marcados.add(chave)
        else:
            self.marcados.discard(chave)
        n = len(self.marcados)
        self.contagem.SetLabel("Nenhuma marcada" if not n else
                               "1 marcada" if n == 1 else "%d marcadas" % n)

    def _ok(self, evt):
        if len(self.marcados) < self.minimo:
            wx.MessageBox("Marque pelo menos uma conversa.", self.titulo,
                          wx.OK | wx.ICON_WARNING, self)
            return
        if self.limite and len(self.marcados) > self.limite:
            wx.MessageBox("Marque no máximo %d." % self.limite, self.titulo,
                          wx.OK | wx.ICON_WARNING, self)
            return
        evt.Skip()

    def escolhidos(self):
        """[(conta_id, conversa_id, nome, tipo)] marcados."""
        return [d for d in self.todos if (d[0], d[1]) in self.marcados]
