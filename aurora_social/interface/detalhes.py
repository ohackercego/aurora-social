# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela de detalhes da conversa: dados da pessoa, do grupo ou do canal, as
midias com filtro, os membros, os grupos em comum e as ferramentas de
administrador. `ControleDetalhes` junta a janela principal, os provedores e
o banco; as janelas daqui so desenham e chamam de volta."""
import filecmp
import logging
import os
import threading
import time
import traceback

import wx

from aurora_social.acessibilidade.fala import bipe
from aurora_social.interface import dialogos
from aurora_social.nucleo import detalhes as det
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import online as online_nucleo
from aurora_social.nucleo import pacotes_de_som
from aurora_social.nucleo import silenciados

log = logging.getLogger("aurora_social.detalhes")


# ------------------------------------------------------------ janelas
def _sem_atalho(rotulo):
    """O rotulo sem o & da tecla de acesso."""
    return (rotulo or "").replace("&", "")


class DialogoTexto(wx.Dialog):
    """Texto somente leitura (setas leem) e uma fila de botoes. Esc fecha."""

    def __init__(self, pai, titulo):
        super().__init__(pai, title=titulo, size=(620, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.lay = wx.BoxSizer(wx.VERTICAL)
        self.texto = wx.TextCtrl(
            self, style=wx.TE_MULTILINE | wx.TE_READONLY, name="Detalhes")
        self.lay.Add(self.texto, 1, wx.EXPAND | wx.ALL, 10)
        self.linha = wx.WrapSizer(wx.HORIZONTAL)
        self.lay.Add(self.linha, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(self.lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.botoes = []
        self.CentreOnParent()

    def definir(self, linhas, botoes):
        """linhas: [texto]; botoes: [(rotulo, funcao)] (o ultimo costuma ser
        Fechar, que e o proprio Esc)."""
        # os botoes sao refeitos: sem isto o foco (e o leitor de tela) cairia
        # no inicio da janela depois de qualquer botao. Guarda qual botao o
        # tinha (o rotulo e a posicao; o rotulo pode mudar, como em Trancar a
        # conversa / Destrancar a conversa) para devolver o foco a ele.
        foco = self.FindFocus()
        quem = None
        for i, b in enumerate(self.botoes):
            if b is foco:
                quem = (i, _sem_atalho(b.GetLabel()))
                break
        self.texto.SetValue("\n".join(linhas))
        self.texto.SetInsertionPoint(0)
        for b in self.botoes:
            b.Destroy()
        self.botoes = []
        self.linha.Clear()
        for rotulo, funcao in botoes:
            b = wx.Button(self, wx.ID_ANY, rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            self.linha.Add(b, 0, wx.RIGHT | wx.TOP, 6)
            self.botoes.append(b)
        fechar = wx.Button(self, wx.ID_CANCEL, "&Fechar")
        self.linha.Add(fechar, 0, wx.RIGHT | wx.TOP, 6)
        self.botoes.append(fechar)
        self.Layout()
        if quem is not None:
            self._devolver_o_foco(*quem)

    def _devolver_o_foco(self, indice, rotulo):
        """O foco volta ao botao de mesmo rotulo; se o rotulo mudou, ao que
        esta na mesma posicao (o Fechar, que e o ultimo, continua ultimo)."""
        iguais = [b for b in self.botoes
                  if _sem_atalho(b.GetLabel()) == rotulo]
        if iguais:
            alvo = iguais[0]
        elif indice >= len(self.botoes) - 1:
            alvo = self.botoes[-1]
        else:
            alvo = self.botoes[min(indice, len(self.botoes) - 1)]
        alvo.SetFocus()


def _chave_do_item(dado):
    """O que identifica um item da lista entre uma recarga e outra: o id da
    mensagem, o proprio texto/numero, ou (sem nada melhor) o objeto."""
    if isinstance(dado, (str, int)):
        return dado
    ident = getattr(dado, "id", None)
    return ident if ident is not None else id(dado)


DIAS_DA_MOVIMENTACAO = 60


class DialogoLista(wx.Dialog):
    """Lista com filtro opcional, menu de contexto por item e selecao
    multipla: Control Espaco liga o modo de selecao e marca o item; no modo,
    Espaco marca e desmarca; Control A marca todos (ou desmarca, se ja
    estao); Esc desfaz a selecao. Com itens marcados, o menu de contexto traz
    as acoes para todos eles (`ao_menu_varios`)."""

    def __init__(self, pai, titulo, rotulo_lista, filtros=(), ao_filtrar=None,
                 ao_menu=None, ao_menu_varios=None, falar=None,
                 chave=_chave_do_item, botoes=()):
        """filtros: [(chave, rotulo)]; ao_filtrar(chave) -> [(texto, dado)];
        ao_menu(dado) -> [(rotulo, funcao)] (o primeiro item roda no Enter);
        ao_menu_varios(dados) -> [(rotulo, funcao)] para os marcados;
        falar(texto): o que dizer ao marcar (sem ele, nada e dito).
        botoes: [(rotulo, funcao)] botoes extras, antes do Fechar."""
        super().__init__(pai, title=titulo, size=(640, 520),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.ao_filtrar, self.ao_menu = ao_filtrar, ao_menu
        self.ao_menu_varios = ao_menu_varios
        self.chave = chave
        self.falar = falar or (lambda texto: None)
        self.modo_selecao = False
        self.marcados = {}            # chave -> dado, na ordem marcada
        self.filtros = list(filtros)
        self.itens = []
        lay = wx.BoxSizer(wx.VERTICAL)
        self.escolha = None
        if self.filtros:
            lay.Add(wx.StaticText(self, label="Tipo de conteúdo"), 0,
                    wx.LEFT | wx.RIGHT | wx.TOP, 10)
            self.escolha = wx.Choice(self, choices=[r for _, r in filtros],
                                     name="Tipo de conteúdo")
            self.escolha.SetSelection(0)
            self.escolha.Bind(wx.EVT_CHOICE, lambda e: self.recarregar())
            lay.Add(self.escolha, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.StaticText(self, label=rotulo_lista), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.lista = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_HSCROLL,
                                name=rotulo_lista)
        lay.Add(self.lista, 1, wx.EXPAND | wx.ALL, 10)
        linha = wx.BoxSizer(wx.HORIZONTAL)
        self.botoes = []
        for rotulo, funcao in botoes:
            b = wx.Button(self, wx.ID_ANY, rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT, 8)
            self.botoes.append(b)
        fechar = wx.Button(self, wx.ID_CANCEL, "&Fechar")
        linha.Add(fechar, 0)
        lay.Add(linha, 0, wx.ALIGN_RIGHT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.lista.Bind(wx.EVT_CONTEXT_MENU, self._menu)
        self.lista.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._primeiro())
        self.Bind(wx.EVT_CHAR_HOOK, self._tecla)
        self.CentreOnParent()
        self.recarregar()

    def chave_do_filtro(self):
        if self.escolha is None:
            return None
        return self.filtros[max(self.escolha.GetSelection(), 0)][0]

    def _rotulo(self, texto, dado):
        marcado = self.chave(dado) in self.marcados
        return ("Marcado: " + texto) if marcado else texto

    def recarregar(self, manter=True):
        anterior = self.lista.GetSelection()
        self.itens = self.ao_filtrar(self.chave_do_filtro())
        self.lista.Set([self._rotulo(t, d) for t, d in self.itens]
                       or ["Nenhum item."])
        if self.itens:
            self.lista.SetSelection(min(max(anterior, 0) if manter else 0,
                                        len(self.itens) - 1))

    def _redesenhar_item(self, i):
        texto, dado = self.itens[i]
        self.lista.SetString(i, self._rotulo(texto, dado))

    def _dado(self):
        i = self.lista.GetSelection()
        return self.itens[i][1] if 0 <= i < len(self.itens) else None

    def dados_marcados(self):
        """Os marcados, na ordem da lista (os de outro filtro no fim)."""
        na_lista = [d for _, d in self.itens if self.chave(d) in self.marcados]
        vistos = {self.chave(d) for d in na_lista}
        return na_lista + [d for k, d in self.marcados.items()
                           if k not in vistos]

    @staticmethod
    def _contagem(n):
        return "nenhum marcado" if n == 0 else \
            "1 marcado" if n == 1 else "%d marcados" % n

    def alternar_marca(self):
        """Marca ou desmarca o item em foco (e liga o modo de selecao)."""
        i = self.lista.GetSelection()
        if not 0 <= i < len(self.itens):
            return
        dado = self.itens[i][1]
        self.modo_selecao = True
        marcado = self.chave(dado) not in self.marcados
        if marcado:
            self.marcados[self.chave(dado)] = dado
        else:
            self.marcados.pop(self.chave(dado), None)
        self._redesenhar_item(i)
        self.falar("%s, %s." % ("Marcado" if marcado else "Desmarcado",
                                self._contagem(len(self.marcados))))

    def marcar_todos(self):
        """Marca todos os itens da lista; com todos marcados, desmarca."""
        if not self.itens:
            return
        self.modo_selecao = True
        todos = {self.chave(d): d for _, d in self.itens}
        if set(todos) <= set(self.marcados):
            for k in todos:
                self.marcados.pop(k, None)
        else:
            self.marcados.update(todos)
        for i in range(len(self.itens)):
            self._redesenhar_item(i)
        self.falar(self._contagem(len(self.marcados)).capitalize() + ".")

    def esquecer(self, dados):
        """Tira das marcas o que saiu (foi apagado); sem marcas, sai do
        modo de selecao."""
        for d in dados:
            self.marcados.pop(self.chave(d), None)
        if not self.marcados:
            self.modo_selecao = False

    def sair_da_selecao(self):
        self.modo_selecao = False
        self.marcados = {}
        for i in range(len(self.itens)):
            self._redesenhar_item(i)
        self.falar("Seleção desfeita.")

    def copiar_marcados(self):
        """Copia o texto dos itens marcados, um por linha."""
        textos = {self.chave(d): t for t, d in self.itens}
        linhas = [textos.get(self.chave(d), str(d)) for d in self.dados_marcados()]
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject("\r\n".join(linhas)))
                wx.TheClipboard.Flush()    # continua ali depois de fechar o app
            finally:
                wx.TheClipboard.Close()
            self.falar("1 item copiado." if len(linhas) == 1 else
                       "%d itens copiados." % len(linhas))

    def _opcoes(self):
        if self.marcados:
            dados = self.dados_marcados()
            opcoes = list(self.ao_menu_varios(dados)) \
                if self.ao_menu_varios is not None else []
            opcoes.append(("Copiar os marcados", self.copiar_marcados))
            opcoes.append(("Desfazer a seleção", self.sair_da_selecao))
            return opcoes
        dado = self._dado()
        if dado is None or self.ao_menu is None:
            return []
        return self.ao_menu(dado)

    def _primeiro(self):
        dado = self._dado()
        if dado is None or self.ao_menu is None:
            return
        opcoes = self.ao_menu(dado)       # Enter: sempre o item em foco
        if opcoes:
            opcoes[0][1]()

    def _tecla(self, evt):
        k = evt.GetKeyCode()
        na_lista = self.FindFocus() is self.lista
        ctrl, outros = evt.ControlDown(), evt.AltDown() or evt.ShiftDown()
        if na_lista and k == wx.WXK_SPACE and not outros and \
                (ctrl or self.modo_selecao):
            self.alternar_marca()
            return
        if na_lista and k == ord("A") and ctrl and not outros:
            self.marcar_todos()
            return
        if k == wx.WXK_ESCAPE and not (ctrl or outros) and \
                self.modo_selecao:
            self.sair_da_selecao()
            return
        if k in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and na_lista:
            self._primeiro()
            return
        evt.Skip()

    def _menu(self, evt):
        pos = evt.GetPosition()
        if pos != wx.DefaultPosition:
            k = self.lista.HitTest(self.lista.ScreenToClient(pos))
            if k != wx.NOT_FOUND:
                self.lista.SetSelection(k)
        opcoes = self._opcoes()
        if not opcoes:
            return
        menu = wx.Menu()
        for rotulo, funcao in opcoes:
            it = menu.Append(wx.ID_ANY, rotulo)
            self.Bind(wx.EVT_MENU, lambda e, f=funcao: f(), it)
        if pos == wx.DefaultPosition:
            self.lista.PopupMenu(menu, wx.Point(20, 20))
        else:
            self.lista.PopupMenu(menu, self.lista.ScreenToClient(pos))
        menu.Destroy()


class DialogoAdministrar(wx.Dialog):
    """Ferramentas de administrador de um grupo."""

    def __init__(self, pai, ctl, dados):
        super().__init__(pai, title="Administrar grupo", size=(560, 560),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.ctl = ctl
        lay = wx.BoxSizer(wx.VERTICAL)

        def campo(rotulo, valor, multilinha=False):
            lay.Add(wx.StaticText(self, label=rotulo), 0,
                    wx.LEFT | wx.RIGHT | wx.TOP, 10)
            c = wx.TextCtrl(self, value=valor, name=rotulo,
                            style=wx.TE_MULTILINE if multilinha else 0,
                            size=(-1, 90 if multilinha else -1))
            lay.Add(c, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
            return c
        self.nome = campo("Nome do grupo", dados["nome"])
        b = wx.Button(self, label="Salvar o &nome")
        b.Bind(wx.EVT_BUTTON, lambda e: self._acao(
            "nome", self.nome.GetValue().strip()))
        lay.Add(b, 0, wx.ALL, 10)
        self.descricao = campo("Descrição do grupo", dados["descricao"], True)
        b = wx.Button(self, label="Salvar a &descrição")
        b.Bind(wx.EVT_BUTTON, lambda e: self._acao(
            "descricao", self.descricao.GetValue()))
        lay.Add(b, 0, wx.ALL, 10)
        self.anuncio = wx.CheckBox(
            self, label="Só administradores enviam &mensagens")
        self.anuncio.SetValue(bool(dados["anuncio"]))
        self.anuncio.Bind(wx.EVT_CHECKBOX, lambda e: self._acao(
            "anuncio", self.anuncio.GetValue()))
        lay.Add(self.anuncio, 0, wx.ALL, 10)
        self.trancado = wx.CheckBox(
            self, label="Só administradores &editam os dados do grupo")
        self.trancado.SetValue(bool(dados["trancado"]))
        self.trancado.Bind(wx.EVT_CHECKBOX, lambda e: self._acao(
            "trancado", self.trancado.GetValue()))
        lay.Add(self.trancado, 0, wx.LEFT | wx.RIGHT, 10)
        ajustes = dados.get("ajustes")
        self.aprovacao = self.historico = self.quem_adiciona = None
        if ajustes is not None:
            self.aprovacao = wx.CheckBox(
                self, label="Quem entra pelo convite precisa da "
                            "apro&vação de um administrador")
            self.aprovacao.SetValue(bool(ajustes.get("aprovacao")))
            self.aprovacao.Bind(wx.EVT_CHECKBOX, lambda e: self._acao(
                "aprovacao", self.aprovacao.GetValue()))
            lay.Add(self.aprovacao, 0, wx.ALL, 10)
            # o rotulo vem ANTES do campo (a ordem que o leitor de tela segue)
            self._historicos = []
            opcoes = []
            if not ajustes.get("historico"):
                opcoes.append("Não informado pelo WhatsApp")
                self._historicos.append("")
            opcoes += ["Todos os membros", "Só administradores"]
            self._historicos += ["todos", "admin"]
            lay.Add(wx.StaticText(
                self, label="Quem pode adi&cionar membros ao grupo"),
                0, wx.LEFT | wx.RIGHT, 10)
            self._adicionadores = []
            opcoes_add = []
            if not ajustes.get("adicionar"):
                opcoes_add.append("Não informado pelo WhatsApp")
                self._adicionadores.append("")
            opcoes_add += ["Todos os membros", "Só administradores"]
            self._adicionadores += ["todos", "admin"]
            self.quem_adiciona = wx.Choice(
                self, choices=opcoes_add, name="Quem adiciona membros")
            self.quem_adiciona.SetSelection(self._adicionadores.index(
                ajustes.get("adicionar") or ""))
            self.quem_adiciona.Bind(wx.EVT_CHOICE,
                                    self._adicionador_escolhido)
            lay.Add(self.quem_adiciona, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM,
                    10)
            lay.Add(wx.StaticText(
                self, label="Quem pode enviar o &histórico de mensagens a "
                            "quem entra no grupo"),
                0, wx.LEFT | wx.RIGHT, 10)
            self.historico = wx.Choice(self, choices=opcoes,
                                       name="Quem envia o histórico")
            self.historico.SetSelection(
                self._historicos.index(ajustes.get("historico") or ""))
            self.historico.Bind(wx.EVT_CHOICE, self._historico_escolhido)
            lay.Add(self.historico, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        botoes = [("&Adicionar participante...", self._adicionar),
                  ("Adicionar dos &contatos...",
                   lambda: ctl.adicionar_dos_contatos(self)),
                  ("&Link de convite e QR Code...",
                   lambda: ctl.convite(self))]
        if getattr(ctl.prov, "FOTO_DO_GRUPO", False):
            botoes.append(("Trocar a &foto do grupo...",
                           lambda: ctl.trocar_foto(self)))
        if getattr(ctl.prov, "PEDIDOS_DE_ENTRADA", False):
            botoes.append(("&Pedidos de entrada...",
                           lambda: ctl.pedidos(self)))
        botoes.append(("&Sair do grupo", self._sair))
        for rotulo, funcao in botoes:
            b = wx.Button(self, label=rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT | wx.TOP, 6)
        lay.Add(linha, 0, wx.ALL, 10)
        lay.Add(wx.StaticText(
            self, label="Para remover, promover ou rebaixar alguém, use o "
                        "menu de contexto da lista de membros."),
                0, wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.Button(self, wx.ID_CANCEL, "&Fechar"), 0,
                wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizer(lay)
        self.SetEscapeId(wx.ID_CANCEL)
        self.CentreOnParent()

    def _adicionador_escolhido(self, _e=None):
        valor = self._adicionadores[max(self.quem_adiciona.GetSelection(), 0)]
        if valor:                      # "Nao informado" nao muda nada
            self._acao("quem_adiciona", valor)

    def _historico_escolhido(self, _e=None):
        valor = self._historicos[max(self.historico.GetSelection(), 0)]
        if valor:                      # "Nao informado" nao muda nada
            self._acao("historico", valor)

    def _acao(self, acao, valor=None):
        if acao == "nome" and not valor:
            wx.MessageBox("O nome não pode ficar vazio.", "Administrar grupo",
                          wx.OK | wx.ICON_WARNING, self)
            return
        self.ctl.administrar(acao, valor, self)

    def _adicionar(self):
        if getattr(self.ctl.conv, "servico", "") == "telegram":
            pergunta = ("@usuário da pessoa, ou o telefone com país e DDD "
                        "(ela precisa ter conta no Telegram):")
        else:
            pergunta = ("Telefone da pessoa, com país e DDD, por exemplo "
                        "5521999998888 (ela precisa ter WhatsApp). Para "
                        "escolher entre os seus contatos, use o botão "
                        "\"Adicionar dos contatos\":")
        dlg = wx.TextEntryDialog(self, pergunta, "Adicionar participante")
        try:
            if dlg.ShowModal() == wx.ID_OK and dlg.GetValue().strip():
                self._acao("adicionar", dlg.GetValue().strip())
        finally:
            dlg.Destroy()

    def _sair(self):
        r = dialogos.perguntar("confirmar_grupos_e_canais", "Sair deste grupo?", "Sair do grupo",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r == wx.YES:
            self._acao("sair")


# ------------------------------------------------------------ controle
def _plural(n, um, varios):
    return "%d %s" % (n, um if n == 1 else varios)


def _onde_buscar_midias(conv):
    """O trecho do aviso que diz de onde vem o que falta."""
    if conv.servico == "whatsapp" and conv.tipo != "canal":
        return ("O Aurora Social busca nos servidores do WhatsApp e, o que não "
                "estiver mais lá, também no celular. Para isso, deixe o "
                "WhatsApp aberto e online no celular. Algumas podem não "
                "estar mais disponíveis em nenhum dos dois; no fim você "
                "saberá quantas foram.")
    return ("Algumas podem não estar mais disponíveis para download nos "
            "servidores %s; no fim você saberá quantas foram."
            % _servidor(conv))


def _servidor(conv):
    return "do Telegram" if conv.servico == "telegram" else "do WhatsApp"


def resumo_do_lote(lote, servidor="do WhatsApp"):
    """O que dizer no fim de baixar as midias que faltam."""
    partes = []
    if lote.baixadas:
        partes.append("Baixei %s." % _plural(
            lote.baixadas, "mídia", "mídias"))
    else:
        partes.append("Não baixei nenhuma mídia.")
    if lote.indisponiveis:
        um = lote.indisponiveis == 1
        partes.append("%s não %s mais %s para download nos servidores %s."
                      % (_plural(lote.indisponiveis, "mídia", "mídias"),
                         "está" if um else "estão",
                         "disponível" if um else "disponíveis", servidor))
    fora = getattr(lote, "fora_do_celular", 0)
    if fora:
        partes.append("%s não %s mais nem no servidor nem no celular." % (
            _plural(fora, "mídia", "mídias"),
            "está" if fora == 1 else "estão"))
    sem_resposta = getattr(lote, "sem_resposta", 0)
    if sem_resposta:
        partes.append("%s %s, porque o celular parou de responder. Elas podem "
                      "voltar: deixe o WhatsApp aberto no celular e use este "
                      "botão de novo." % (
                          _plural(sem_resposta, "mídia", "mídias"),
                          "ficou de fora" if sem_resposta == 1
                          else "ficaram de fora"))
    if lote.canceladas:
        partes.append("%s foi cancelada." % _plural(
            lote.canceladas, "mídia", "mídias")
            if lote.canceladas == 1 else "%s foram canceladas." % _plural(
                lote.canceladas, "mídia", "mídias"))
    return " ".join(partes)


def _quando(ts):
    return time.strftime("%d/%m/%Y", time.localtime(ts)) if ts else ""


class DialogoSomDaConversa(wx.Dialog):
    """Os sons proprios de uma conversa: valem na hora, sem passar pelas
    configuracoes. Primeiro se escolhe o evento (mensagem recebida, menção,
    reação...); a lista de sons traz o som desse evento em cada pacote, e a
    ultima lista traz todos os sons do pacote escolhido nela, para escolher
    qualquer um deles."""

    def __init__(self, pai, jan, conv):
        super().__init__(pai, title="Sons de %s" % conv.nome,
                         style=wx.DEFAULT_DIALOG_STYLE)
        self.jan, self.conv = jan, conv
        self.eventos = eventos_do_som_da_conversa(conv)
        lay = wx.BoxSizer(wx.VERTICAL)
        self.situacao = wx.StaticText(self, label="")
        lay.Add(self.situacao, 0, wx.ALL, 10)
        lay.Add(wx.StaticText(self, label="&Evento:"), 0, wx.LEFT, 10)
        self.cx_evento = wx.Choice(
            self, name="Evento",
            choices=[rotulo for _, rotulo, _, _ in self.eventos])
        self.cx_evento.SetSelection(0)
        self.cx_evento.Bind(wx.EVT_CHOICE, lambda e: self._mostrar())
        lay.Add(self.cx_evento, 0, wx.EXPAND | wx.ALL, 10)
        lay.Add(wx.StaticText(self, label="&Som deste evento em cada "
                                          "pacote:"), 0, wx.LEFT, 10)
        self.cx_escolha = wx.Choice(self, name="Som deste evento")
        # a reacao sai do manipulador do evento: acertar a selecao de
        # dentro dele (em _mostrar) travava a navegacao pelas setas
        self.cx_escolha.Bind(wx.EVT_CHOICE,
                             lambda e: wx.CallAfter(self._escolher))
        lay.Add(self.cx_escolha, 0, wx.EXPAND | wx.ALL, 10)
        lay.Add(wx.StaticText(self, label="&Todos os sons do pacote "
                                          "escolhido:"), 0, wx.LEFT, 10)
        self.cx_pacote = wx.Choice(self, name="Todos os sons do pacote")
        self.cx_pacote.Bind(wx.EVT_CHOICE,
                            lambda e: wx.CallAfter(self._escolher_pacote))
        lay.Add(self.cx_pacote, 0, wx.EXPAND | wx.ALL, 10)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        self.botoes = {}
        for chave, rotulo, funcao in (
                ("escolher", "Escolher um &arquivo de som...", self.escolher),
                ("ouvir", "&Ouvir", self.ouvir),
                ("remover", "&Voltar ao som padrão deste evento",
                 self.remover)):
            b = wx.Button(self, label=rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT | wx.TOP, 6)
            self.botoes[chave] = b
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.Button(self, wx.ID_CANCEL, "&Fechar"), 0,
                wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetEscapeId(wx.ID_CANCEL)
        self.SetSizerAndFit(lay)
        self.CentreOnParent()
        self._arquivos_escolha = []
        self._sons_do_pacote = []
        self._pacote_da_lista = None    # o pacote da terceira lista
        self._mostrar()
        self.cx_evento.SetFocus()

    def _atual(self):
        """(evento guardado, rotulo, evento do pacote, evento que segue)."""
        return self.eventos[max(0, self.cx_evento.GetSelection())]

    def _arquivo(self):
        return pacotes_de_som.arquivo_da_conversa(
            self.jan.cfg, self.conv.chave, self._atual()[0])

    def _mostrar(self):
        rotulo = self._atual()[1]
        if self._arquivo():
            self.situacao.SetLabel("%s: som próprio desta conversa." % rotulo)
        else:
            self.situacao.SetLabel("%s: o som padrão do pacote." % rotulo)
        self.botoes["remover"].Enable(bool(self._arquivo()))
        self._preencher_escolha()
        self._preencher_pacote()
        self.Layout()

    def ouvir(self):
        guardado, _, no_pacote, _ = self._atual()
        arquivo = self._arquivo()
        if arquivo:
            bipe(guardado, arquivo)
        else:
            bipe(no_pacote)

    def escolher(self):
        dlg = wx.FileDialog(
            self, "Escolha o som deste evento nesta conversa",
            wildcard="Sons|*.wav;*.ogg;*.opus;*.mp3;*.flac|"
                     "Todos os arquivos|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            origem = dlg.GetPath()
        finally:
            dlg.Destroy()
        self._escolher_pelo_caminho(origem, anunciar=True)

    def _preencher_escolha(self):
        """Preenche a lista com o som do evento em cada pacote (o ativo
        primeiro) e marca o que a conversa usa."""
        _, _, no_pacote, segue = self._atual()
        ativo = pacotes_de_som.EstadoDeSons(self.jan.cfg).ativo
        self._arquivos_escolha = pacotes_de_som.sons_do_evento(
            no_pacote, ativo, segue)
        nomes = [nome for _, nome, _ in self._arquivos_escolha]
        if nomes != [self.cx_escolha.GetString(i)
                     for i in range(self.cx_escolha.GetCount())]:
            self.cx_escolha.Set(nomes)       # so refaz se mudou (NVDA)
        alvo = self._arquivo()
        indice = -1
        if alvo:
            for i, (_, _, arquivo) in enumerate(self._arquivos_escolha):
                if _mesmo_arquivo(arquivo, alvo):
                    indice = i
                    break
        self.cx_escolha.SetSelection(indice)

    def _escolher(self):
        """Escolhe o som do evento pela lista."""
        i = self.cx_escolha.GetSelection()
        if not 0 <= i < len(self._arquivos_escolha):
            return
        self._escolher_pelo_caminho(
            self._arquivos_escolha[i][2], anunciar=False, focar=False)

    def _pacote_da_terceira(self):
        """O pacote cujos sons a terceira lista mostra: o marcado na
        segunda lista; sem marca, o pacote que ela ja mostrava (para a
        lista nao pular sozinha ao escolher um som) e, na primeira vez, o
        pacote ativo."""
        i = self.cx_escolha.GetSelection()
        if 0 <= i < len(self._arquivos_escolha):
            return self._arquivos_escolha[i][0]
        if self._pacote_da_lista:
            return self._pacote_da_lista
        return pacotes_de_som.EstadoDeSons(self.jan.cfg).ativo

    def _preencher_pacote(self):
        """Preenche a terceira lista com todos os sons do pacote marcado
        na segunda, em ordem. So refaz a lista quando o pacote muda: mexer
        nela durante o evento de escolha travava a navegacao pelas
        setas."""
        pacote_id = self._pacote_da_terceira()
        if pacote_id == self._pacote_da_lista:
            return
        self._pacote_da_lista = pacote_id
        self._sons_do_pacote = pacotes_de_som.arquivos_do_pacote(pacote_id)
        self.cx_pacote.Set([nome for nome, _ in self._sons_do_pacote])

    def _escolher_pacote(self):
        """Escolhe o som do evento pela lista de sons do pacote."""
        i = self.cx_pacote.GetSelection()
        if not 0 <= i < len(self._sons_do_pacote):
            return
        self._escolher_pelo_caminho(
            self._sons_do_pacote[i][1], anunciar=False, focar=False)

    def _escolher_pelo_caminho(self, origem, anunciar=True, focar=True):
        try:
            pacotes_de_som.definir_som_da_conversa(
                self.jan.cfg, self.conv.chave, origem, self._atual()[0])
        except OSError as e:
            log.warning("som da conversa não copiado: %r", e)
            self.jan.fala.falar("Não consegui copiar este arquivo de som.",
                                interromper=True)
            return
        self._mostrar()          # tambem marca o som escolhido na lista
        if anunciar:
            self.jan.fala.falar(
                "Som escolhido: %s." % os.path.basename(origem),
                interromper=True)
        self.ouvir()
        if focar:
            self.botoes["ouvir"].SetFocus()

    def remover(self):
        pacotes_de_som.remover_som_da_conversa(
            self.jan.cfg, self.conv.chave, self._atual()[0])
        self._mostrar()
        self.jan.fala.falar("Este evento voltou ao som padrão do pacote.",
                            interromper=True)
        self.cx_escolha.SetFocus()


def eventos_do_som_da_conversa(conv):
    """[(evento guardado, rotulo, evento no pacote, evento que ele segue)]
    dos eventos em que essa conversa pode ter um som proprio."""
    rotulos = dict(pacotes_de_som.eventos())

    def nome(evento):
        texto = rotulos[evento]
        return texto[:1].upper() + texto[1:]
    lista = [("nova", "Mensagem recebida (conversa fechada)",
              pacotes_de_som.evento_da_conversa(conv), "nova"),
             ("nova_aberta", nome("nova_aberta"), "nova_aberta", "nova")]
    if conv.tipo == "grupo":
        lista.append(("mencao_ou_resposta", nome("mencao_ou_resposta"),
                      "mencao_ou_resposta", None))
    lista.append(("reacao_recebida", nome("reacao_recebida"),
                  "reacao_recebida", None))
    lista.append(("voto_enquete", nome("voto_enquete"), "voto_enquete",
                  None))
    return lista


def _mesmo_arquivo(a, b):
    """Mesmo caminho ou mesmo conteudo: o som da conversa e uma copia, com
    outro nome, do arquivo escolhido no pacote."""
    try:
        if os.path.normcase(os.path.abspath(a)) == \
                os.path.normcase(os.path.abspath(b)):
            return True
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def texto_do_som_da_conversa(cfg, conv):
    """A linha dos detalhes sobre os sons proprios da conversa."""
    n = pacotes_de_som.quantos_sons_da_conversa(cfg, conv.chave)
    if not n:
        return "Sons: os de %s." % dict(pacotes_de_som.eventos())[
            pacotes_de_som.evento_da_conversa(conv)]
    return "Sons: próprios em %s desta conversa." % (
        "1 evento" if n == 1 else "%d eventos" % n)


class ControleDetalhes:
    """Os detalhes de uma conversa (pessoa, grupo ou canal)."""

    def __init__(self, jan, conv):
        self.jan, self.conv = jan, conv
        self.dados = None              # grupo, canal ou contato (do servico)
        self.mensagens = []
        self.est = None
        self.dlg = None
        self._lote = None              # download das midias que faltam
        self.ver = None                # mensagem a mostrar ao fechar
        self.abrir_conversa = None     # conversa a abrir ao fechar
        self.prov = jan.contas.provedor(conv.conta_id) if jan.contas \
            else None

    # --------------------------------------------------------- abertura
    def abrir(self):
        jan, conv = self.jan, self.conv
        tipo = {"privada": "Detalhes da conversa", "grupo":
                "Detalhes do grupo", "canal": "Detalhes do canal"}.get(
                    conv.tipo, "Detalhes da conversa")
        self.dlg = DialogoTexto(jan, "%s: %s" % (tipo, conv.nome))
        self.dlg.definir(self._linhas_locais() + ["", "Carregando..."],
                         self._botoes())
        threading.Thread(target=self._carregar, daemon=True,
                         name="detalhes").start()
        try:
            self.dlg.ShowModal()
        finally:
            self.dlg.Destroy()
            self.dlg = None
        if self.ver is not None:
            wx.CallAfter(jan._ver_na_conversa, self.ver)
        elif self.abrir_conversa is not None:
            wx.CallAfter(jan._abrir_conversa_de, self.abrir_conversa)

    def _carregar(self):
        jan, conv = self.jan, self.conv
        try:
            self.mensagens = jan.banco.mensagens(conv.conta_id, conv.id,
                                                 10 ** 9)
            self.est = det.estatisticas(
                self.mensagens, jan.banco.midias(conv.conta_id, conv.id))
        except Exception:
            log.error("detalhes (banco):\n%s", traceback.format_exc())
        dados, novo_nome = None, ""
        try:
            if self.prov is not None and conv.tipo == "privada":
                novo_nome = self.prov.completar_nome(conv.id)
        except Exception:
            log.error("detalhes (nome):\n%s", traceback.format_exc())
        try:
            if self.prov is not None and conv.tipo == "privada":
                dados = self.prov.dados_do_contato(conv.id)
            elif self.prov is not None and conv.tipo == "grupo":
                dados = self.prov.detalhes_do_grupo(conv.id)
            elif self.prov is not None and conv.tipo == "canal":
                dados = self.prov.detalhes_do_canal(conv.id)
        except Exception:
            log.error("detalhes (servico):\n%s", traceback.format_exc())
        wx.CallAfter(self._chegou, dados, novo_nome)

    def _chegou(self, dados, novo_nome=""):
        if self.dlg is None:
            return
        if novo_nome:
            self.conv.nome = novo_nome
            self.dlg.SetTitle("Detalhes da conversa: %s" % novo_nome)
        self.dados = dados
        self.dlg.definir(self._linhas(), self._botoes())
        self.jan.fala.falar(
            "Nome encontrado: %s. Detalhes carregados." % novo_nome
            if novo_nome else "Detalhes carregados.")

    # ---------------------------------------------------------- textos
    def _linhas_locais(self):
        conv, jan = self.conv, self.jan
        servico = m.SERVICOS.get(jan.contas.servico(conv.conta_id), "")
        conta = jan.contas.nome(conv.conta_id) if jan.contas else ""
        tipo = {"privada": "Conversa com uma pessoa", "grupo": "Grupo",
                "canal": "Canal"}.get(conv.tipo, "Conversa")
        linhas = ["Nome: %s" % conv.nome, "Tipo: %s" % tipo,
                  "Conta: %s, %s" % (conta, servico),
                  texto_do_som_da_conversa(jan.cfg, conv)]
        if self._pode_temporarias():
            linhas.append("Mensagens temporárias: %s" % m.texto_periodo(
                self._conv_atual().temporaria_s, conv.servico))
        if conv.somente_leitura:
            linhas.append("Você não pode escrever nesta conversa.")
        return linhas

    def _linhas(self):
        conv, d = self.conv, self.dados or {}
        linhas = self._linhas_locais()
        if conv.tipo == "privada":
            salvo = self.jan.banco.nome_de_contato(conv.conta_id, conv.id)
            linhas.append("Contato salvo no Aurora Social: %s" % (
                salvo if salvo else "não"))
            for chave, rotulo in (("telefone", "Telefone"),
                                  ("usuario", "Nome de usuário"),
                                  ("nome_no_perfil", "Nome no perfil"),
                                  ("recado", "Recado")):
                if d.get(chave):
                    linhas.append("%s: %s" % (rotulo, d[chave]))
            if d.get("recado_consultado") and not d.get("recado"):
                linhas.append("Recado: o WhatsApp não informou (a pessoa não "
                              "tem recado ou só o mostra a quem ela escolhe).")
            if not d:
                linhas.append("O serviço não informou mais dados desta "
                              "pessoa agora.")
        elif conv.tipo == "grupo":
            if d:
                gente = d.get("participantes", [])
                admins = sum(1 for p in gente if p["admin"])
                if d.get("nome") and d["nome"] != conv.nome:
                    linhas.append("Nome atual: %s" % d["nome"])
                if d.get("comunidade"):
                    linhas.append("Este grupo é uma comunidade.")
                elif d.get("da_comunidade"):
                    linhas.append("Este grupo faz parte de uma comunidade.")
                if d.get("descricao"):
                    linhas.append("Descrição: %s" % d["descricao"])
                if d.get("criado_em"):
                    linhas.append("Criado em: %s" % _quando(d["criado_em"]))
                if d.get("dono"):
                    linhas.append("Criador: %s" % d["dono"])
                linhas.append("Membros: %d (%d administrador%s)" % (
                    len(gente), admins, "" if admins == 1 else "es"))
                linhas.append("Quem envia mensagens: %s" % (
                    "só administradores" if d.get("anuncio") else "todos"))
                linhas.append("Quem edita os dados do grupo: %s" % (
                    "só administradores" if d.get("trancado") else "todos"))
                linhas.append("Você %s administrador." % (
                    "é" if d.get("sou_admin") else "não é"))
            else:
                linhas.append("O serviço não informou os dados do grupo "
                              "agora (conta desconectada?).")
        elif conv.tipo == "canal":
            if d:
                if d.get("descricao"):
                    linhas.append("Descrição: %s" % d["descricao"])
                linhas.append("Seguidores: %d" % d.get("seguidores", 0))
                linhas.append("Verificado: %s" % (
                    "sim" if d.get("verificado") else "não"))
                if d.get("papel"):
                    linhas.append("Seu papel: %s" % d["papel"])
                if d.get("criado_em"):
                    linhas.append("Criado em: %s" % _quando(d["criado_em"]))
                if d.get("link"):
                    linhas.append("Link: %s" % d["link"])
                linhas.append("Som do canal: %s" % (
                    "silenciado" if d.get("silenciado") else "ligado"))
            else:
                linhas.append("O serviço não informou os dados do canal "
                              "agora.")
        linhas.append("")
        if self.est is not None:
            linhas += det.linhas_de_uso(self.est)
        else:
            linhas.append("Calculando o uso de espaço...")
        return linhas

    # ---------------------------------------------------------- botoes
    def _conv_atual(self):
        """A conversa como esta agora na lista (o prazo das mensagens
        temporarias pode ter mudado)."""
        return self.jan.indice.get(self.conv.chave, self.conv)

    def _pode_temporarias(self):
        return bool(self.prov is not None and getattr(
            self.prov, "PODE_TEMPORARIAS", False) and
            self.conv.tipo in ("privada", "grupo"))

    def temporarias(self):
        """Escolhe o prazo das mensagens temporarias da conversa."""
        conv = self._conv_atual()
        periodos = m.periodos_temporarias(
            self.jan.contas.servico(conv.conta_id))
        dlg = wx.SingleChoiceDialog(
            self.dlg, "Por quanto tempo as mensagens desta conversa ficam "
            "antes de sumir? As que já existem não mudam.",
            "Mensagens temporárias de %s" % conv.nome,
            [r for _, r in periodos])
        atual = [s for s, _ in periodos].index(conv.temporaria_s) \
            if conv.temporaria_s in [s for s, _ in periodos] else 0
        dlg.SetSelection(atual)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            segundos = periodos[dlg.GetSelection()][0]
        finally:
            dlg.Destroy()
        if segundos == conv.temporaria_s:
            return
        self.prov.definir_temporaria(conv.id, segundos)
        self.jan.fala.falar("Mudando as mensagens temporárias.",
                            interromper=True)
        wx.CallLater(2500, self._depois_de_temporarias)

    def _depois_de_temporarias(self):
        if self.dlg is not None:
            self._atualizar()

    def _botoes(self):
        conv, d = self.conv, self.dados or {}
        botoes = []
        if self._pode_temporarias():
            botoes.append(("Mensagens &temporárias...", self.temporarias))
        if conv.tipo == "privada":
            botoes.append(("&Editar contato", self.editar_contato))
            botoes.append(("&Mídias", self.midias))
            botoes.append(("&Baixar as mídias que faltam...",
                           self.baixar_faltantes))
            if getattr(self.prov, "FOTO_DO_CONTATO", False):
                botoes.append(("Ver a &foto do contato", self.ver_foto))
                botoes.append(("&Descrever a foto do contato",
                               self.descrever_foto))
            botoes.append(("&Grupos em comum", self.em_comum))
            if getattr(self.prov, "PRESENCA_DE_CONTATOS", False):
                fora = online_nucleo.ignorada(
                    self.jan.cfg.get("online_ignorados"), conv.chave)
                botoes.append(("Voltar a &rastrear em Contatos online"
                               if fora else
                               "Não &rastrear em Contatos online",
                               self.alternar_online))
            if getattr(self.prov, "LISTA_GRUPOS_ADMIN", False):
                botoes.append(("&Adicionar a um grupo...",
                               self.adicionar_a_grupo))
        elif conv.tipo == "grupo":
            n = len(d.get("participantes", [])) if d else 0
            botoes.append(("Ver &membros%s" % (" (%d)" % n if n else ""),
                           self.membros))
            botoes.append(("&Mídias", self.midias))
            botoes.append(("&Baixar as mídias que faltam...",
                           self.baixar_faltantes))
            if getattr(self.prov, "FOTO_DO_GRUPO", False):
                botoes.append(("Ver a &foto do grupo", self.ver_foto))
                botoes.append(("&Descrever a foto do grupo",
                               self.descrever_foto))
            if d.get("comunidade") or (d.get("da_comunidade") and
                                       d.get("subgrupos")):
                botoes.append(("&Grupos da comunidade", self.subgrupos))
            if d.get("sou_admin"):
                botoes.append(("&Administrar grupo", self.administrar_grupo))
                if getattr(self.prov, "PEDIDOS_DE_ENTRADA", False):
                    botoes.append(("&Pedidos de entrada...", self.pedidos))
        else:
            botoes.append(("&Mídias", self.midias))
            botoes.append(("&Baixar as mídias que faltam...",
                           self.baixar_faltantes))
            if d.get("link"):
                botoes.append(("Copiar o &link", lambda: self.jan._copiar_texto(
                    d["link"])))
            if d and not d.get("participa", True):
                botoes.append(("&Seguir o canal", self.seguir_canal))
            elif d:
                botoes.append(("Re&ativar o som do canal"
                               if d.get("silenciado") else "&Silenciar o canal",
                               self.silenciar_canal))
                botoes.append(("&Deixar de seguir", self.deixar_de_seguir))
        if self._pastas_da_conversa() is not None:
            botoes.append(("Li&stas..." if self.conv.servico == "whatsapp"
                           else "Pa&stas...", self.pastas_da_conversa))
        botoes.append(("S&om desta conversa...", self.som_da_conversa))
        botoes.append(("Mensagens fa&voritas", self.favoritas))
        botoes.append(("Mensagens fi&xadas", self.fixadas))
        if self.conv.tipo == "grupo":
            botoes.append(("Participantes si&lenciados", self.silenciados))
        if self.conv.servico == "whatsapp" and                 self.conv.tipo in ("privada", "grupo"):
            botoes.append(("Des&trancar a conversa"
                           if self._conv_atual().trancada
                           else "Tra&ncar a conversa", self.trancar))
        botoes.append(("&Limpar a conversa...", self.limpar))
        return botoes

    # ------------------------------------------------------------ acoes
    def _atualizar(self):
        """Refaz o texto depois de uma mudanca."""
        self.dados = None
        self.dlg.definir(self._linhas_locais() + ["", "Carregando..."],
                         self._botoes())
        threading.Thread(target=self._carregar, daemon=True,
                         name="detalhes").start()

    def _pastas_da_conversa(self):
        """[(id, nome, tem)] das pastas ou listas em que a conversa pode
        entrar, ou None se a conta nao deixa mudar (ou nao tem pastas)."""
        prov = self.prov
        if prov is None or not getattr(
                prov, "pode_editar_pastas", lambda: False)() or \
                self.conv.tipo == "status":
            return None
        pastas = prov.pastas()
        if not pastas:
            return None
        return [(i, n, self.conv.id in c) for i, n, c in pastas]

    def pastas_da_conversa(self):
        from aurora_social.interface.pastas import DialogoPastas
        itens = self._pastas_da_conversa()
        if not itens:
            return
        lista = self.conv.servico == "whatsapp"
        dlg = DialogoPastas(self.dlg, self.conv.nome, itens, lista)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            mudancas = dlg.mudancas()
        finally:
            dlg.Destroy()
        if not mudancas:
            return
        jan, conv, prov = self.jan, self.conv, self.prov
        jan.fala.falar("Atualizando.", interromper=True)

        def trabalho():
            falhas, feitas = [], 0
            for pid, nome, incluir in mudancas:
                try:
                    ok, texto = prov.definir_pasta(conv.id, pid, incluir)
                except Exception:
                    ok, texto = False, "Não consegui."
                if ok:
                    feitas += 1
                else:
                    falhas.append("%s: %s" % (nome, texto))
            resumo = ("%d mudança%s feita%s." % (
                feitas, "" if feitas == 1 else "s",
                "" if feitas == 1 else "s")) if feitas else ""
            if falhas:
                resumo = (resumo + " " if resumo else "") + " ".join(falhas)
            wx.CallAfter(depois, resumo)

        def depois(resumo):
            jan.fala.falar(resumo, interromper=True)
            jan._aplicar_filtros(falar=False)
        threading.Thread(target=trabalho, daemon=True,
                         name="mudar-pastas").start()

    def som_da_conversa(self):
        dlg = DialogoSomDaConversa(self.dlg, self.jan, self.conv)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        self.dlg.definir(self._linhas() if self.dados is not None
                         else self._linhas_locais(), self._botoes())

    def alternar_online(self):
        """Liga ou desliga o rastreamento desta pessoa na funcao Contatos
        online. Nao mexe no status de presenca do titulo da janela."""
        jan, chave = self.jan, self.conv.chave
        nova = online_nucleo.alternar_ignorada(
            jan.cfg.get("online_ignorados"), chave)
        jan.cfg.set("online_ignorados", nova)
        fora = online_nucleo.ignorada(nova, chave)
        if fora and jan.online.estado(chave) is not None:
            jan.online.mudar(chave, "offline", 0.0)
            jan._online_set = frozenset(jan.online.online())
            if jan._online_atual():
                jan._refazer_lista_online()
        jan.fala.falar("%s não será mais rastreado em Contatos online." %
                       self.conv.nome if fora else
                       "%s voltou a ser rastreado em Contatos online. Vale "
                       "na próxima verificação." % self.conv.nome,
                       interromper=True)
        self.dlg.definir(self._linhas() if self.dados is not None
                         else self._linhas_locais(), self._botoes())

    def trancar(self):
        """Tranca ou destranca a conversa no celular e refaz os botoes (o
        rotulo troca)."""
        self.jan._trancar_conversa(self._conv_atual())
        self.dlg.definir(self._linhas() if self.dados is not None
                         else self._linhas_locais(), self._botoes())

    def limpar(self):
        """Abre a limpeza de mídias e mensagens so desta conversa; se algo
        saiu, os detalhes (contagens e mídias) são refeitos."""
        if self.jan._limpar_conversa_com_opcoes(self.conv, self.dlg):
            self._atualizar()

    def editar_contato(self):
        self.jan._salvar_pessoa(self.conv)
        self.jan._renomear_pelos_contatos()
        self.dlg.SetTitle("Detalhes da conversa: %s" % self.conv.nome)
        self._atualizar()

    def _sub(self, dlg):
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        if self.ver is not None or self.abrir_conversa is not None:
            self.dlg.EndModal(wx.ID_OK)       # fecha tambem os detalhes

    # ---- midias
    def midias(self):
        filtros = [(det.TODAS, "Todas")] + list(det.TIPOS_DE_MIDIA)

        def filtrar(chave):
            itens = det.midias(self.mensagens, chave or det.TODAS)
            return [(det.rotulo_do_item(x), x) for x in itens]
        dlg = DialogoLista(
            self.dlg, "Mídias de %s" % self.conv.nome,
            "Mídias (Menu abre as ações; Control Espaço marca)", filtros,
            filtrar, self._menu_midia, self._menu_midias_marcadas,
            self._falar)
        self._lista_midias = dlg
        self._sub(dlg)

    def _falar(self, texto):
        self.jan.fala.falar(texto, interromper=True)

    def _menu_midias_marcadas(self, dados):
        n = len(dados)
        quantas = "1 mídia" if n == 1 else "%d mídias" % n
        opcoes = []
        if any(x.tipo in det.BAIXAVEIS_TIPOS for x in dados):
            opcoes.append(("Salvar as marcadas numa pasta (%s)..." % quantas,
                           lambda: self.salvar_varias(dados)))
        opcoes.append(("Apagar as marcadas (%s)..." % quantas,
                       lambda: self._apagar_varias(dados)))
        return opcoes

    def salvar_varias(self, dados):
        """Salva as midias marcadas numa pasta; as que ainda nao estao neste
        computador sao baixadas antes (com a barra de progresso)."""
        jan = self.jan
        arquivos = [x for x in dados if x.tipo in det.BAIXAVEIS_TIPOS]
        if not arquivos or jan.midias is None:
            self._falar("Nenhuma das marcadas tem arquivo para salvar.")
            return
        from aurora_social.interface import salvar as ui_salvar
        pasta = ui_salvar.escolher_pasta(
            self._pai_atual(), "Pasta onde salvar as %d mídias" %
            len(arquivos))
        if not pasta:
            return
        faltam = [x for x in arquivos if not jan.midias.caminho(x)]
        if not faltam:
            self._copiar_para(pasta, arquivos)
            return
        if wx.MessageBox(
                "%d das marcadas ainda não estão neste computador. Baixar "
                "antes de salvar? (Sem baixar, só as outras %d são salvas.)"
                % (len(faltam), len(arquivos) - len(faltam)),
                "Salvar as mídias", wx.YES_NO | wx.ICON_QUESTION,
                self._pai_atual()) != wx.YES:
            self._copiar_para(pasta, arquivos)
            return
        from aurora_social.interface.progresso import JanelaDeProgresso
        lote = []
        barra = JanelaDeProgresso(
            self._pai_atual(), "Baixando as mídias marcadas",
            "Baixando para salvar",
            ao_cancelar=lambda: lote and lote[0].cancelar(),
            falar=jan.fala.falar)
        barra.mostrar()

        def andou(feitas, total):
            barra.atualizar(100 * feitas / total if total else 100)

        def acabou(resultado):
            barra.fechar()
            self._copiar_para(pasta, arquivos)
        lote.append(jan.midias.baixar_lote(faltam, andou, acabou))

    def _pai_atual(self):
        lista = getattr(self, "_lista_midias", None)
        try:
            if lista is not None and lista.IsShown():
                return lista
        except RuntimeError:
            pass
        return self.dlg

    def _copiar_para(self, pasta, arquivos):
        """Copia os arquivos que estao neste computador para a pasta, sem
        sobrescrever nada, e diz quantos foram."""
        import shutil
        from aurora_social.interface.visualizadores import nome_para_salvar
        from aurora_social.nucleo import pasta_salvar
        salvos = faltaram = 0
        for x in arquivos:
            origem = self.jan.midias.caminho(x)
            if not origem:
                faltaram += 1
                continue
            try:
                shutil.copy2(origem, pasta_salvar.caminho_livre(
                    pasta, nome_para_salvar(x, origem)))
                salvos += 1
            except OSError:
                log.exception("salvar uma das mídias marcadas")
                faltaram += 1
        texto = ("Nenhuma mídia salva." if not salvos else
                 "1 mídia salva em %s." % pasta if salvos == 1 else
                 "%d mídias salvas em %s." % (salvos, pasta))
        if faltaram:
            texto += " %d não foram salvas (não estão neste computador ou " \
                     "deram erro)." % faltaram
        self._falar(texto)

    def _apagar_varias(self, dados):
        """Apaga as marcadas com uma pergunta so (como na conversa)."""
        n = len(dados)
        quantas = "1 mensagem" if n == 1 else "%d mensagens" % n
        if not self.jan._apagar_varias_mensagens(list(dados), quantas):
            return
        ids = {x.id for x in dados}
        self.mensagens = [y for y in self.mensagens if y.id not in ids]
        self.est = det.estatisticas(
            self.mensagens, self.jan.banco.midias(self.conv.conta_id,
                                                  self.conv.id))
        lista = getattr(self, "_lista_midias", None)
        if lista is not None:
            try:
                lista.esquecer(dados)
                lista.recarregar()
            except RuntimeError:
                pass

    def _menu_midia(self, x):
        jan = self.jan
        opcoes = []
        classes = det.classes(x)
        if x.tipo in det.BAIXAVEIS_TIPOS:
            opcoes.append(("Abrir", lambda: jan._abrir_midia(True, x)))
        elif "link" in classes:
            url = (m.itens_de_link(x) or [("", "")])[0][1]
            if url:
                opcoes.append(("Abrir o link", lambda: jan._abrir_endereco(
                    url)))
        elif "contato" in classes:
            opcoes.append(("Ver o contato", lambda: jan._mostrar_texto(x)))
        if x.tipo in det.BAIXAVEIS_TIPOS:
            opcoes.append(("Salvar em um arquivo...", lambda: jan._salvar_copia_de(x)))
        for tipo, rotulo, valor in m.conteudos_copiaveis(x):
            opcoes.append((rotulo, lambda t=tipo, v=valor:
                           jan._copiar_conteudo(x, t, v)))
        opcoes.append(("Apagar...", lambda: self._apagar(x)))
        opcoes.append(("Ver na conversa", lambda: self._ver(x)))
        return opcoes

    # ---- baixar as midias que faltam
    def baixar_faltantes(self):
        """Avisa o que vai acontecer, procura as midias desta conversa que nao
        estao neste computador e baixa uma a uma, com barra e resumo."""
        jan, conv = self.jan, self.conv
        if jan.midias is None:
            return
        if self._lote is not None:
            jan.fala.falar("Já estou baixando as mídias desta conversa.",
                           interromper=True)
            return
        faltam = jan.midias.faltantes(self.mensagens)
        if not faltam:
            texto = ("Todas as mídias desta conversa já estão neste "
                     "computador.")
            jan.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, "Baixar as mídias", wx.OK |
                          wx.ICON_INFORMATION, self.dlg)
            return
        aviso = "\n\n".join((
            "O Aurora Social vai procurar as %d mídias desta conversa que ainda "
            "não estão neste computador e baixá-las, da mais nova para a "
            "mais antiga." % len(faltam),
            _onde_buscar_midias(conv),
            "Os arquivos ocupam espaço no disco e você pode cancelar a "
            "qualquer momento. Continuar?"))
        if wx.MessageBox(aviso, "Baixar as mídias", wx.YES_NO |
                         wx.ICON_QUESTION, self.dlg) != wx.YES:
            return
        from aurora_social.interface.progresso import JanelaDeProgresso
        lote = []

        def cancelar():
            if lote:
                lote[0].cancelar()
        barra = JanelaDeProgresso(
            self.dlg, "Baixando as mídias", "Baixando as mídias da conversa",
            ao_cancelar=cancelar, falar=jan.fala.falar)
        barra.mostrar()

        def andou(feitas, total):
            barra.atualizar(100 * feitas / total if total else 100)

        def acabou(resultado):
            barra.fechar()
            self._lote = None
            texto = resumo_do_lote(resultado, _servidor(conv))
            jan.fala.falar(texto, interromper=True)
            if self.dlg is not None:
                wx.MessageBox(texto, "Baixar as mídias", wx.OK |
                              wx.ICON_INFORMATION, self.dlg)
                self._atualizar()
        self._lote = True            # ja comecou, mesmo que acabe de imediato
        iniciado = jan.midias.baixar_lote(faltam, andou, acabou)
        lote.append(iniciado)
        if self._lote is True:
            self._lote = iniciado

    # ---- favoritas
    def favoritas(self):
        """Lista as mensagens favoritas da conversa, da mais nova para a
        mais antiga."""
        if not det.favoritas(self.mensagens):
            self.jan.fala.falar("Nenhuma mensagem favorita nesta conversa.",
                                interromper=True)
            wx.MessageBox("Nenhuma mensagem favorita nesta conversa.",
                          "Mensagens favoritas",
                          wx.OK | wx.ICON_INFORMATION, self.dlg)
            return

        def filtrar(_):
            return [(det.rotulo_do_item(x), x)
                    for x in det.favoritas(self.mensagens)]
        dlg = DialogoLista(
            self.dlg, "Mensagens favoritas de %s" % self.conv.nome,
            "Mensagens favoritas (Menu abre as ações; Control Espaço marca)",
            (), filtrar, self._menu_favorita, self._menu_favoritas_marcadas,
            self._falar)
        self._lista_favoritas = dlg
        self._sub(dlg)

    def _menu_favorita(self, x):
        opcoes = [("Ver na conversa", lambda: self._ver(x)),
                  ("Desfavoritar", lambda: self._desfavoritar(x))]
        for tipo, rotulo, valor in m.conteudos_copiaveis(x):
            opcoes.append((rotulo, lambda t=tipo, v=valor:
                           self.jan._copiar_conteudo(x, t, v)))
        return opcoes

    def _menu_favoritas_marcadas(self, dados):
        n = len(dados)
        return [("Desfavoritar as marcadas (%d)" % n,
                 lambda: self._em_lote(dados, self._desfavoritar,
                                       "_lista_favoritas",
                                       "desfavoritadas"))]

    def _em_lote(self, dados, acao, lista, verbo):
        """Faz `acao` em cada item marcado, esquece as marcas e diz quantos
        foram."""
        for x in list(dados):
            acao(x)
        alvo = getattr(self, lista, None)
        try:
            if alvo is not None:
                alvo.esquecer(dados)
                alvo.recarregar()
        except RuntimeError:
            pass
        n = len(dados)
        self._falar("%s %s." % ("1 mensagem" if n == 1
                                else "%d mensagens" % n, verbo
                                if n > 1 else verbo[:-1]))

    def _desfavoritar(self, x):
        """Tira a marca (no Aurora Social e, no WhatsApp, na conta) e a mensagem
        sai da lista. Vale a copia que a janela principal ja tem aberta."""
        aberta = next((y for y in self.jan.cache.get(self.conv.chave, [])
                       if y.id == x.id), None)
        if aberta is not None:
            x = aberta
        self.jan._favoritar_mensagem(x)
        self.mensagens = [y if y.id != x.id else x for y in self.mensagens]
        lista = getattr(self, "_lista_favoritas", None)
        if lista is not None:
            try:
                lista.recarregar()
            except RuntimeError:
                pass

    # ---- participantes silenciados
    def _pessoas_silenciadas(self):
        return silenciados.do_grupo(
            self.jan.cfg.get("participantes_silenciados"),
            self.conv.conta_id, self.conv.id)

    def silenciados(self):
        if not self._pessoas_silenciadas():
            texto = "Nenhum participante silenciado neste grupo."
            self.jan.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, "Participantes silenciados",
                          wx.OK | wx.ICON_INFORMATION, self.dlg)
            return

        def itens(_):
            return sorted(((p.get("nome") or id_, id_) for id_, p in
                           self._pessoas_silenciadas().items()),
                          key=lambda c: c[0].casefold())
        dlg = DialogoLista(
            self.dlg, "Participantes silenciados de %s" % self.conv.nome,
            "Participantes silenciados (Enter volta a mostrar as mensagens; "
            "Control Espaço marca)",
            (), itens, lambda id_: [
                ("Voltar a ver as mensagens",
                 lambda: self._tirar_silencio(id_))],
            lambda ids: [("Voltar a ver as mensagens das marcadas (%d)" %
                          len(ids), lambda: self._tirar_silencio_de(ids))],
            self._falar)
        self._lista_silenciados = dlg
        self._sub(dlg)

    def _tirar_silencio_de(self, ids):
        for id_ in list(ids):
            self._tirar_silencio(id_)
        lista = getattr(self, "_lista_silenciados", None)
        try:
            if lista is not None:
                lista.esquecer(ids)
                lista.recarregar()
        except RuntimeError:
            pass

    def _tirar_silencio(self, id_):
        nome = self._pessoas_silenciadas().get(id_, {}).get("nome") or id_
        self.jan.cfg.set("participantes_silenciados",
                         silenciados.sem_participante(
                             self.jan.cfg.get("participantes_silenciados"),
                             self.conv.conta_id, self.conv.id, id_))
        self.jan._silenciados_mudaram(self.conv.chave)
        self.jan.fala.falar("As mensagens de %s voltam a aparecer." % nome,
                            interromper=True)
        try:
            self._lista_silenciados.recarregar()
        except RuntimeError:
            pass

    # ---- fixadas
    def fixadas(self):
        """Lista as fixadas. O servico que sabe dizer e consultado antes: no
        Telegram, a fixada pode ser antiga e nem estar guardada."""
        ler = getattr(self.prov, "fixadas_no_servico", None)
        if ler is None:
            self._mostrar_fixadas(None)
            return
        self.jan.fala.falar("Buscando as mensagens fixadas.", interromper=True)

        def trabalhar():
            try:
                fora = ler(self.conv.id)
            except Exception:
                log.error("fixadas:\n%s", traceback.format_exc())
                fora = None
            wx.CallAfter(self._mostrar_fixadas, fora)
        threading.Thread(target=trabalhar, daemon=True,
                         name="ler-fixadas").start()

    def _mostrar_fixadas(self, fora):
        if not self.dlg:
            return
        # o servico pode ter mudado as marcas das guardadas
        self.mensagens = self.jan.banco.mensagens(self.conv.conta_id,
                                                  self.conv.id, 10 ** 9)
        self._fixadas_fora = {x.id: x for x in fora or ()}
        if not self._lista_de_fixadas():
            texto = "Nenhuma mensagem fixada nesta conversa."
            self.jan.fala.falar(texto, interromper=True)
            wx.MessageBox(texto, "Mensagens fixadas",
                          wx.OK | wx.ICON_INFORMATION, self.dlg)
            return

        def filtrar(_):
            return [(det.rotulo_do_item(x), x)
                    for x in self._lista_de_fixadas()]
        dlg = DialogoLista(
            self.dlg, "Mensagens fixadas de %s" % self.conv.nome,
            "Mensagens fixadas (Menu abre as ações; Control Espaço marca)",
            (), filtrar, self._menu_fixada, self._menu_fixadas_marcadas,
            self._falar)
        self._lista_fixadas = dlg
        self._sub(dlg)

    def _lista_de_fixadas(self):
        return det.fixadas(list(self.mensagens) +
                           list(self._fixadas_fora.values()))

    def _menu_fixada(self, x):
        opcoes = [("Desafixar", lambda: self._desafixar(x))]
        if x.id not in self._fixadas_fora:   # antiga demais: nao esta na lista
            opcoes.insert(0, ("Ver na conversa", lambda: self._ver(x)))
        for tipo, rotulo, valor in m.conteudos_copiaveis(x):
            opcoes.append((rotulo, lambda t=tipo, v=valor:
                           self.jan._copiar_conteudo(x, t, v)))
        return opcoes

    def _menu_fixadas_marcadas(self, dados):
        return [("Desafixar as marcadas (%d)" % len(dados),
                 lambda: self._em_lote(dados, self._desafixar,
                                       "_lista_fixadas", "desafixadas"))]

    def _desafixar(self, x):
        """Pede ao servico e tira da lista; se ele recusar, o aviso e falado
        e a mensagem volta na proxima vez que a lista abrir."""
        self.jan._fixar_mensagem(x)
        self._fixadas_fora.pop(x.id, None)
        m.atualizar_extras(x, fixada=False)
        try:
            self._lista_fixadas.recarregar()
        except RuntimeError:
            pass

    def _apagar(self, x):
        self.jan._apagar_mensagem(x)
        self.mensagens = [y for y in self.mensagens if y.id != x.id]
        self.est = det.estatisticas(
            self.mensagens, self.jan.banco.midias(self.conv.conta_id,
                                                  self.conv.id))
        if getattr(self, "_lista_midias", None):
            try:
                self._lista_midias.recarregar()
            except RuntimeError:
                pass

    def _ver(self, x):
        self.ver = x
        wx.CallAfter(self._fechar_tudo)

    def _fechar_tudo(self):
        for w in wx.GetTopLevelWindows():
            if isinstance(w, (DialogoLista, DialogoAdministrar)) and \
                    w.IsModal():
                w.EndModal(wx.ID_OK)

    # ---- membros e grupos
    def membros(self):
        gente = (self.dados or {}).get("participantes", [])
        if not gente:
            self.jan.fala.falar("Não há lista de membros agora.")
            return

        def itens(_):
            def rotulo(p):
                partes = [p["nome"]]
                if p.get("usuario"):
                    partes.append(p["usuario"])
                if p.get("telefone") and p["telefone"] != p["nome"]:
                    partes.append(p["telefone"])
                if p.get("dono"):
                    partes.append("criador")
                elif p.get("admin"):
                    partes.append("administrador")
                if p.get("eu"):
                    partes.append("você")
                return ", ".join(partes)
            return [(rotulo(p), p) for p in gente]
        dlg = DialogoLista(
            self.dlg, "Membros de %s" % self.conv.nome,
            "Membros (Menu abre as ações; Control Espaço marca para copiar)",
            (), itens, self._menu_membro, None, self._falar,
            botoes=[("&Movimentação dos últimos %d dias" % DIAS_DA_MOVIMENTACAO,
                     lambda: self.movimentacao(dlg))])
        self._sub(dlg)

    def _avisos_da_movimentacao(self):
        """Os avisos guardados, do mais novo ao mais antigo, como itens da
        lista."""
        desde = time.time() - DIAS_DA_MOVIMENTACAO * 86400
        avisos = self.jan.banco.avisos_de_membros(
            self.conv.conta_id, self.conv.id, desde)
        return [("%s: %s" % (time.strftime(
            "%d/%m/%Y %H:%M", time.localtime(x.data)), x.texto), x)
            for x in avisos]

    def movimentacao(self, pai=None):
        """Quem entrou, saiu, foi adicionado ou removido nos ultimos 60 dias,
        do mais novo para o mais antigo. Sao os avisos que o programa guarda
        na conversa do grupo: os que chegaram com ele aberto e os que o
        celular informa no historico. O botao Buscar no celular pede ao
        celular esse historico (os avisos mais antigos so existem la)."""
        pai = pai or self.dlg
        lista = {}
        busca = getattr(self.prov, "buscar_movimentacao", None)
        botoes = []
        if busca is not None:
            botoes.append(("&Buscar no celular",
                           lambda: self._buscar_movimentacao(busca)))
            botoes.append(("&Atualizar a lista",
                           lambda: lista["dlg"].recarregar()))
        itens = self._avisos_da_movimentacao()
        rotulo = ("Movimentação dos últimos %d dias (do mais novo para o "
                  "mais antigo; Control Espaço marca para copiar)" %
                  DIAS_DA_MOVIMENTACAO)
        if not itens:
            self.jan.fala.falar(
                "Nenhuma entrada ou saída de membros guardada nos últimos "
                "%d dias. Use Buscar no celular." % DIAS_DA_MOVIMENTACAO
                if botoes else
                "Nenhuma entrada ou saída de membros guardada nos últimos "
                "%d dias." % DIAS_DA_MOVIMENTACAO, interromper=True)
        dlg = DialogoLista(
            pai, "Movimentação dos membros de %s" % self.conv.nome, rotulo,
            (), lambda _: self._avisos_da_movimentacao(), None, None,
            self._falar, botoes=botoes)
        lista["dlg"] = dlg
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _buscar_movimentacao(self, busca):
        """Pede ao celular o historico do grupo, fora da janela; o fim vem
        como um aviso falado."""
        self.jan.fala.falar(
            "Buscando no celular os últimos %d dias. Pode demorar alguns "
            "minutos; avisarei quando terminar. Depois, use Atualizar a "
            "lista." % DIAS_DA_MOVIMENTACAO, interromper=True)

        def trabalho():
            try:
                erro = busca(self.conv.id, DIAS_DA_MOVIMENTACAO)
            except Exception:
                log.error("busca da movimentação:\n%s",
                          traceback.format_exc())
                erro = "Não consegui pedir ao celular."
            if erro:
                wx.CallAfter(self.jan.fala.falar, erro, True)
        threading.Thread(target=trabalho, daemon=True,
                         name="busca-movimentacao").start()

    def _menu_membro(self, p):
        jan, conv = self.jan, self.conv
        if p.get("eu"):
            return []

        def com_conversa(funcao):
            def rodar():
                c = jan._garantir_conversa(conv.conta_id, p["id"], p["nome"])
                funcao(c)
            return rodar
        opcoes = [("Iniciar conversa", com_conversa(
            lambda c: self._iniciar(c)))]
        for rotulo, funcao in self._opcoes_de_conversa(p):
            opcoes.append((rotulo, funcao))
        d = self.dados or {}
        if d.get("sou_admin") and not p.get("dono"):
            if p.get("admin"):
                opcoes.append(("Tirar de administrador", lambda:
                               self.administrar("rebaixar", p["id"], None)))
            else:
                opcoes.append(("Promover a administrador", lambda:
                               self.administrar("promover", p["id"], None)))
            opcoes.append(("Remover do grupo...", lambda:
                           self._remover(p)))
        return opcoes

    def _opcoes_de_conversa(self, p):
        """Os itens da lista principal de conversas, para quem e membro."""
        jan, conv = self.jan, self.conv
        chave = (conv.conta_id, p["id"])
        existente = jan.indice.get(chave)
        if existente is None:
            # sem conversa ainda: so o que nao depende dela
            return [("Salvar como contato...", lambda: jan._salvar_pessoa(
                jan._garantir_conversa(conv.conta_id, p["id"], p["nome"])))]
        return [(r, f) for r, f in jan._opcoes_da_conversa(
            existente, com_abrir=False, com_detalhes=True)]

    def _iniciar(self, c):
        self.abrir_conversa = c
        wx.CallAfter(self._fechar_tudo)

    def _remover(self, p):
        r = dialogos.perguntar("confirmar_remover_pessoas", "Remover %s do grupo?" % p["nome"],
                          "Remover do grupo",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                          self.dlg)
        if r == wx.YES:
            self.administrar("remover", p["id"], None)

    def subgrupos(self):
        gente = (self.dados or {}).get("subgrupos", [])
        if not gente:
            self.jan.fala.falar("Nenhum grupo listado nesta comunidade.")
            return
        self._lista_de_grupos(
            "Grupos da comunidade", gente,
            fora=(self.dados or {}).get("subgrupos_fora", ()),
            comunidade=(self.dados or {}).get("comunidade_id", ""))

    def em_comum(self):
        self.jan.fala.falar("Procurando grupos em comum...",
                            interromper=True)

        def trabalho():
            try:
                achados = self.prov.grupos_em_comum(self.conv.id) \
                    if self.prov is not None else []
            except Exception:
                log.error("em comum:\n%s", traceback.format_exc())
                achados = []
            wx.CallAfter(self._mostrar_em_comum, achados)
        threading.Thread(target=trabalho, daemon=True,
                         name="grupos-em-comum").start()

    def _mostrar_em_comum(self, achados):
        if self.dlg is None:
            return
        if not achados:
            self.jan.fala.falar("Nenhum grupo em comum.")
            wx.MessageBox("Você e %s não têm grupos em comum." %
                          self.conv.nome, "Grupos em comum",
                          wx.OK | wx.ICON_INFORMATION, self.dlg)
            return
        self._lista_de_grupos("Grupos em comum com %s" % self.conv.nome,
                              achados)

    def _lista_de_grupos(self, titulo, achados, fora=(), comunidade=""):
        jan, conta = self.jan, self.conv.conta_id
        prov = self.prov

        def itens(_):
            # "fora" (grupos que o servidor nao lista como entrados) nao vira
            # rotulo: a lista de entrados pode vir incompleta e a pessoa
            # participar mesmo assim
            return [(nome, (cid, nome)) for cid, nome in achados]

        def menu(dado):
            cid, nome = dado
            conv = jan._garantir_conversa(conta, cid, nome, tipo="grupo")
            # o provedor precisa conhecer a conversa para conferir se a conta
            # participa e pode escrever nela
            p = jan.contas.provedor(conta) if jan.contas else None
            if p is not None and hasattr(p, "adotar_conversa"):
                p.adotar_conversa(conv)
            opcoes = jan._opcoes_da_conversa(conv, com_abrir=True,
                                             com_detalhes=True)
            if comunidade and cid in fora and prov is not None:
                opcoes.insert(0, ("Entrar neste grupo da comunidade",
                                  lambda: self._entrar_no_grupo(
                                      comunidade, cid, nome)))
            return opcoes
        self._sub(DialogoLista(self.dlg, titulo, "Grupos (Menu abre as "
                               "ações)", (), itens, menu))

    def _entrar_no_grupo(self, comunidade, cid, nome):
        """Pede ao WhatsApp para entrar num grupo da comunidade."""
        jan = self.jan
        jan.fala.falar("Entrando no grupo...", interromper=True)

        def depois(resultado):
            if resultado is None or isinstance(resultado, Exception):
                texto = "Não consegui entrar no grupo %s: %s" % (
                    nome, resultado or "erro desconhecido")
            else:
                texto = {
                    "entrou": "Você entrou no grupo %s." % nome,
                    "pedido": "Pedido enviado. Um administrador do grupo %s "
                              "precisa aprovar sua entrada." % nome,
                    "pendente": "Você já tem um pedido de entrada pendente "
                                "no grupo %s." % nome}.get(
                    resultado, "Resposta do WhatsApp: %s." % resultado)
            jan.fala.falar(texto, interromper=True)
            if self.dlg is not None:
                wx.MessageBox(texto, "Grupo da comunidade",
                              wx.OK | wx.ICON_INFORMATION, self.dlg)

        def trabalho():
            try:
                return self.prov.entrar_no_grupo_da_comunidade(comunidade, cid)
            except Exception as e:
                log.error("entrar no grupo da comunidade:\n%s",
                          traceback.format_exc())
                return e
        self._em_segundo_plano("entrar-no-grupo", trabalho, depois)

    # ---- convite, foto, pedidos de entrada
    def _em_segundo_plano(self, nome, trabalho, depois):
        """Roda trabalho() fora da interface e entrega o resultado a
        depois(resultado) na thread da interface (None se deu erro)."""
        def rodar():
            try:
                resultado = trabalho()
            except Exception:
                log.error("%s:\n%s", nome, traceback.format_exc())
                resultado = None
            wx.CallAfter(depois, resultado)
        threading.Thread(target=rodar, daemon=True, name=nome).start()

    def convite(self, pai=None):
        """Link de convite do grupo, com QR Code."""
        jan = self.jan
        jan.fala.falar("Pedindo o link de convite...", interromper=True)

        def depois(resultado):
            if self.dlg is None:
                return
            if not resultado or not resultado[0]:
                texto = resultado[1] if resultado else "Não consegui o link."
                jan.fala.falar(texto, interromper=True)
                wx.MessageBox(texto, "Link de convite",
                              wx.OK | wx.ICON_WARNING, pai or self.dlg)
                return
            from aurora_social.interface.grupo_extras import DialogoConvite
            dlg = DialogoConvite(
                pai or self.dlg, resultado[1], jan._copiar_texto,
                lambda: self.prov.administrar_grupo(
                    self.conv.id, "revogar_link"), jan.fala)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()
        self._em_segundo_plano(
            "convite", lambda: self.prov.administrar_grupo(
                self.conv.id, "link"), depois)

    def pedidos(self, pai=None):
        """Pedidos de entrada: aprovar ou recusar."""
        from aurora_social.interface.grupo_extras import DialogoPedidos
        dlg = DialogoPedidos(pai or self.dlg, self.prov, self.conv.id,
                             self.conv.nome, self.jan.fala)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def ver_foto(self):
        """Baixa a foto do grupo ou do contato e abre no programa de imagens
        do Windows."""
        def abrir(caminho):
            if os.name != "nt":
                self.jan.fala.falar(caminho)
                return
            try:
                os.startfile(caminho)
            except OSError:
                log.error("foto de perfil:\n%s", traceback.format_exc())
                self.jan.fala.falar("Não consegui abrir a foto.",
                                    interromper=True)
                return
            self.jan.fala.falar("Foto aberta.", interromper=True)
        self._foto_em_arquivo(abrir)

    def descrever_foto(self):
        """Baixa a foto do grupo ou do contato e a manda para os provedores
        de IA de imagem, na ordem escolhida em Configurações."""
        quem = "grupo" if self.conv.tipo != "privada" else "contato"
        self._foto_em_arquivo(lambda caminho: self.jan._ia_descrever_arquivo(
            caminho, "Foto do %s %s" % (quem, self.conv.nome)))

    def _foto_em_arquivo(self, pronta):
        """Baixa a foto de perfil para a pasta temporaria e chama
        `pronta(caminho)` na janela; se nao der, diz por que."""
        jan = self.jan
        grupo = self.conv.tipo != "privada"
        quem = "grupo" if grupo else "contato"
        jan.fala.falar("Baixando a foto do %s..." % quem, interromper=True)

        def depois(resultado):
            if not resultado or not resultado[0]:
                texto = resultado[1] if resultado else "Não consegui a foto."
                jan.fala.falar(texto, interromper=True)
                if self.dlg is not None:
                    wx.MessageBox(texto, "Foto do %s" % quem,
                                  wx.OK | wx.ICON_INFORMATION, self.dlg)
                return
            from aurora_social.nucleo import grupo as ng
            try:
                pasta = ng.pasta_das_fotos()
                os.makedirs(pasta, exist_ok=True)
                caminho = os.path.join(pasta, "%s-%s%s" % (
                    quem, "".join(c for c in self.conv.id if c.isalnum()),
                    ng.extensao_da_imagem(resultado[1])))
                with open(caminho, "wb") as f:
                    f.write(resultado[1])
            except OSError:
                log.error("foto de perfil:\n%s", traceback.format_exc())
                jan.fala.falar("Não consegui guardar a foto.",
                               interromper=True)
                return
            pronta(caminho)
        buscar = self.prov.foto_do_grupo if grupo else \
            self.prov.foto_do_contato
        self._em_segundo_plano("foto-do-" + quem,
                               lambda: buscar(self.conv.id), depois)

    def trocar_foto(self, pai=None):
        """Escolhe uma imagem e a poe como foto do grupo."""
        from aurora_social.interface.perfil import FILTRO_DE_IMAGENS
        from aurora_social.nucleo import perfil as np_
        alvo = pai or self.dlg
        dlg = wx.FileDialog(alvo, "Escolher a foto do grupo",
                            wildcard=FILTRO_DE_IMAGENS,
                            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            caminho = dlg.GetPath()
        finally:
            dlg.Destroy()
        try:
            foto = np_.preparar_foto(caminho)
        except ValueError as e:
            wx.MessageBox(str(e), "Foto do grupo", wx.OK | wx.ICON_WARNING,
                          alvo)
            return
        r = wx.MessageBox("Usar %s como foto do grupo %s?" % (
            os.path.basename(caminho), self.conv.nome), "Foto do grupo",
            wx.YES_NO | wx.ICON_QUESTION, alvo)
        if r == wx.YES:
            self.administrar("foto", foto, pai)

    def adicionar_a_grupo(self):
        """Da conversa com uma pessoa: escolhe um grupo que a conta
        administra e a adiciona nele."""
        jan = self.jan
        jan.fala.falar("Procurando os grupos que você administra...",
                       interromper=True)

        def depois(grupos):
            if self.dlg is None:
                return
            if not grupos:
                jan.fala.falar("Você não administra nenhum grupo.",
                               interromper=True)
                wx.MessageBox("Você não administra nenhum grupo.",
                              "Adicionar a um grupo",
                              wx.OK | wx.ICON_INFORMATION, self.dlg)
                return
            dlg = wx.SingleChoiceDialog(
                self.dlg, "Em qual grupo adicionar %s?" % self.conv.nome,
                "Adicionar a um grupo", [nome for _, nome in grupos])
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                cid, nome = grupos[dlg.GetSelection()]
            finally:
                dlg.Destroy()
            self._adicionar_em(cid, nome)
        self._em_segundo_plano("grupos-admin", self.prov.grupos_que_administro,
                               depois)

    def _adicionar_em(self, cid, nome):
        jan = self.jan
        jan.fala.falar("Adicionando ao grupo...", interromper=True)
        pessoa = self.conv.id

        def depois(resultado):
            ok, texto = resultado or (False, "Não consegui adicionar.")
            if ok:
                texto = "%s foi adicionado ao grupo %s." % (
                    self.conv.nome, nome)
            jan.fala.falar(texto, interromper=True)
            if self.dlg is not None:
                wx.MessageBox(texto, "Adicionar a um grupo", wx.OK | (
                    wx.ICON_INFORMATION if ok else wx.ICON_WARNING),
                    self.dlg)
        self._em_segundo_plano(
            "adicionar-ao-grupo", lambda: self.prov.administrar_grupo(
                cid, "adicionar", pessoa), depois)

    def adicionar_dos_contatos(self, pai):
        """Escolher, entre os contatos da conta, quem adicionar a este grupo."""
        jan = self.jan
        if self.prov is None:
            jan.fala.falar("A conta não está disponível.")
            return
        jan.fala.falar("Lendo os contatos...", interromper=True)
        cid, grupo = self.conv.id, self.conv.nome
        telegram = self.conv.servico == "telegram"

        def escolher(contatos):
            contatos = sorted(contatos or [], key=lambda c: c[1].lower())
            if not contatos:
                jan.fala.falar("Não há contatos salvos nesta conta.",
                               interromper=True)
                wx.MessageBox("Não há contatos salvos nesta conta. Use "
                              "\"Adicionar participante\" e digite o número.",
                              "Adicionar participantes",
                              wx.OK | wx.ICON_INFORMATION, pai)
                return
            from aurora_social.interface.convidar import DialogoConvidar
            candidatos = [(i, "%s, %s" % (n, t) if t else n)
                          for i, n, t in contatos]
            dlg = DialogoConvidar(
                pai, candidatos, quem_chama=grupo,
                pergunta="Quem adicionar ao grupo %s",
                botao="&Adicionar")
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                marcados = dlg.escolhidos()
            finally:
                dlg.Destroy()
            if not marcados:
                jan.fala.falar("Ninguém foi marcado.", interromper=True)
                return
            jan.fala.falar("Adicionando ao grupo...", interromper=True)

            def adicionar():
                feitos, falhas = [], []
                for ident, nome in marcados:
                    valor = ("id:" + ident) if telegram else ident
                    try:
                        ok, texto = self.prov.administrar_grupo(
                            cid, "adicionar", valor)
                    except Exception:
                        log.error("adicionar contato:\n%s",
                                  traceback.format_exc())
                        ok, texto = False, "erro"
                    (feitos if ok else falhas).append((nome, texto))
                return feitos, falhas

            def fim(resultado):
                feitos, falhas = resultado or ([], [])
                partes = []
                if feitos:
                    partes.append("%s adicionado(s) ao grupo." % len(feitos))
                for nome, texto in falhas:
                    partes.append("%s não foi adicionado: %s" % (
                        nome.split(",")[0], texto))
                texto = " ".join(partes) or "Não consegui adicionar."
                jan.fala.falar(texto, interromper=True)
                if falhas:
                    wx.MessageBox(texto, "Adicionar participantes",
                                  wx.OK | wx.ICON_WARNING, pai)
            self._em_segundo_plano("adicionar-contatos", adicionar, fim)
        self._em_segundo_plano("contatos-do-grupo",
                               self.prov.contatos_da_conta, escolher)

    # ---- administracao
    def administrar_grupo(self):
        if not self.dados:
            return
        self._sub(DialogoAdministrar(self.dlg, self, self.dados))

    def administrar(self, acao, valor, pai=None):
        jan = self.jan
        if self.prov is None:
            jan.fala.falar("A conta não está disponível.")
            return
        jan.fala.falar("Enviando ao serviço...", interromper=True)

        def trabalho():
            try:
                ok, texto = self.prov.administrar_grupo(self.conv.id, acao,
                                                        valor)
            except Exception as e:
                log.error("administrar:\n%s", traceback.format_exc())
                ok, texto = False, "Erro: %s" % type(e).__name__
            wx.CallAfter(self._resultado, acao, ok, texto, pai)
        threading.Thread(target=trabalho, daemon=True,
                         name="administrar").start()

    def _resultado(self, acao, ok, texto, pai):
        jan = self.jan
        jan.fala.falar(texto, interromper=True)
        alvo = pai or self.dlg
        if not ok:
            wx.MessageBox(texto, "Administrar grupo",
                          wx.OK | wx.ICON_WARNING, alvo)
        if ok and acao == "sair":
            if pai is not None:
                pai.EndModal(wx.ID_OK)
            if self.dlg is not None:
                self.dlg.EndModal(wx.ID_OK)
            return
        if ok and acao in ("nome", "descricao", "anuncio", "trancado",
                           "adicionar", "remover", "promover", "rebaixar"):
            self._atualizar()

    # ---- canal
    def silenciar_canal(self):
        silenciar = not (self.dados or {}).get("silenciado")
        self._canal("silenciar", silenciar)

    def seguir_canal(self):
        r = dialogos.perguntar("confirmar_grupos_e_canais", "Seguir o canal %s? Ele passa a fazer parte das "
                          "suas conversas no Telegram." % self.conv.nome,
                          "Seguir o canal",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                          self.dlg)
        if r != wx.YES:
            return
        jan = self.jan
        jan.fala.falar("Enviando ao serviço...", interromper=True)

        def trabalho():
            try:
                ok, texto = self.prov.entrar_em_conversa(self.conv.id)
            except Exception as e:
                ok, texto = False, "Erro: %s" % type(e).__name__
            wx.CallAfter(self._resultado_canal, "seguir", ok, texto)
        threading.Thread(target=trabalho, daemon=True,
                         name="canal").start()

    def deixar_de_seguir(self):
        r = dialogos.perguntar("confirmar_grupos_e_canais", "Deixar de seguir o canal %s?" % self.conv.nome,
                          "Deixar de seguir",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                          self.dlg)
        if r == wx.YES:
            self._canal("deixar_de_seguir", None)

    def _canal(self, acao, valor):
        jan = self.jan
        jan.fala.falar("Enviando ao serviço...", interromper=True)

        def trabalho():
            try:
                ok, texto = self.prov.administrar_canal(self.conv.id, acao,
                                                        valor)
            except Exception as e:
                ok, texto = False, "Erro: %s" % type(e).__name__
            wx.CallAfter(self._resultado_canal, acao, ok, texto)
        threading.Thread(target=trabalho, daemon=True,
                         name="canal").start()

    def _manter_ou_apagar_canal(self):
        """Depois de deixar de seguir: manter o canal na lista ou apagar a
        conversa e as mensagens guardadas aqui."""
        jan, conv = self.jan, self.conv
        r = wx.MessageBox(
            "Você deixou de seguir o canal %s.\n\nApagar a conversa da "
            "lista e as mensagens guardadas no Aurora Social? Sim apaga; Não "
            "mantém o canal na lista." % conv.nome, "Canal deixado de seguir",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self.dlg)
        if r != wx.YES:
            return
        if conv.chave in jan.indice:
            jan._remover_conversa_local(conv)
        jan.fala.falar("Conversa apagada da lista.", interromper=True)

    def _resultado_canal(self, acao, ok, texto):
        self.jan.fala.falar(texto, interromper=True)
        if not ok:
            wx.MessageBox(texto, "Canal", wx.OK | wx.ICON_WARNING, self.dlg)
            return
        if acao == "deixar_de_seguir":
            self._manter_ou_apagar_canal()
            if self.dlg is not None:
                self.dlg.EndModal(wx.ID_OK)
            return
        if self.dlg is not None:
            self._atualizar()


class ControleRecibos(object):
    """Quem recebeu, abriu e reproduziu uma mensagem enviada a um grupo: um
    botao por assunto na janela de detalhes da mensagem, cada um abrindo a
    lista de membros com a data e a hora, e o menu de contexto dos membros."""

    def __init__(self, jan, conv, recibos, nomes):
        self.jan, self.conv = jan, conv
        self.por_tipo = m.pessoas_por_recibo(recibos)
        self.nomes = nomes or {}
        self.abrir_conversa = None
        # as acoes de um membro sao as mesmas da lista de membros do grupo
        self._membros = _MembrosDeRecibo(jan, conv, self)

    def botoes(self):
        """[(rotulo, funcao(janela))] dos assuntos que tem alguem."""
        saida = []
        for tipo, rotulo, _ in m.ROTULOS_RECIBO:
            n = len(self.por_tipo[tipo])
            if n:
                saida.append(("%s por %s" % (rotulo, m.texto_pessoas(n)),
                              lambda dlg, t=tipo: self.lista(t, dlg)))
        return saida

    def pessoa(self, quem):
        nome = self.nomes.get(quem) or m._quem_legivel(quem)
        return {"id": quem, "nome": nome}

    def rotulo(self, quem, data):
        p = self.pessoa(quem)
        partes = [p["nome"]]
        if quem.endswith("@s.whatsapp.net") and \
                p["nome"] != "+" + quem.split("@")[0]:
            partes.append("+" + quem.split("@")[0])
        partes.append(time.strftime("%d/%m/%Y %H:%M:%S",
                                    time.localtime(data)) if data else "-")
        return ", ".join(partes)

    def lista(self, tipo, dlg):
        rotulo = next(r for t, r, _ in m.ROTULOS_RECIBO if t == tipo)
        verbo = next(v for t, _, v in m.ROTULOS_RECIBO if t == tipo)
        pessoas = self.por_tipo[tipo]

        def itens(_):
            return [(self.rotulo(q, d), self.pessoa(q)) for q, d in pessoas]
        lista = DialogoLista(
            dlg, "%s por %s" % (rotulo, m.texto_pessoas(len(pessoas))),
            "Quem %s a mensagem (Menu abre as ações)" % verbo, (), itens,
            self._membros._menu_membro)
        self._membros.pai = dlg
        self._membros._sub(lista)


class _MembrosDeRecibo(object):
    """O menu de um membro, o mesmo da lista de membros do grupo."""

    def __init__(self, jan, conv, dono):
        self.jan, self.conv, self.dono = jan, conv, dono
        self.dados = None
        self.abrir_conversa = None
        self.ver = None
        self.dlg = None
        self.pai = None
        self.prov = jan.contas.provedor(conv.conta_id) if jan.contas \
            else None

    _menu_membro = ControleDetalhes._menu_membro
    _opcoes_de_conversa = ControleDetalhes._opcoes_de_conversa

    def _iniciar(self, c):
        self.abrir_conversa = c
        wx.CallAfter(self._fechar_tudo)

    def _fechar_tudo(self):
        for w in wx.GetTopLevelWindows():
            if isinstance(w, DialogoLista) and w.IsModal():
                w.EndModal(wx.ID_OK)

    def _sub(self, dlg):
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        if self.abrir_conversa is not None:
            self.dono.abrir_conversa = self.abrir_conversa
            if self.pai is not None:
                self.pai.EndModal(wx.ID_OK)       # fecha os detalhes tambem

    def administrar(self, *a, **k):
        pass
