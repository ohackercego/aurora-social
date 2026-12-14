# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janelas das ferramentas de grupo: pedidos de entrada (aprovar e recusar) e
link de convite com QR Code. Controles nativos do wx, para o leitor de tela;
as chamadas ao servico rodam fora da thread da interface."""
import logging
import threading

import wx

from aurora_social.interface import dialogos
from aurora_social.nucleo import grupo as ng

log = logging.getLogger("aurora_social.grupo")


class DialogoPedidos(wx.Dialog):
    """Quem pediu para entrar no grupo: aprovar ou recusar os escolhidos."""

    def __init__(self, pai, prov, conversa_id, nome, fala):
        super().__init__(pai, title="Pedidos de entrada em %s" % nome,
                         size=(600, 460),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.prov, self.cid, self.fala = prov, conversa_id, fala
        self.pedidos = []
        self.ocupado = False
        lay = wx.BoxSizer(wx.VERTICAL)
        self.resumo = wx.StaticText(self, label="Carregando os pedidos...")
        lay.Add(self.resumo, 0, wx.ALL, 10)
        rotulo = "Pedidos (Control Espaço marca mais de um)"
        lay.Add(wx.StaticText(self, label=rotulo), 0, wx.LEFT | wx.RIGHT, 10)
        # lista simples como as demais do app (a de selecao estendida nao
        # era lida pelo leitor de tela); marcar varios = Control Espaco
        self.lista = wx.ListBox(self, name=rotulo)
        lay.Add(self.lista, 1, wx.EXPAND | wx.ALL, 10)
        from aurora_social.interface.marcas import Marcas
        self.marcas = Marcas(self.lista, lambda t: self.fala.falar(
            t, interromper=True), chave=lambda p: p["id"], dono=self)
        self.Bind(wx.EVT_CHAR_HOOK, self._tecla)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        for rotulo, funcao in (("&Aprovar", lambda: self.responder(True)),
                               ("&Recusar", lambda: self.responder(False)),
                               ("A&tualizar", self.carregar)):
            b = wx.Button(self, label=rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT, 6)
        linha.Add(wx.Button(self, wx.ID_CANCEL, "&Fechar"), 0)
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.CentreOnParent()
        self.carregar()

    def carregar(self):
        if self.ocupado:
            return
        self.ocupado = True
        self.fala.falar("Lendo os pedidos...", interromper=True)

        def trabalho():
            try:
                ok, dado = self.prov.pedidos_de_entrada(self.cid)
            except Exception:
                log.exception("pedidos de entrada")
                ok, dado = False, "Não consegui ler os pedidos."
            wx.CallAfter(self._chegaram, ok, dado)
        threading.Thread(target=trabalho, daemon=True,
                         name="pedidos-de-entrada").start()

    def _chegaram(self, ok, dado):
        self.ocupado = False
        if not self:
            return
        if not ok:
            self.pedidos = []
            self.marcas.desfazer(falar=False)
            self.lista.Set(["Nenhum pedido."])
            self.resumo.SetLabel(dado)
            self.fala.falar(dado, interromper=True)
            return
        self.pedidos = dado
        self.marcas.esquecer([m for m in self.marcas.marcados.values()
                              if m["id"] not in {p["id"] for p in dado}])
        self.lista.Set(self.marcas.rotulos(
            [ng.rotulo_do_pedido(p) for p in dado], dado)
            or ["Nenhum pedido."])
        texto = ng.resumo_dos_pedidos(len(dado))
        self.resumo.SetLabel(texto)
        self.fala.falar(texto, interromper=True)
        if dado:
            self.lista.SetSelection(0)
            self.lista.SetFocus()

    def _tecla(self, evt):
        if not self.marcas.tecla(evt):
            evt.Skip()

    def escolhidos(self):
        """Os marcados ou, sem marcas, o pedido em foco."""
        return self.marcas.escolhidos() if self.pedidos else []

    def responder(self, aprovar):
        if self.ocupado:
            return
        alvos = self.escolhidos()
        if not alvos:
            self.fala.falar("Escolha um pedido na lista.", interromper=True)
            return
        if not aprovar:
            r = dialogos.perguntar("confirmar_remover_pessoas", "Recusar %d pedido%s?" % (
                len(alvos), "" if len(alvos) == 1 else "s"),
                "Recusar pedidos",
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
            if r != wx.YES:
                return
        self.ocupado = True
        self.fala.falar("Enviando ao serviço...", interromper=True)

        def trabalho():
            try:
                ok, texto = self.prov.responder_pedidos(
                    self.cid, [p["id"] for p in alvos], aprovar)
            except Exception:
                log.exception("responder pedidos")
                ok, texto = False, "Não consegui responder aos pedidos."
            wx.CallAfter(self._respondido, ok, texto)
        threading.Thread(target=trabalho, daemon=True,
                         name="responder-pedidos").start()

    def _respondido(self, ok, texto):
        self.ocupado = False
        if not self:
            return
        self.fala.falar(texto, interromper=True)
        if not ok:
            wx.MessageBox(texto, "Pedidos de entrada",
                          wx.OK | wx.ICON_WARNING, self)
            return
        self.carregar()


class DialogoConvite(wx.Dialog):
    """Link de convite do grupo, com QR Code, copiar, salvar e trocar."""

    def __init__(self, pai, link, copiar, revogar, fala):
        """copiar(texto); revogar() -> (ok, novo link ou texto), chamado
        fora da thread da interface."""
        super().__init__(pai, title="Link de convite do grupo",
                         size=(560, 640),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.link, self._copiar, self._revogar, self.fala = (
            link, copiar, revogar, fala)
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(self, label="Link de convite"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.campo = wx.TextCtrl(self, value=link, style=wx.TE_READONLY,
                                 name="Link de convite")
        lay.Add(self.campo, 0, wx.EXPAND | wx.ALL, 10)
        self.qr = wx.StaticBitmap(self)
        self.qr.SetName("QR Code do convite")
        lay.Add(self.qr, 1, wx.ALIGN_CENTER | wx.ALL, 10)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        for rotulo, funcao in (
                ("&Copiar o link", self.copiar),
                ("&Salvar o QR Code...", self.salvar_qr),
                ("&Trocar por um link novo", self.trocar)):
            b = wx.Button(self, label=rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT | wx.BOTTOM, 6)
        linha.Add(wx.Button(self, wx.ID_CANCEL, "&Fechar"), 0)
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.CentreOnParent()
        self._mostrar_qr()

    def _mostrar_qr(self):
        try:
            from aurora_social.interface.dialogos import imagem_qr
            self.qr.SetBitmap(imagem_qr(self.link, 6))
        except Exception:
            log.exception("QR do convite")

    def copiar(self):
        self._copiar(self.link)

    def salvar_qr(self):
        from aurora_social.interface import salvar
        caminho = salvar.escolher(self, "Salvar o QR Code do convite",
                                  "convite-do-grupo.png",
                                  "Imagem PNG (*.png)|*.png")
        if not caminho:
            return
        try:
            with open(caminho, "wb") as f:
                f.write(ng.png_do_qr(self.link))
        except Exception:
            log.exception("salvar o QR do convite")
            self.fala.falar("Não consegui salvar o QR Code.",
                            interromper=True)
            return
        self.fala.falar("QR Code salvo.", interromper=True)

    def trocar(self):
        r = wx.MessageBox(
            "Trocar o link? O link atual deixa de valer, e quem o tem não "
            "consegue mais entrar por ele.", "Trocar o link de convite",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return
        self.fala.falar("Trocando o link...", interromper=True)

        def trabalho():
            try:
                ok, dado = self._revogar()
            except Exception:
                log.exception("revogar o link")
                ok, dado = False, "Não consegui trocar o link."
            wx.CallAfter(self._trocado, ok, dado)
        threading.Thread(target=trabalho, daemon=True,
                         name="revogar-link").start()

    def _trocado(self, ok, dado):
        if not self:
            return
        if not ok:
            self.fala.falar(dado, interromper=True)
            wx.MessageBox(dado, "Link de convite", wx.OK | wx.ICON_WARNING,
                          self)
            return
        self.link = dado
        self.campo.SetValue(dado)
        self._mostrar_qr()
        self._copiar(dado)
        self.fala.falar("Link trocado e copiado.", interromper=True)


def texto_do_aviso_de_pedidos(avisos, primeira):
    """O que a janela de aviso mostra. `avisos` = [(grupo, novos, total)].
    Pura, para poder ser testada."""
    total = sum((tot if primeira else n) for _g, n, tot in avisos)
    plural = "" if total == 1 else "s"
    if primeira:
        linhas = ["%d pedido%s de entrada esperando a sua aprovação." % (
            total, plural), ""]
    else:
        linhas = ["%d pedido%s novo%s de entrada nos seus grupos." % (
            total, plural, plural), ""]
    for grupo, n, tot in avisos:
        linhas.append("%s: %d" % (grupo, tot if primeira else n))
    linhas += ["", "Deseja ver os pedidos agora e aprovar ou recusar? Use "
               "Tab para chegar aos botões Sim e Não. Em Não, os pedidos "
               "continuam esperando em Detalhes do grupo, Pedidos de "
               "entrada."]
    return "\n".join(linhas)


class DialogoAvisoPedidos(wx.Dialog):
    """Aviso de pedidos de entrada, no molde da janela de versao nova: o texto,
    somente leitura e com o foco, e depois do texto o Tab para os botoes Sim e
    Nao (nenhum botao de aprovar ou recusar recebe o foco). `ver` fica True
    em Sim."""

    def __init__(self, pai, texto):
        super().__init__(pai, title="Pedidos de entrada esperando",
                         size=(560, 360),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.ver = False
        rotulo = "Pedidos de entrada esperando"
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(self, label=rotulo), 0, wx.ALL, 8)
        self.texto = wx.TextCtrl(self, value=texto, name=rotulo,
                                 style=wx.TE_MULTILINE | wx.TE_READONLY)
        lay.Add(self.texto, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        linha = wx.BoxSizer(wx.HORIZONTAL)
        self.sim = wx.Button(self, wx.ID_YES, "&Sim")
        self.nao = wx.Button(self, wx.ID_NO, "&Não")
        self.sim.Bind(wx.EVT_BUTTON, lambda e: self._fechar(True))
        self.nao.Bind(wx.EVT_BUTTON, lambda e: self._fechar(False))
        linha.Add(self.sim, 0, wx.RIGHT, 8)
        linha.Add(self.nao)
        lay.Add(linha, 0, wx.ALL | wx.ALIGN_RIGHT, 8)
        self.SetSizer(lay)
        self.SetEscapeId(wx.ID_NO)
        self.texto.SetInsertionPoint(0)
        self.texto.SetFocus()
        self.CentreOnParent()

    def _fechar(self, ver):
        self.ver = ver
        self.EndModal(wx.ID_OK)
