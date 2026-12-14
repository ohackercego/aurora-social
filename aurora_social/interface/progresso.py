# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela com uma barra de progresso de verdade (wx.Gauge).

Para quem usa leitor de tela a barra diz mais do que a fala: o NVDA toca bipes
que sobem do grave ao agudo conforme ela avança, e isso só acontece com uma
barra de progresso na janela em primeiro plano. Por isso os avanços longos
(atualização, instalar, backup, download pedido, envio grande) abrem esta
janela em vez de só falar "20 por cento".

O Aurora Social não fala nem escreve a porcentagem: quem decide se a barra fala,
bipa, os dois ou fica quieta é a configuração de barras de progresso do
próprio NVDA. O texto da janela diz só a etapa ("Baixando a versão...",
"Copiando as mídias") e a etapa é falada (por `falar`) quando muda, nunca a
cada avanço.
"""
import wx


class JanelaDeProgresso(wx.Dialog):
    """Janela sem modal: quem a abriu continua rodando e chama `atualizar`.

    `ao_cancelar`: se vier, a janela tem o botão Cancelar (e Esc também
    cancela) e a função é chamada uma vez. Sem ela, Esc só fecha a janela.
    Sem Enter padrão: um Enter perdido de quem digita não cancela nada."""

    def __init__(self, pai, titulo, texto="", ao_cancelar=None, falar=None):
        super().__init__(pai, title=titulo, style=wx.CAPTION | wx.SYSTEM_MENU)
        self._ao_cancelar = ao_cancelar
        self._falar = falar
        self._etapa = texto or titulo
        self._cancelada = False
        self._fechada = False
        lay = wx.BoxSizer(wx.VERTICAL)
        self.rotulo = wx.StaticText(self, label=texto or titulo,
                                    size=(380, -1))
        lay.Add(self.rotulo, 0, wx.ALL | wx.EXPAND, 10)
        self.barra = wx.Gauge(self, range=100, size=(380, 24), name=titulo)
        lay.Add(self.barra, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)
        self.botao = None
        linha = wx.BoxSizer(wx.HORIZONTAL)
        # esconde a janela e o trabalho segue; Ctrl+Shift+O traz de volta
        self.b_ocultar = wx.Button(self, wx.ID_ANY, "&Ocultar")
        self.b_ocultar.Bind(wx.EVT_BUTTON, lambda e: self.ocultar())
        linha.Add(self.b_ocultar, 0, wx.RIGHT, 8)
        if ao_cancelar is not None:
            self.botao = wx.Button(self, wx.ID_CANCEL, "&Cancelar")
            self.botao.Bind(wx.EVT_BUTTON, lambda e: self.cancelar())
            linha.Add(self.botao, 0)
        lay.Add(linha, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetSizerAndFit(lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.Bind(wx.EVT_CLOSE, self._ao_fechar)
        self.CentreOnParent()

    @property
    def cancelada(self):
        return self._cancelada

    @property
    def aberta(self):
        return not self._fechada

    def mostrar(self):
        """Abre a janela em primeiro plano (o NVDA só toca os bipes da barra
        da janela ativa), sem pegar o Enter de quem estava digitando."""
        self.Show()
        self.Raise()

    def atualizar(self, percentual=None, texto=None):
        """`percentual` de 0 a 100; sem ele (None), a barra só anda (não se
        sabe quanto falta). `texto` é a etapa: o rótulo só muda, e a etapa só
        é falada, quando ela é outra (nunca a cada avanço da barra)."""
        if self._fechada:
            return
        try:
            if texto and texto != self._etapa:
                self._etapa = texto
                self.rotulo.SetLabel(texto)
                if self._falar is not None:
                    self._falar(texto)
            if percentual is None:
                self.barra.Pulse()
            else:
                self.barra.SetValue(max(0, min(100, int(percentual))))
        except RuntimeError:
            # a janela dona fechou e levou a barra junto (fechar os detalhes
            # com o download em andamento): o resto das atualizacoes e ignorado
            self._fechada = True

    def ocultar(self):
        """Esconde a janela sem cancelar nada: quem abriu segue atualizando,
        e a janela fecha sozinha quando o trabalho termina."""
        app = wx.GetApp()
        topo = app.GetTopWindow() if app else None
        if topo is not None and hasattr(topo, "_ocultar_janela"):
            topo._ocultar_janela(self, self.GetTitle())
        else:
            self.Hide()

    def cancelar(self):
        if self._cancelada or self._ao_cancelar is None:
            return
        self._cancelada = True
        if self.botao is not None:
            self.botao.Enable(False)
        self.rotulo.SetLabel("Cancelando...")
        self._ao_cancelar()

    def _ao_fechar(self, evt):
        # o X ou Esc: com cancelamento possivel, cancela; senao so esconde
        if self._ao_cancelar is not None and not self._cancelada:
            self.cancelar()
            return
        evt.Skip()

    def fechar(self):
        """Fecha de vez (o trabalho terminou)."""
        if self._fechada:
            return
        self._fechada = True
        try:
            self.Destroy()
        except RuntimeError:
            pass
