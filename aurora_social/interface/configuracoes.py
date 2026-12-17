# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Janela de configuracoes no estilo do NVDA: busca no alto, categorias numa
lista vertical e, ao lado, as opcoes da categoria como controles nativos.

Tab vai da busca para as categorias, depois para as opcoes e para os botoes
OK, Cancelar e Aplicar. A descricao de cada opcao e falada pelo programa
logo depois do foco (F1 repete); nao e um texto da janela, porque o NVDA le
todos os textos fixos de uma janela ao abri-la.
"""
import os
import threading

import wx

from aurora_social import config
from aurora_social.acessibilidade.fala import bipe, tocar_tom_de_chamada

from aurora_social.nucleo import atalhos as nucleo_atalhos
from aurora_social.nucleo import pacotes_de_som
from aurora_social.nucleo.configuracoes import (CATEGORIA_BUSCA,
                                           ModeloConfiguracoes,
                                           aviso_experimental)


def avisar_experimental(dono, opcao):
    """Marcou uma caixa dos recursos experimentais: uma janela so com OK diz
    que e experimental. Nao e modal de verdade para o resto do programa: e a
    janela de configuracoes, que ja e modal, que a abre."""
    texto = aviso_experimental(opcao)
    if texto is None:
        return
    wx.MessageBox(texto, "Recurso experimental", wx.OK | wx.ICON_WARNING,
                  dono)


# Os campos dos bots ficam junto dos provedores, nao soltos na categoria.
OPCOES_DOS_BOTS_DE_IA = {
    "ia_bot_nome": ("Bot do Telegram", "@nome"),
    "ia_bot_whatsapp_numero": ("Bot do WhatsApp", "número"),
    "ia_bot_traducao_nome": ("Bot tradutor do Telegram", "@nome")}

class DialogoConfiguracoes(wx.Dialog):
    def __init__(self, pai, cfg, aplicador, categoria_inicial=None,
                 fala=None, privacidade=None, ia=None, atalhos=None,
                 dispositivos=None):
        """aplicador(chave, valor) executa uma mudanca (efeitos incluidos).
        dispositivos(dona) abre a janela de dispositivos de som."""
        super().__init__(pai, title="Configurações do Aurora Social",
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.dispositivos = dispositivos
        self.modelo = ModeloConfiguracoes(cfg)
        self.modelo.registro = atalhos   # funcoes que aceitam atalho
        self.lista_atalhos = None        # lista de funcoes, se aberta
        self.aplicador = aplicador
        self.fala = fala
        # contas do WhatsApp e leitura da privacidade delas (ver janela)
        self.privacidade = privacidade
        self.ia = ia                 # chaves e testes dos provedores de IA
        self.lista_sons = None       # lista de eventos de som, se aberta
        self._espera = None          # fala da descricao agendada
        self._opcao_em_foco = None
        self.Bind(wx.EVT_CHAR_HOOK, self._ao_tecla)
        self.categorias = []
        self.controles = {}          # chave -> controle
        self._montar()
        self._preencher_categorias(categoria_inicial)

    # ------------------------------------------------------------- layout
    def _montar(self):
        lay = wx.BoxSizer(wx.VERTICAL)
        lay.Add(wx.StaticText(self, label="&Buscar nas configurações"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.busca = wx.TextCtrl(self, name="Buscar nas configurações",
                                 size=(520, -1))
        self.busca.Bind(wx.EVT_TEXT, self._ao_buscar)
        lay.Add(self.busca, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        corpo = wx.BoxSizer(wx.HORIZONTAL)
        col = wx.BoxSizer(wx.VERTICAL)
        # Sem rotulo nem nome: o NVDA fala "lista" e o item (Avisos, 1 de 4),
        # sem repetir "categorias" antes do item.
        # ListCtrl de uma coluna, como nas configuracoes do NVDA: o ListBox
        # fazia o NVDA falar a categoria duas vezes ao chegar nele com Tab.
        self.lista = wx.ListCtrl(
            self, size=(180, 300),
            style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_NO_HEADER)
        self.lista.InsertColumn(0, "Categoria", width=160)
        self._trocando = False
        self.lista.Bind(wx.EVT_LIST_ITEM_SELECTED,
                        self._ao_escolher_categoria)
        col.Add(self.lista, 1, wx.EXPAND)
        corpo.Add(col, 0, wx.EXPAND | wx.ALL, 10)

        self.painel = wx.ScrolledWindow(self, size=(460, 300))
        self.painel.SetScrollRate(0, 10)
        self.lay_painel = wx.BoxSizer(wx.VERTICAL)
        self.painel.SetSizer(self.lay_painel)
        corpo.Add(self.painel, 1, wx.EXPAND | wx.TOP | wx.RIGHT | wx.BOTTOM,
                  10)
        lay.Add(corpo, 1, wx.EXPAND)


        botoes = wx.BoxSizer(wx.HORIZONTAL)
        ok = wx.Button(self, wx.ID_OK, "OK")
        cancelar = wx.Button(self, wx.ID_CANCEL, "Cancelar")
        self.btn_aplicar = wx.Button(self, wx.ID_APPLY, "&Aplicar")
        ok.SetDefault()
        for b in (ok, cancelar, self.btn_aplicar):
            botoes.Add(b, 0, wx.LEFT, 8)
        lay.Add(botoes, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        ok.Bind(wx.EVT_BUTTON, self._ao_ok)
        self.btn_aplicar.Bind(wx.EVT_BUTTON, lambda e: self._aplicar())
        self.SetSizerAndFit(lay)
        self.SetMinSize(self.GetSize())

    # --------------------------------------------------------- categorias
    def _categoria_escolhida(self):
        i = self.lista.GetFirstSelected()
        return i if 0 <= i < len(self.categorias) else -1

    def _preencher_categorias(self, escolher=None):
        atual = escolher
        i = self._categoria_escolhida()
        if atual is None and i >= 0:
            atual = self.categorias[i]
        self.categorias = self.modelo.lista_de_categorias()
        if self.modelo.busca.strip():
            atual = CATEGORIA_BUSCA
        i = self.categorias.index(atual) if atual in self.categorias else 0
        self._trocando = True
        try:
            self.lista.DeleteAllItems()
            for nome in self.categorias:
                self.lista.InsertItem(self.lista.GetItemCount(), nome)
            self.lista.Select(i)
            self.lista.Focus(i)
        finally:
            self._trocando = False
        self._mostrar_opcoes(self.categorias[i])

    def _ao_escolher_categoria(self, evento):
        if self._trocando:
            return
        i = evento.GetIndex() if evento is not None else             self._categoria_escolhida()
        if 0 <= i < len(self.categorias):
            self._mostrar_opcoes(self.categorias[i])

    def _ao_buscar(self, evento):
        self.modelo.busca = self.busca.GetValue()
        self._preencher_categorias()

    # ------------------------------------------------------------- opcoes
    def _mostrar_opcoes(self, categoria):
        # Os controles da privacidade vao ser destruidos: uma leitura ainda em
        # andamento nao pode mais mexer neles quando terminar.
        self._priv_ficha = getattr(self, "_priv_ficha", 0) + 1
        self.lay_painel.Clear(delete_windows=True)
        self.controles = {}
        self.lista_sons = None
        if categoria == "Sons" and not self.modelo.busca.strip():
            self._criar_sons()          # tela propria, sem opcoes comuns
            self.painel.Layout()
            self.painel.FitInside()
            return
        self.lista_atalhos = None
        if categoria == "Atalhos" and not self.modelo.busca.strip() \
                and self.modelo.registro is not None:
            self._criar_atalhos()
            self.painel.Layout()
            self.painel.FitInside()
            return
        opcoes = self.modelo.opcoes(categoria)
        destinos = self._destinos() if categoria == CATEGORIA_BUSCA else []
        if not opcoes and not destinos:
            self.lay_painel.Add(
                wx.StaticText(self.painel,
                              label="Nenhuma configuração encontrada."),
                0, wx.ALL, 8)
        for o in opcoes:
            if o.chave not in config.OPCOES_DE_GERENCIAR_CONTAS and not (
                    o.chave in OPCOES_DOS_BOTS_DE_IA and self.ia is not None
                    and categoria != CATEGORIA_BUSCA):
                self._criar_opcao(o)
        for i, d in enumerate(destinos):
            self._criar_destino(i, d)
        if categoria != CATEGORIA_BUSCA:
            for grupo in self.modelo.grupos(categoria):
                self._criar_botao_grupo(categoria, grupo)
        if categoria == "Interface" and not self.modelo.busca.strip():
            self._criar_botao_lista_conversas()
            self._criar_botao_filtros()
        if categoria == "Mensagens" and not self.modelo.busca.strip():
            self._criar_botao_lista_mensagens()
        if categoria == "Mídias" and not self.modelo.busca.strip() \
                and self.dispositivos is not None:
            self._criar_botao_dispositivos()
        if categoria == "Privacidade" and self.privacidade is not None \
                and not self.modelo.busca.strip():
            self._criar_privacidade_conta()
        if categoria == "Avançado" and not self.modelo.busca.strip():
            self._criar_botao_redefinir()
        if categoria == "Inteligência artificial" and self.ia is not None \
                and not self.modelo.busca.strip():
            self._criar_ia()
        self.painel.Layout()
        self.painel.FitInside()

    # ------------------------------------- o que a busca acha fora das opcoes
    def _destinos(self):
        """Sem o que esta janela nao tem como mostrar."""
        fora = set()
        if self.privacidade is None:
            fora.add("privacidade")
        if self.ia is None:
            fora |= {"ia", "provedor_ia"}
        return [d for d in self.modelo.destinos_da_busca()
                if d.tipo not in fora]

    def _criar_destino(self, i, destino):
        """Botao que leva ao lugar onde o item achado fica."""
        b = wx.Button(self.painel, label=destino.rotulo)
        b.Bind(wx.EVT_BUTTON, lambda e, d=destino, k=i: self._ir_para(d, k))
        b.Bind(wx.EVT_SET_FOCUS, lambda e, d=destino: self._ao_focar(e, d))
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["destino:%d" % i] = b

    def _ir_para(self, destino, indice=None):
        """Janelas das listas abrem por cima dos resultados, para seguir
        neles depois; o resto fica numa categoria, e a busca sai da frente."""
        if destino.tipo in ("lista_conversas", "lista_mensagens",
                            "aviso_nova", "filtros"):
            if destino.tipo == "lista_conversas":
                self._abrir_lista_conversas(destino.alvo)
            elif destino.tipo == "filtros":
                self._abrir_filtros()
            elif destino.tipo == "aviso_nova":
                self._abrir_aviso_nova(destino.alvo)
            else:
                self._abrir_lista_mensagens(destino.alvo)
            b = self.controles.get("destino:%s" % indice)
            if b:
                b.SetFocus()
            return
        categoria = {"sons": "Sons", "atalhos": "Atalhos",
                     "atalhos_busca": "Atalhos", "codigo": "Privacidade",
                     "privacidade": "Privacidade",
                     "ia": "Inteligência artificial",
                     "provedor_ia": "Inteligência artificial"}[destino.tipo]
        self.busca.ChangeValue("")
        self.modelo.busca = ""
        self._preencher_categorias(categoria)
        getattr(self, "_focar_" + destino.tipo)(destino.alvo)

    def _focar_sons(self, evento):
        chaves = [c for c, _ in pacotes_de_som.eventos()]
        if evento in chaves:
            self.lista_sons.SetSelection(chaves.index(evento))
            self.lista_sons.SetFocus()
        else:
            self.cx_pacote.SetFocus()

    def _focar_atalhos(self, chave):
        self._atalhos_preencher(chave)
        self.lista_atalhos.SetFocus()

    def _focar_atalhos_busca(self, texto):
        self.busca_atalhos.ChangeValue(texto)
        self._atalhos_preencher()
        self.lista_atalhos.SetFocus()

    def _focar_codigo(self, _):
        c = self.controles.get("trancadas_exigir_codigo")
        if c is not None:
            c.SetFocus()                   # (a busca mostra a opcao solta)
        else:
            self._abrir_grupo("Privacidade", "Conversas trancadas",
                              foco="trancadas_exigir_codigo")

    def _focar_privacidade(self, campo):
        """A leitura da conta pode estar em andamento, com as caixas apagadas:
        nesse caso o foco chega quando ela terminar."""
        par = getattr(self, "_priv_caixas", {}).get(campo)
        if campo == "status" and hasattr(self, "_priv_status"):
            self._priv_status.SetFocus()
        elif par is not None and par[1].IsEnabled():
            par[1].SetFocus()
        elif par is not None:
            self._priv_foco = campo
            self.lista.SetFocus()
        else:
            self.lista.SetFocus()

    def _focar_ia(self, tarefa):
        from aurora_social.nucleo.ia import catalogo
        self.cx_ia_tarefa.SetSelection(catalogo.TAREFAS.index(tarefa))
        self._ia_preencher("")
        self.lista_ia.SetFocus()

    def _focar_provedor_ia(self, provedor):
        from aurora_social.nucleo.ia import catalogo
        tarefa = next(t for t in catalogo.TAREFAS
                      if provedor in dict(catalogo.provedores_da_tarefa(t)))
        self.cx_ia_tarefa.SetSelection(catalogo.TAREFAS.index(tarefa))
        self._ia_preencher(provedor)
        self.lista_ia.SetFocus()
        self._configurar_provedor_ia(provedor)

    # ------------------------------------------------------------ atalhos
    def _criar_atalhos(self):
        """Busca, lista de funcoes com a tecla de cada uma (Enter ou duplo
        clique altera) e os botoes Alterar, Remover e Restaurar."""
        p, lay = self.painel, self.lay_painel
        for o in self.modelo.opcoes("Atalhos"):
            self._criar_opcao(o)         # Mostrar as teclas nos controles
        lay.Add(wx.StaticText(p, label="Buscar função ou atalho:"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.busca_atalhos = wx.TextCtrl(p, name="Buscar função ou atalho")
        lay.Add(self.busca_atalhos, 0, wx.EXPAND | wx.ALL, 8)
        lay.Add(wx.StaticText(p, label="Categoria:"), 0,
                wx.LEFT | wx.RIGHT, 8)
        self.cx_atalho_categoria = wx.Choice(p, name="Categoria")
        self.cx_atalho_categoria.Set(
            ["Todas"] + self.modelo.atalhos_categorias())
        self.cx_atalho_categoria.SetSelection(0)
        lay.Add(self.cx_atalho_categoria, 0, wx.EXPAND | wx.ALL, 8)
        lay.Add(wx.StaticText(p, label="Funções (Enter altera o atalho):"),
                0, wx.LEFT | wx.RIGHT, 8)
        self.lista_atalhos = wx.ListBox(p, name="Funções", size=(-1, 230))
        lay.Add(self.lista_atalhos, 1, wx.EXPAND | wx.ALL, 8)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        self.btn_atalho_alterar = wx.Button(p, label="Alterar atalho...")
        self.btn_atalho_remover = wx.Button(p, label="Remover atalho")
        self.btn_atalho_padrao = wx.Button(p, label="Restaurar o padrão")
        self.btn_atalho_todos = wx.Button(p, label="Restaurar todos os padrões")
        for b in (self.btn_atalho_alterar, self.btn_atalho_remover,
                  self.btn_atalho_padrao, self.btn_atalho_todos):
            linha.Add(b, 0, wx.RIGHT | wx.BOTTOM, 8)
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT, 8)
        self._atalhos_itens = []
        self.busca_atalhos.Bind(wx.EVT_TEXT,
                                lambda e: self._atalhos_preencher())
        self.cx_atalho_categoria.Bind(
            wx.EVT_CHOICE, lambda e: self._atalhos_preencher())
        self.lista_atalhos.Bind(wx.EVT_LISTBOX_DCLICK,
                                lambda e: self._atalhos_alterar())
        self.lista_atalhos.Bind(wx.EVT_KEY_DOWN, self._atalhos_tecla)
        self.btn_atalho_alterar.Bind(wx.EVT_BUTTON,
                                     lambda e: self._atalhos_alterar())
        self.btn_atalho_remover.Bind(wx.EVT_BUTTON,
                                     lambda e: self._atalhos_remover())
        self.btn_atalho_padrao.Bind(wx.EVT_BUTTON,
                                    lambda e: self._atalhos_padrao())
        self.btn_atalho_todos.Bind(wx.EVT_BUTTON,
                                   lambda e: self._atalhos_todos())
        self._atalhos_preencher()

    def _atalhos_texto(self, acao, canon):
        return "%s, %s: %s" % (acao.rotulo, acao.categoria,
                               nucleo_atalhos.exibir(canon) or "sem atalho")

    def _atalhos_categoria(self):
        """A categoria escolhida na caixa; vazio quer dizer todas."""
        caixa = getattr(self, "cx_atalho_categoria", None)
        if caixa is None or caixa.GetSelection() <= 0:
            return ""
        return caixa.GetString(caixa.GetSelection())

    def _atalhos_preencher(self, manter=None):
        """Mostra as funcoes da categoria escolhida que casam com a busca;
        `manter` e a chave da funcao que continua selecionada."""
        if manter is None:
            manter = self._atalhos_chave()
        self._atalhos_itens = self.modelo.atalhos_lista(
            self.busca_atalhos.GetValue())
        categoria = self._atalhos_categoria()
        if categoria:
            self._atalhos_itens = [(a, c) for a, c in self._atalhos_itens
                                   if a.categoria == categoria]
        itens = [self._atalhos_texto(a, c) for a, c in self._atalhos_itens] \
            or ["Nenhuma função encontrada."]
        self.lista_atalhos.Set(itens)
        chaves = [a.chave for a, _ in self._atalhos_itens]
        if chaves:
            self.lista_atalhos.SetSelection(
                chaves.index(manter) if manter in chaves else 0)
        for b in (self.btn_atalho_alterar, self.btn_atalho_remover,
                  self.btn_atalho_padrao):
            b.Enable(bool(chaves))

    def _atalhos_chave(self):
        i = self.lista_atalhos.GetSelection()
        if 0 <= i < len(self._atalhos_itens):
            return self._atalhos_itens[i][0].chave
        return None

    def _atalhos_tecla(self, evt):
        if evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and \
                not (evt.ControlDown() or evt.AltDown() or evt.ShiftDown()):
            self._atalhos_alterar()
            return
        evt.Skip()

    def _atalhos_dizer(self, texto):
        if self.fala is not None:
            self.fala.falar(texto, interromper=True)

    def _atalhos_alterar(self):
        from aurora_social.interface import atalhos as ui_atalhos
        chave = self._atalhos_chave()
        if chave is None:
            return
        acao = self.modelo.registro.acoes[chave]
        escolha = ui_atalhos.escolher_atalho(
            self, acao.rotulo, self.modelo.atalho_de(chave),
            lambda texto, interromper=True: self._atalhos_dizer(texto))
        if escolha is None:
            return
        canon = "" if escolha == ui_atalhos.REMOVER else escolha
        self._atalhos_definir(chave, canon)

    def _atalhos_definir(self, chave, canon):
        """Poe a combinacao na funcao; se outra a usa, avisa e pergunta se
        substitui."""
        outro = self.modelo.atalho_definir(chave, canon)
        if outro is not None:
            r = wx.MessageBox(
                "O atalho %s já é usado por \"%s\" (%s). Substituir? \"%s\" "
                "ficará sem atalho." % (nucleo_atalhos.exibir(canon),
                                       outro.rotulo, outro.categoria,
                                       outro.rotulo),
                "Atalho em uso", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
                self)
            if r != wx.YES:
                self._atalhos_dizer("Atalho não alterado.")
                return
            self.modelo.atalho_definir(chave, canon, substituir=True)
        self._atalhos_preencher(chave)
        self._atalhos_dizer("Atalho %s. Aplique para valer." % (
            nucleo_atalhos.texto_falado(canon) if canon else "removido"))

    def _atalhos_remover(self):
        chave = self._atalhos_chave()
        if chave is not None:
            self._atalhos_definir(chave, "")

    def _atalhos_padrao(self):
        chave = self._atalhos_chave()
        if chave is None:
            return
        padrao = self.modelo.registro.acoes[chave].padrao
        self._atalhos_definir(chave, padrao)

    def _atalhos_todos(self):
        r = wx.MessageBox("Voltar todos os atalhos ao padrão?",
                          "Restaurar atalhos",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return
        self.modelo.atalhos_restaurar_todos()
        self._atalhos_preencher()
        self._atalhos_dizer("Todos os atalhos voltaram ao padrão. Aplique "
                            "para valer.")

    # ----------------------------------------------- pacotes de sons
    def _criar_sons(self):
        """Caixa de pacotes, lista de eventos (Enter ou Espaco ativa e
        desativa) e, no evento, Ouvir som, Procurar som e, nos pacotes
        personalizados, a caixa com os arquivos que ja estao na pasta. Os
        pacotes Padrao e Aurora Social nao se editam."""
        p, lay = self.painel, self.lay_painel
        lay.Add(wx.StaticText(p, label="Pacote de sons:"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.cx_pacote = wx.Choice(p, name="Pacote de sons")
        lay.Add(self.cx_pacote, 0, wx.EXPAND | wx.ALL, 8)
        linha = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_novo_pacote = wx.Button(p, label="Novo pacote personalizado...")
        self.btn_excluir_pacote = wx.Button(p, label="Excluir este pacote")
        linha.Add(self.btn_novo_pacote, 0, wx.RIGHT, 8)
        linha.Add(self.btn_excluir_pacote, 0)
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT, 8)
        lay.Add(wx.StaticText(p, label="Eventos (Enter ou Espaço ativa e "
                                       "desativa):"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.lista_sons = wx.ListBox(p, name="Eventos", size=(-1, 230))
        lay.Add(self.lista_sons, 1, wx.EXPAND | wx.ALL, 8)
        self.lbl_arquivo_som = wx.StaticText(
            p, label="Sons na pasta do pacote:")
        lay.Add(self.lbl_arquivo_som, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.cx_arquivo_som = wx.Choice(p, name="Sons na pasta do pacote")
        lay.Add(self.cx_arquivo_som, 0, wx.EXPAND | wx.ALL, 8)
        linha2 = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_ouvir_som = wx.Button(p, label="Ouvir som")
        self.btn_procurar_som = wx.Button(p, label="Procurar som...")
        linha2.Add(self.btn_ouvir_som, 0, wx.RIGHT, 8)
        linha2.Add(self.btn_procurar_som, 0)
        lay.Add(linha2, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.cx_pacote.Bind(wx.EVT_CHOICE, lambda e: self._sons_escolher_pacote())
        self.lista_sons.Bind(wx.EVT_LISTBOX,
                             lambda e: self._sons_mostrar_arquivo())
        self.cx_arquivo_som.Bind(wx.EVT_CHOICE,
                                 lambda e: self._sons_escolher_arquivo())
        self.btn_novo_pacote.Bind(wx.EVT_BUTTON, lambda e: self._sons_novo())
        self.btn_excluir_pacote.Bind(wx.EVT_BUTTON,
                                     lambda e: self._sons_excluir())
        self.btn_ouvir_som.Bind(wx.EVT_BUTTON, lambda e: self._sons_ouvir())
        self.btn_procurar_som.Bind(wx.EVT_BUTTON,
                                   lambda e: self._sons_procurar())
        # o tom de chamada feita nao e um arquivo do pacote: uma caixa so,
        # que toca o tom ao escolher
        self._criar_opcao(next(o for o in config.OPCOES
                               if o.chave == "tom_de_chamada"))
        self._criar_opcao(next(o for o in config.OPCOES
                               if o.chave == "sons_sem_cortar"))
        self._criar_opcao(next(o for o in config.OPCOES
                               if o.chave == "volume_dos_sons"))
        self._sons_preencher_pacotes()
        self._sons_preencher_eventos()

    def _sons_preencher_pacotes(self):
        est = self.modelo.sons
        self._ids_pacotes = [i for i, _ in est.pacotes()]
        self.cx_pacote.Set([n for _, n in est.pacotes()])
        if est.ativo in self._ids_pacotes:
            self.cx_pacote.SetSelection(self._ids_pacotes.index(est.ativo))

    def _sons_preencher_eventos(self, manter=0):
        est = self.modelo.sons
        itens = [est.texto_do_evento(est.ativo, e, r)
                 for e, r in pacotes_de_som.eventos()]
        self.lista_sons.Set(itens)
        self.lista_sons.SetSelection(min(max(manter, 0), len(itens) - 1))
        custom = pacotes_de_som.editavel(est.ativo)
        self.btn_procurar_som.Show(custom)       # so nos personalizados
        self.btn_excluir_pacote.Enable(custom)
        self.lbl_arquivo_som.Show(custom)
        self.cx_arquivo_som.Show(custom)
        self._sons_preencher_arquivos()
        self.painel.Layout()

    def _sons_preencher_arquivos(self):
        """A caixa lista os sons que ja estao na pasta do pacote ativo."""
        est = self.modelo.sons
        self._arquivos_som = pacotes_de_som.arquivos_da_pasta(est.ativo)
        self.cx_arquivo_som.Set([nome for nome, _ in self._arquivos_som])
        self._sons_mostrar_arquivo()

    def _sons_mostrar_arquivo(self):
        """Marca na caixa o arquivo do evento escolhido, se ele esta na pasta."""
        evento, _ = self._sons_evento()
        if evento is None:
            return
        est = self.modelo.sons
        caminho = est.arquivo(est.ativo, evento)
        indice = -1
        if caminho:
            for i, (_, arquivo) in enumerate(self._arquivos_som):
                if os.path.normcase(os.path.abspath(arquivo)) == \
                        os.path.normcase(os.path.abspath(caminho)):
                    indice = i
                    break
        self.cx_arquivo_som.SetSelection(indice)

    def _sons_evento(self):
        i = self.lista_sons.GetSelection()
        todos = pacotes_de_som.eventos()
        return (todos[i][0], i) if 0 <= i < len(todos) else (None, -1)

    def _sons_atualizar_item(self, evento, i):
        est = self.modelo.sons
        rotulo = dict(pacotes_de_som.eventos())[evento]
        self.lista_sons.SetString(i, est.texto_do_evento(est.ativo, evento,
                                                         rotulo))

    def _sons_escolher_pacote(self):
        i = self.cx_pacote.GetSelection()
        if 0 <= i < len(self._ids_pacotes):
            self.modelo.sons.selecionar(self._ids_pacotes[i])
            self._sons_preencher_eventos()

    def _sons_escolher_arquivo(self):
        """O som escolhido na caixa vira o som do evento selecionado."""
        evento, i = self._sons_evento()
        est = self.modelo.sons
        if evento is None or not pacotes_de_som.editavel(est.ativo):
            return
        j = self.cx_arquivo_som.GetSelection()
        if not 0 <= j < len(self._arquivos_som):
            return
        caminho = self._arquivos_som[j][1]
        est.escolher(est.ativo, evento, caminho)
        self._sons_atualizar_item(evento, i)
        # toca o som escolhido no combobox; quem fala o item e o NVDA (ele le
        # o item selecionado do controle) e nao o programa
        bipe(evento, est.valor_para_ouvir(est.ativo, evento))

    def _sons_alternar(self):
        evento, i = self._sons_evento()
        if evento is None:
            return
        ativado = self.modelo.sons.alternar(self.modelo.sons.ativo, evento)
        self._sons_atualizar_item(evento, i)
        if self.fala is not None:
            self.fala.falar("ativado" if ativado else "desativado",
                            interromper=True)

    def _sons_ouvir(self):
        evento, _ = self._sons_evento()
        if evento is not None:
            est = self.modelo.sons
            bipe(evento, est.valor_para_ouvir(est.ativo, evento))

    def _sons_procurar(self):
        evento, i = self._sons_evento()
        est = self.modelo.sons
        if evento is None or not pacotes_de_som.editavel(est.ativo):
            return
        dlg = wx.FileDialog(
            self, "Escolha o som para este evento",
            wildcard="Sons|*.wav;*.ogg;*.opus;*.mp3;*.flac|"
                     "Todos os arquivos|*.*",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            origem = dlg.GetPath()
        finally:
            dlg.Destroy()
        est.escolher(est.ativo, evento, origem)
        self._sons_atualizar_item(evento, i)
        if self.fala is not None:
            self.fala.falar("Som escolhido: %s. Aplique para importar para "
                            "o pacote." % os.path.basename(origem),
                            interromper=True)

    def _sons_novo(self):
        est = self.modelo.sons
        dlg = wx.TextEntryDialog(self, "Nome do novo pacote de sons:",
                                 "Novo pacote personalizado")
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            nome = dlg.GetValue()
        finally:
            dlg.Destroy()
        pacote_id, erro = est.criar(nome)
        if erro:
            wx.MessageBox(erro, "Novo pacote", wx.OK | wx.ICON_WARNING, self)
            return
        est.selecionar(pacote_id)
        self._sons_preencher_pacotes()
        self._sons_preencher_eventos()
        self.cx_pacote.SetFocus()

    def _sons_excluir(self):
        est = self.modelo.sons
        if not pacotes_de_som.editavel(est.ativo):
            return
        nome = pacotes_de_som.nome_do_pacote(est.ativo)
        r = wx.MessageBox("Excluir o pacote %s e os sons dele? Isso vale "
                          "quando você aplicar." % nome, "Excluir pacote",
                          wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if r != wx.YES:
            return
        est.excluir(est.ativo)
        self._sons_preencher_pacotes()
        self._sons_preencher_eventos()
        self.cx_pacote.SetFocus()

    def _ao_mudar_volume_dos_sons(self, valor):
        self.modelo.definir("volume_dos_sons", valor)
        bipe("nova", volume=valor)

    def _criar_opcao(self, o):
        p = self.painel
        if o.numero:
            self.lay_painel.Add(wx.StaticText(p, label=o.rotulo + ":"), 0,
                                wx.LEFT | wx.RIGHT | wx.TOP, 8)
            c = wx.SpinCtrl(p, min=o.numero[0], max=o.numero[1],
                            initial=int(self.modelo.valor(o.chave)),
                            name=o.rotulo)
            c.Bind(wx.EVT_SPINCTRL, lambda e, o=o, c=c:
                   self.modelo.definir(o.chave, c.GetValue()))
            c.Bind(wx.EVT_TEXT, lambda e, o=o, c=c:
                   self.modelo.definir(o.chave, c.GetValue()))
            if o.chave == "volume_dos_sons":
                # ouve um aviso no volume escolhido, antes de aplicar
                c.Bind(wx.EVT_SPINCTRL, lambda e, c=c:
                       self._ao_mudar_volume_dos_sons(c.GetValue()))
        elif o.texto:
            self.lay_painel.Add(wx.StaticText(p, label=o.rotulo + ":"), 0,
                                wx.LEFT | wx.RIGHT | wx.TOP, 8)
            c = wx.TextCtrl(p, value=str(self.modelo.valor(o.chave) or ""),
                            name=o.rotulo, size=(320, -1))
            if not o.pasta:
                c.SetMaxLength(60)
            c.Bind(wx.EVT_TEXT, lambda e, o=o, c=c: self._ao_digitar(o, c))
        elif o.escolhas:
            escolhas = self.modelo.escolhas(o)
            self.lay_painel.Add(wx.StaticText(p, label=o.rotulo + ":"), 0,
                                wx.LEFT | wx.RIGHT | wx.TOP, 8)
            c = wx.Choice(p, choices=[r for _, r in escolhas],
                          name=o.rotulo)
            c.SetSelection(self.modelo.indice_da_escolha(o))
            c.Bind(wx.EVT_CHOICE, lambda e, o=o, c=c, esc=escolhas:
                   self._ao_escolher(o, esc[c.GetSelection()][0]))
        else:
            c = wx.CheckBox(p, label=o.rotulo, name=o.rotulo)
            c.SetValue(bool(self.modelo.valor(o.chave)))
            c.Bind(wx.EVT_CHECKBOX, lambda e, o=o, c=c:
                   self._ao_marcar(o, c.GetValue()))
        # A descricao nao e um texto da janela (o NVDA leria todos ao abrir):
        # e falada pelo programa pouco depois do foco, e F1 repete.
        c.Bind(wx.EVT_SET_FOCUS, lambda e, o=o: self._ao_focar(e, o))
        self.lay_painel.Add(c, 0, wx.ALL, 8)
        self.controles[o.chave] = c
        if o.pasta:
            b = wx.Button(p, label="Escolher a pasta...")
            b.Bind(wx.EVT_BUTTON, lambda e, o=o, c=c: self._escolher_pasta(o, c))
            self.lay_painel.Add(b, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        if o.chave == "trancadas_exigir_codigo":
            self._criar_campos_codigo()
        if o.chave == "navegador_lembrar_sites":
            self._criar_botao_levar_sites()
        self._sincronizar_atualizacoes()
        self._sincronizar_pasta()

    def _criar_botao_redefinir(self):
        """Botao que volta tudo ao padrao de fabrica (so vale ao aplicar)."""
        b = wx.Button(self.painel,
                      label="Redefinir as configurações aos padrões de fábrica")
        b.Bind(wx.EVT_BUTTON, lambda e: self._redefinir_padroes())
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["redefinir_padroes"] = b

    def _redefinir_padroes(self):
        r = wx.MessageBox(
            "Voltar todas as configurações aos padrões de fábrica? Isso inclui "
            "as listas, os atalhos e o pacote de sons. Suas contas, as chaves "
            "de IA, a privacidade e os pacotes de sons que você criou não "
            "mudam. Só vale quando você der OK ou Aplicar; Cancelar desfaz.",
            "Padrões de fábrica", wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION,
            self)
        if r != wx.YES:
            return
        self.modelo.redefinir_padroes()
        self._mostrar_opcoes("Avançado")
        b = self.controles.get("redefinir_padroes")
        if b is not None:
            b.SetFocus()
        if self.fala is not None:
            self.fala.falar("Padrões de fábrica marcados. Clique em OK ou "
                            "Aplicar para valer; Cancelar desfaz.",
                            interromper=True)

    def _criar_botao_grupo(self, categoria, grupo):
        """Um botao que abre, numa janela, as opcoes que ficam juntas."""
        b = wx.Button(self.painel, label=grupo)
        b.Bind(wx.EVT_BUTTON, lambda e: self._abrir_grupo(categoria, grupo))
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["grupo:" + grupo] = b

    def _criar_botao_lista_conversas(self):
        """Botao que abre o que a lista de conversas mostra e a ordem."""
        b = wx.Button(self.painel, label="Lista de conversas")
        b.Bind(wx.EVT_BUTTON, lambda e: self._abrir_lista_conversas())
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["lista_conversas"] = b

    def _criar_botao_filtros(self):
        """Botao que abre os filtros personalizados da lista de conversas."""
        b = wx.Button(self.painel, label="Filtros")
        b.Bind(wx.EVT_BUTTON, lambda e: self._abrir_filtros())
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["filtros"] = b

    def _abrir_filtros(self):
        from aurora_social.interface.filtros import DialogoFiltros
        from aurora_social.nucleo import modelos as m

        def contas():
            return m.opcoes_de_conta(
                [(d["id"], d["servico"], d.get("nome") or d["id"])
                 for d in self.modelo.cfg.contas()])
        dlg = DialogoFiltros(self, self.modelo.filtros_em_uso,
                             self.modelo.filtros_definir, contas, self.fala)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        b = self.controles.get("filtros")
        if b:
            b.SetFocus()

    def _abrir_aviso_nova(self, foco=None, dona=None):
        """Abre o que o aviso falado de mensagem nova diz. `dona` e a janela
        aberta por cima da qual ele nasce (a de Conteudo falado, quando o
        botao esta la)."""
        from aurora_social.acessibilidade.fala import bipe
        from aurora_social.interface.lista_conversas import DialogoAvisoNova
        from aurora_social.nucleo import aviso_de_nova as an

        def tocar(tipo):
            tipo = an.normalizar_tipo(tipo)
            bipe(an.EVENTOS_EXEMPLO[tipo],
                 servico=an.EXEMPLOS[tipo]["servico"].lower())

        dlg = DialogoAvisoNova(
            dona or self, self.modelo.aviso_em_uso, self.modelo.aviso_definir,
            self.fala, tocar=tocar, foco=foco)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def _criar_botao_dispositivos(self):
        """Botao que abre a escolha da saida de som e do microfone."""
        b = wx.Button(self.painel,
                      label="Dispositivos de som (saída e microfone)...")
        b.Bind(wx.EVT_BUTTON, lambda e: self._abrir_dispositivos())
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["dispositivos_som"] = b

    def _abrir_dispositivos(self):
        self.dispositivos(self)
        b = self.controles.get("dispositivos_som")
        if b:
            b.SetFocus()

    def _criar_botao_lista_mensagens(self):
        """Botao que abre o que a lista de mensagens mostra e a ordem."""
        b = wx.Button(self.painel, label="Lista de mensagens")
        b.Bind(wx.EVT_BUTTON, lambda e: self._abrir_lista_mensagens())
        self.lay_painel.Add(b, 0, wx.ALL, 8)
        self.controles["lista_mensagens"] = b

    def _abrir_lista_mensagens(self, foco=None):
        from aurora_social.interface.lista_conversas import DialogoListaConversas
        from aurora_social.nucleo import lista_mensagens as lm
        dlg = DialogoListaConversas(
            self, self.modelo.lista_msg_em_uso, self.modelo.lista_msg_definir,
            self.fala, nucleo=lm, titulo="Lista de mensagens",
            explicacao="O que cada mensagem mostra na lista de uma conversa "
                       "e em que ordem. Pelo menos um item fica ativado.",
            foco=foco)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        b = self.controles.get("lista_mensagens")
        if b:
            b.SetFocus()

    def _abrir_lista_conversas(self, foco=None):
        from aurora_social.interface.lista_conversas import DialogoListaConversas
        dlg = DialogoListaConversas(self, self.modelo.lista_em_uso,
                                    self.modelo.lista_definir, self.fala,
                                    foco=foco)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()
        b = self.controles.get("lista_conversas")
        if b:
            b.SetFocus()

    def _abrir_grupo(self, categoria, grupo, foco=None):
        dlg = DialogoGrupoOpcoes(
            self, grupo, self.modelo.opcoes_do_grupo(categoria, grupo))
        if foco == "codigo":
            campos = dlg.campos_codigo
            alvo = campos.get("atual") if campos.get("atual") and \
                campos["atual"][2] else campos.get("novo")
            if alvo is not None:
                alvo[1].SetFocus()
        elif foco in dlg.caixas:
            dlg.caixas[foco].SetFocus()
        dlg.ShowModal()
        dlg.Destroy()
        b = self.controles.get("grupo:" + grupo)
        if b:
            b.SetFocus()

    # ------------------------------------ provedores de IA
    def _criar_ia(self):
        """Uma lista de provedores por tarefa, como a de sons: Espaço ativa e
        desativa, Configurar abre o que é do provedor (chave e modelo, ou o
        @nome do bot) e Subir e Descer põem na ordem em que são tentados."""
        from aurora_social.nucleo.ia import catalogo
        p, lay = self.painel, self.lay_painel
        self._ia_chaves, self._ia_ligados, self._ia_nomes = [], [], {}
        lay.Add(wx.StaticText(
            p, label="Provedores de cada tarefa. Escolha a tarefa e, na "
                     "lista, use Espaço para ativar ou desativar cada "
                     "provedor, Configurar para a chave e o modelo (ou o "
                     "@nome do bot) e Subir e Descer para a ordem em que "
                     "são tentados. Se um falhar, o Aurora Social passa para o "
                     "próximo. Sem nenhum ativado, a tarefa fica desligada. "
                     "Os bots são serviços de terceiros: cada arquivo (ou "
                     "texto, no tradutor) vai para quem os mantém, pela sua "
                     "conta, e o pedido e a resposta ficam na sua conversa "
                     "com eles. Ative só se aceita isso. O bot tradutor só "
                     "traduz: ativado, é tentado antes dos provedores ao "
                     "traduzir."),
            0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        lay.Add(wx.StaticText(p, label="Tarefa:"), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.cx_ia_tarefa = wx.Choice(
            p, choices=[catalogo.NOMES_DE_TAREFA[t] for t in catalogo.TAREFAS],
            name="Tarefa")
        self.cx_ia_tarefa.SetSelection(0)
        lay.Add(self.cx_ia_tarefa, 0, wx.EXPAND | wx.ALL, 8)
        lay.Add(wx.StaticText(
            p, label="Provedores (Espaço ativa e desativa):"), 0,
            wx.LEFT | wx.RIGHT, 8)
        self.lista_ia = wx.ListBox(p, name="Provedores", size=(-1, 230))
        lay.Add(self.lista_ia, 1, wx.EXPAND | wx.ALL, 8)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        self.btn_ia_configurar = wx.Button(p, label="Configurar...")
        self.btn_ia_subir = wx.Button(p, label="Subir na ordem")
        self.btn_ia_descer = wx.Button(p, label="Descer na ordem")
        for b in (self.btn_ia_configurar, self.btn_ia_subir,
                  self.btn_ia_descer):
            linha.Add(b, 0, wx.RIGHT | wx.BOTTOM, 8)
        lay.Add(linha, 0, wx.LEFT | wx.RIGHT, 8)
        self.cx_ia_tarefa.Bind(wx.EVT_CHOICE,
                               lambda e: self._ia_preencher(""))
        self.lista_ia.Bind(wx.EVT_LISTBOX_DCLICK,
                           lambda e: self._ia_configurar())
        self.btn_ia_configurar.Bind(wx.EVT_BUTTON,
                                    lambda e: self._ia_configurar())
        self.btn_ia_subir.Bind(wx.EVT_BUTTON, lambda e: self._ia_mover(-1))
        self.btn_ia_descer.Bind(wx.EVT_BUTTON, lambda e: self._ia_mover(1))
        self._ia_preencher("")

    def _tarefa_ia(self):
        from aurora_social.nucleo.ia import catalogo
        return catalogo.TAREFAS[max(self.cx_ia_tarefa.GetSelection(), 0)]

    def _ia_chave(self):
        i = self.lista_ia.GetSelection()
        return self._ia_chaves[i] if 0 <= i < len(self._ia_chaves) else None

    def _ia_dizer(self, texto):
        if self.fala is not None:
            self.fala.falar(texto, interromper=True)

    def _situacao_ia(self, chave):
        """O que a lista diz de um provedor depois do nome: se a chave está
        guardada e o modelo (ou o @nome e o número do bot)."""
        from aurora_social.nucleo.ia import catalogo, externos
        if chave == externos.META:
            ha = any(d.get("servico") == "whatsapp"
                     and d.get("ativa", True) is not False
                     for d in self.modelo.cfg.contas())
            return ("pela conta do WhatsApp" if ha
                    else "sem conta do WhatsApp conectada")
        if externos.e_externo(chave):
            opcao = next(o for o in config.OPCOES
                         if o.chave == externos.OPCAO_DO_BOT[chave])
            valor = (self.modelo.valor(opcao.chave) or "").strip()
            campo = "número" if chave == externos.WHATSAPP else "@nome"
            partes = [valor if valor else "sem " + campo]
            if not self.modelo._ha_conta_para(opcao):
                partes.append("sem conta do %s conectada" % (
                    "WhatsApp" if chave == externos.WHATSAPP else "Telegram"))
            return ", ".join(partes)
        pendentes = self.modelo.ia_chaves
        if chave in pendentes:
            tem = ("chave será apagada ao aplicar" if pendentes[chave] == ""
                   else "chave nova, será guardada ao aplicar")
        else:
            tem = "chave guardada" if self.ia.tem(chave) else "sem chave"
        escolhido = self.modelo.ia_modelos.get(chave, self.ia.modelo(chave))
        if chave == catalogo.PERSONALIZADO:
            return "%s, %s, %s" % (
                "endereço guardado" if self.modelo.ia_url_atual()
                else "sem endereço", tem,
                "modelo " + escolhido if escolhido else "sem modelo")
        return "%s, modelo %s" % (tem, escolhido or "automático")

    def _texto_item_ia(self, chave):
        if chave in self._ia_ligados:
            estado = "ativado, posição %d de %d" % (
                self._ia_ligados.index(chave) + 1, len(self._ia_ligados))
        else:
            estado = "desativado"
        return "%s, %s, %s" % (self._ia_nomes[chave], estado,
                               self._situacao_ia(chave))

    def _ia_preencher(self, manter=None):
        """Mostra os provedores da tarefa escolhida: os ativados primeiro,
        na ordem; `manter` é a chave que continua selecionada."""
        if manter is None:
            manter = self._ia_chave()
        self._ia_chaves, self._ia_ligados, self._ia_nomes = \
            self._chaves_da_tarefa_ia(self._tarefa_ia())
        self.lista_ia.Set([self._texto_item_ia(c) for c in self._ia_chaves])
        if self._ia_chaves:
            self.lista_ia.SetSelection(
                self._ia_chaves.index(manter)
                if manter in self._ia_chaves else 0)
        for b in (self.btn_ia_configurar, self.btn_ia_subir,
                  self.btn_ia_descer):
            b.Enable(bool(self._ia_chaves))

    def _ia_alternar(self):
        chave = self._ia_chave()
        if chave is None:
            return
        ligados = list(self._ia_ligados)
        if chave in ligados:
            ligados.remove(chave)
        else:
            ligados.append(chave)
        self.modelo.ia_definir_ordem(self._tarefa_ia(), ligados)
        self._ia_preencher(chave)
        self._ia_dizer("ativado, posição %d de %d" % (
            ligados.index(chave) + 1, len(ligados))
            if chave in ligados else "desativado")

    def _ia_mover(self, passo):
        chave = self._ia_chave()
        if chave is None:
            return
        if chave not in self._ia_ligados:
            self._ia_dizer("Ative o provedor para pôr na ordem.")
            return
        ligados = list(self._ia_ligados)
        i = ligados.index(chave)
        j = i + passo
        if not 0 <= j < len(ligados):
            self._ia_dizer("Não dá para mover mais nessa direção.")
            return
        ligados[i], ligados[j] = ligados[j], ligados[i]
        self.modelo.ia_definir_ordem(self._tarefa_ia(), ligados)
        self._ia_preencher(chave)
        self._ia_dizer("%s, posição %d de %d." % (
            self._ia_nomes[chave], j + 1, len(ligados)))

    def _ia_configurar(self):
        from aurora_social.nucleo.ia import externos
        chave = self._ia_chave()
        if chave is None:
            return
        if chave == externos.META:
            self._ia_dizer(
                "A Meta AI não tem o que configurar: usa a conversa dela na "
                "sua conta do WhatsApp conectada. Marque para ligar. "
                "Privacidade: cada arquivo vai para a Meta, e o pedido "
                "aparece na conversa com a Meta AI. Se ela pedir para "
                "aceitar os termos pelo celular, vale a ordem da lista.")
        elif externos.e_externo(chave):
            self._configurar_bot_ia(chave)
        else:
            self._configurar_provedor_ia(chave)

    def _configurar_bot_ia(self, chave):
        from aurora_social.nucleo.ia import externos
        campo = externos.OPCAO_DO_BOT[chave]
        opcao = next(o for o in config.OPCOES if o.chave == campo)
        dlg = wx.TextEntryDialog(
            self, opcao.descricao, OPCOES_DOS_BOTS_DE_IA[campo][0],
            self.modelo.valor(campo) or "")
        try:
            if dlg.ShowModal() == wx.ID_OK:
                self.modelo.definir(campo, dlg.GetValue().strip())
        finally:
            dlg.Destroy()
        self._ia_preencher(chave)
        self.lista_ia.SetFocus()

    def _configurar_provedor_ia(self, provedor):
        from aurora_social.nucleo.ia import catalogo
        personalizado = provedor == catalogo.PERSONALIZADO
        dlg = DialogoProvedorIA(self, provedor, self.ia, self.fala,
                                self.modelo.ia_modelos.get(
                                    provedor, self.ia.modelo(provedor)),
                                provedor in self.modelo.ia_chaves and
                                self.modelo.ia_chaves[provedor] == "",
                                self.modelo.ia_url_atual()
                                if personalizado else "")
        try:
            if dlg.ShowModal() == wx.ID_OK:
                if dlg.apagar:
                    self.modelo.ia_apagar_chave(provedor)
                else:
                    self.modelo.ia_definir_chave(provedor, dlg.chave)
                    if personalizado and dlg.url and not dlg.chave and \
                            not self.ia.tem(provedor) and \
                            provedor not in self.modelo.ia_chaves:
                        # servidor que nao pede chave (Ollama, LM Studio):
                        # o cofre guarda um texto sem valor, que o marca
                        # como ligado
                        from aurora_social.nucleo.ia.provedores import SEM_CHAVE
                        self.modelo.ia_definir_chave(provedor, SEM_CHAVE)
                self.modelo.ia_definir_modelo(provedor, dlg.modelo)
                if personalizado:
                    self.modelo.ia_definir_url(dlg.url)
        finally:
            dlg.Destroy()
        self._ia_preencher(provedor)
        self.lista_ia.SetFocus()

    def _depois_de_aplicar_ia(self):
        """Aplicado: as chaves digitadas ja estao guardadas; a lista le a
        situacao de novo."""
        try:
            self._ia_preencher()
        except (AttributeError, RuntimeError):
            pass         # a categoria foi trocada e a lista sumiu

    def _chaves_da_tarefa_ia(self, tarefa):
        """(chaves na ordem, chaves marcadas, nomes): os marcados primeiro,
        na ordem guardada, e depois os que faltam."""
        from aurora_social.nucleo.ia import catalogo, externos
        capazes = catalogo.provedores_da_tarefa(tarefa) + \
            externos.da_tarefa(tarefa)
        nomes = dict(capazes)
        ligados = [c for c in self.modelo.ia_ordem(tarefa) if c in nomes]
        chaves = ligados + [c for c, _ in capazes if c not in ligados]
        return chaves, ligados, nomes

    # ------------------------------------ privacidade das contas
    def _criar_privacidade_conta(self):
        """Escolhas de privacidade da conta (ficam no servico, nao no
        Aurora Social), lidas ao abrir a categoria. Com mais de uma conta, uma
        caixa escolhe qual; cada servico mostra os campos que tem."""
        from aurora_social.nucleo import privacidade_conta as pw
        p = self.painel
        contas = self.privacidade.contas()
        self.lay_painel.Add(wx.StaticText(
            p, label="Privacidade das contas (WhatsApp e Telegram)"), 0,
            wx.LEFT | wx.RIGHT | wx.TOP, 8)
        if not contas:
            self.lay_painel.Add(wx.StaticText(
                p, label="Conecte uma conta do WhatsApp ou do Telegram para "
                         "ver e mudar estas opções."), 0, wx.ALL, 8)
            return
        self._priv_contas = contas
        self._priv_conta = contas[0][0]
        if len(contas) > 1:
            self.lay_painel.Add(wx.StaticText(p, label="Conta:"), 0,
                                wx.LEFT | wx.RIGHT | wx.TOP, 8)
            sel = wx.Choice(p, choices=[r for _, r, _ in contas],
                            name="Conta")
            sel.SetSelection(0)
            sel.Bind(wx.EVT_CHOICE, lambda e, s=sel: self._trocar_conta_priv(
                self._priv_contas[s.GetSelection()][0]))
            self.lay_painel.Add(sel, 0, wx.ALL, 8)
        self._priv_caixas = {}
        for campo in pw.CAMPOS:
            rot = wx.StaticText(p, label=campo.rotulo + ":")
            c = wx.Choice(p, choices=[r for _, r in campo.opcoes],
                          name=campo.rotulo)
            c.Bind(wx.EVT_CHOICE, lambda e, k=campo.nome, c=c:
                   self.modelo.priv_definir(self._priv_conta, k,
                                            c.GetSelection()))
            self.lay_painel.Add(rot, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            self.lay_painel.Add(c, 0, wx.ALL, 8)
            self._priv_caixas[campo.nome] = (rot, c)
        self._priv_rot_status = wx.StaticText(
            p, label="Quem pode ver meu status (só leitura; para mudar, "
                     "use o celular):")
        self._priv_status = wx.TextCtrl(
            p, name="Quem pode ver meu status", style=wx.TE_READONLY,
            size=(300, -1))
        self.lay_painel.Add(self._priv_rot_status, 0,
                            wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.lay_painel.Add(self._priv_status, 0, wx.ALL, 8)
        self._trocar_conta_priv(self._priv_conta)

    def _trocar_conta_priv(self, conta_id):
        """Mostra nas caixas o que a conta tem. A leitura vai ao servico e
        pode demorar, entao roda fora da janela: enquanto isso as caixas
        ficam apagadas e a categoria abre e responde na hora."""
        self._priv_conta = conta_id
        cache = getattr(self, "_priv_cache", None)
        if cache is None:
            cache = self._priv_cache = {}
        self._priv_ficha = getattr(self, "_priv_ficha", 0) + 1
        ficha = self._priv_ficha
        if conta_id in cache:
            self._priv_aplicar(conta_id, cache[conta_id])
            return
        for rot, c in self._priv_caixas.values():
            c.Enable(False)
        self._priv_rot_status.Show(True)
        self._priv_status.Show(True)
        self._priv_status.SetValue("Lendo a privacidade da conta...")
        self.painel.Layout()

        def ler():
            try:
                lido = self.privacidade.ler(conta_id) or {}
            except Exception:
                lido = {}
            wx.CallAfter(self._priv_lido, ficha, conta_id, lido)
        threading.Thread(target=ler, daemon=True, name="privacidade").start()

    def _priv_lido(self, ficha, conta_id, lido):
        if not self or ficha != self._priv_ficha:
            return      # a janela fechou ou a pessoa trocou de conta
        self._priv_cache[conta_id] = lido
        self._priv_aplicar(conta_id, lido)
        if self.fala is not None:
            self.fala.falar("Privacidade da conta carregada.")

    def _priv_aplicar(self, conta_id, lido):
        from aurora_social.nucleo import privacidade_conta as pw
        valores = lido.get("valores")
        campos = {c.nome: c for c in pw.campos_do(lido.get("servico"))}
        for nome, (rot, caixa) in self._priv_caixas.items():
            visivel = nome in campos
            rot.Show(visivel)
            caixa.Show(visivel)
            if visivel:
                rot.SetLabel(campos[nome].rotulo + ":")
        tem_status = bool(lido.get("status"))
        self._priv_rot_status.Show(tem_status)
        self._priv_status.Show(tem_status)
        if pw.ilegivel(valores):
            for rot, c in self._priv_caixas.values():
                c.Enable(False)
            self._priv_rot_status.Show(True)
            self._priv_status.Show(True)
            self._priv_status.SetValue("Não consegui ler a privacidade desta "
                                       "conta agora.")
            self.painel.Layout()
            return
        self.modelo.priv_carregado[conta_id] = valores
        escolhido = self.modelo.priv_escolhido.get(conta_id, {})
        for nome, campo in campos.items():
            caixa = self._priv_caixas[nome][1]
            caixa.Enable(True)
            i = escolhido.get(nome, pw.indice(campo, valores.get(nome)))
            if i >= 0:
                caixa.SetSelection(i)
        self._priv_status.SetValue(lido.get("status") or "")
        self.painel.Layout()
        self.painel.FitInside()
        foco, self._priv_foco = getattr(self, "_priv_foco", None), None
        if foco in campos:
            self._priv_caixas[foco][1].SetFocus()

    # ------------------------------------------- codigo das trancadas
    def _criar_campos_codigo(self):
        """Campos do codigo secreto, logo depois da caixa (so na busca, onde
        a opcao aparece solta). Fora dela ficam na janela Conversas
        trancadas."""
        self.campos_codigo = criar_campos_do_codigo(
            self.painel, self.lay_painel, self.modelo)
        self._mostrar_campos_codigo()

    def _mostrar_campos_codigo(self):
        mostrar_campos_do_codigo(self.campos_codigo, self.modelo)
        self.painel.Layout()
        self.painel.FitInside()

    def _ao_digitar(self, opcao, c):
        self.modelo.definir(opcao.chave, c.GetValue().strip())
        self._sincronizar_pasta()

    def _escolher_pasta(self, opcao, c):
        dlg = wx.DirDialog(self, "Escolha a pasta dos arquivos salvos",
                           defaultPath=c.GetValue().strip())
        try:
            if dlg.ShowModal() == wx.ID_OK:
                c.SetValue(dlg.GetPath())
        finally:
            dlg.Destroy()
        c.SetFocus()

    def _sincronizar_pasta(self):
        """Guardar direto so faz sentido com uma pasta definida."""
        c = self.controles.get("salvar_direto")
        if c is not None:
            c.Enable(bool(self.modelo.valor("pasta_salvar")))

    def _ao_marcar(self, opcao, valor):
        self.modelo.definir(opcao.chave, valor)
        if valor:
            avisar_experimental(self, opcao)
        if opcao.chave == "trancadas_exigir_codigo":
            self._mostrar_campos_codigo()
        if opcao.chave == "navegador_lembrar_sites" and not valor:
            self._perguntar_apagar_sites()    # (na busca, fora do grupo)
        self._sincronizar_atualizacoes()

    def _sincronizar_atualizacoes(self):
        """A busca periodica depende do aviso de versao nova, e o intervalo so
        vale com ela marcada."""
        avisar = bool(self.modelo.valor("verificar_atualizacoes"))
        c = self.controles.get("atualizacoes_periodicas")
        if c is not None:
            c.Enable(avisar)
        c = self.controles.get("atualizacoes_intervalo")
        if c is not None:
            c.Enable(avisar and
                     bool(self.modelo.valor("atualizacoes_periodicas")))

    def _ao_focar(self, evento, opcao):
        evento.Skip()
        self._opcao_em_foco = opcao
        if self._espera is not None:
            self._espera.Stop()
        if self.fala is not None and self.modelo.valor("falar_descricoes"):
            self._espera = wx.CallLater(400, self.fala.falar,
                                        opcao.descricao)

    def _ao_tecla(self, evento):
        if (evento.GetKeyCode() == wx.WXK_F1 and self.fala is not None
                and self._opcao_em_foco is not None
                and self.FindFocus() in self.controles.values()):
            self.fala.falar(self._opcao_em_foco.descricao, interromper=True)
            return
        if evento.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER,
                                   wx.WXK_SPACE) and \
                not evento.HasModifiers() and \
                getattr(self, "lista_sons", None) is not None and \
                self.FindFocus() is self.lista_sons:
            self._sons_alternar()          # Enter ativa e desativa o evento
            return
        if evento.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER,
                                   wx.WXK_SPACE) and \
                not evento.HasModifiers() and \
                getattr(self, "lista_ia", None) is not None and \
                self.FindFocus() is self.lista_ia:
            self._ia_alternar()            # ativa e desativa o provedor
            return
        if (evento.GetKeyCode() == wx.WXK_DOWN and not evento.HasModifiers()
                and self.FindFocus() is self.busca):
            # Seta para baixo na busca leva ao primeiro resultado; sem
            # resultado, as categorias.
            alvo = next(iter(self.controles.values()), None) \
                if self.modelo.busca.strip() else None
            (alvo or self.lista).SetFocus()
            return
        evento.Skip()

    def _ao_escolher(self, opcao, valor):
        self.modelo.definir(opcao.chave, valor)
        if opcao.chave == "tom_de_chamada":
            tocar_tom_de_chamada(valor)     # ouve o que acabou de escolher
        if opcao.chave == "navegador_lembrar_sites" and not valor:
            self._perguntar_apagar_sites()
        if opcao.chave == "audio_passo_velocidade":
            # a lista de velocidades depende do passo: refaz as opcoes
            i = self._categoria_escolhida()
            if i >= 0:
                self._mostrar_opcoes(self.categorias[i])
                c = self.controles.get(opcao.chave)
                if c is not None:
                    c.SetFocus()

    def _criar_botao_levar_sites(self):
        """Botao da frase que deixa as senhas e os campos do navegador
        interno irem junto com a pasta de dados (copia portatil)."""
        b = wx.Button(self.painel, label="Levar senhas e campos do navegador "
                                         "comigo (frase)...")
        b.Bind(wx.EVT_BUTTON, lambda e: self._levar_sites())
        self.lay_painel.Add(b, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.controles["navegador_frase"] = b

    def _pedir_frase(self, texto, dona=None):
        dlg = wx.PasswordEntryDialog(dona or self, texto, "Configurações")
        try:
            r = dlg.ShowModal()
            return dlg.GetValue() if r == wx.ID_OK else None
        finally:
            dlg.Destroy()

    def _levar_sites(self, dona=None):
        """`dona`: a janela aberta por cima (a do grupo Navegador interno),
        que fica sendo a dona das perguntas."""
        import os
        from aurora_social import config as _config
        from aurora_social.nucleo import sites_navegador as sn
        arquivo = os.path.join(_config.pasta_dados(), "navegador_sites.json")
        st = sn.SitesDoNavegador(arquivo)
        try:
            if st.portatil_ligado():
                self._desligar_frase(st, dona)
            else:
                self._ligar_frase(st, sn, dona)
        finally:
            b = self.controles.get("navegador_frase")
            if dona is not None:
                b = getattr(dona, "botao_frase", None)
            if b is not None:
                b.SetFocus()

    def _ligar_frase(self, st, sn, dona=None):
        if wx.MessageBox(
                "Com a frase, as senhas e os campos que o navegador interno "
                "guardou passam a abrir também em outro computador, quando "
                "você levar a pasta de dados. Quem tiver o arquivo pode "
                "tentar adivinhar a frase, então use uma frase longa e que "
                "só você saiba. Antes, o Aurora Social deixa uma cópia do arquivo "
                "atual ao lado. Continuar?", "Configurações",
                wx.YES_NO | wx.ICON_QUESTION, dona or self) != wx.YES:
            return
        frase = self._pedir_frase("Crie a frase (pelo menos %d caracteres):"
                                  % sn.FRASE_MINIMA, dona)
        if frase is None:
            return
        motivo = sn.frase_valida(frase)
        if motivo:
            wx.MessageBox(motivo, "Configurações", wx.OK | wx.ICON_WARNING,
                          dona or self)
            return
        if self._pedir_frase("Digite a frase de novo para confirmar:",
                             dona) != frase:
            wx.MessageBox("As frases não são iguais. Nada foi mudado.",
                          "Configurações", wx.OK | wx.ICON_WARNING, dona or self)
            return
        convertidos, perdidos = st.ativar_portatil(frase)
        texto = ("Frase ligada. %d item(ns) guardado(s) agora abrem em outro "
                 "computador com a frase." % convertidos)
        if perdidos:
            texto += (" %d não abriam neste computador e foram descartados; "
                      "a cópia do arquivo antigo ficou ao lado."  % perdidos)
        wx.MessageBox(texto, "Configurações", wx.OK | wx.ICON_INFORMATION,
                      dona or self)
        if self.fala is not None:
            self.fala.falar("Frase ligada.", interromper=True)

    def _desligar_frase(self, st, dona=None):
        if wx.MessageBox(
                "Desligar a frase? As senhas e os campos voltam a abrir só "
                "neste computador.", "Configurações",
                wx.YES_NO | wx.ICON_QUESTION, dona or self) != wx.YES:
            return
        while st.bloqueado():
            frase = self._pedir_frase("Digite a frase atual:", dona)
            if frase is None:
                return
            if not st.desbloquear(frase):
                wx.MessageBox("A frase não confere.", "Configurações",
                              wx.OK | wx.ICON_WARNING, dona or self)
        convertidos, perdidos = st.desativar_portatil()
        texto = "Frase desligada. %d item(ns) voltaram a abrir só aqui." % convertidos
        if perdidos:
            texto += " %d não abriam e foram descartados." % perdidos
        wx.MessageBox(texto, "Configurações", wx.OK | wx.ICON_INFORMATION,
                      dona or self)
        if self.fala is not None:
            self.fala.falar("Frase desligada.", interromper=True)

    def _perguntar_apagar_sites(self, dona=None):
        """Ao desligar o que o navegador lembra: apagar o que ja foi guardado?"""
        import os
        from aurora_social import config as _config
        from aurora_social.nucleo import sites_navegador
        arquivo = os.path.join(_config.pasta_dados(), "navegador_sites.json")
        if not os.path.exists(arquivo):
            return
        if wx.MessageBox(
                "Apagar também tudo o que o navegador interno já guardou dos "
                "sites (exibição, campos preenchidos e senhas)? Isso não "
                "pode ser desfeito.", "Configurações",
                wx.YES_NO | wx.ICON_QUESTION, dona or self) == wx.YES:
            sites_navegador.SitesDoNavegador(arquivo).apagar_tudo()
            if self.fala is not None:
                self.fala.falar("Dados dos sites apagados.", interromper=True)

    # ------------------------------------------------------------ botoes
    def _aplicar(self):
        """False (e nada aplicado) se o codigo secreto esta errado."""
        erro = self.modelo.erro_codigo()
        if erro:
            if self.fala is not None:
                self.fala.falar(erro, interromper=True)
            else:
                wx.MessageBox(erro, "Configurações", wx.OK | wx.ICON_WARNING,
                              self)
            campos = getattr(self, "campos_codigo", {})
            alvo = campos.get("atual" if "atual" in erro else "novo")
            if alvo is not None:
                alvo[1].SetFocus()
            else:
                self._abrir_grupo("Privacidade", "Conversas trancadas",
                                  foco="codigo")
            return False
        self._confirmar_numeros()
        self.modelo.aplicar(self.aplicador)
        self._depois_de_aplicar_ia()
        return True

    def _confirmar_numeros(self):
        """O campo de numero do Windows so confirma o que foi digitado ao
        perder o foco: Enter (OK) direto no campo levava o valor de antes.
        Aqui o texto digitado vale."""
        tipo = getattr(wx, "SpinCtrl", None)
        for chave, c in getattr(self, "controles", {}).items():
            if tipo is None or not isinstance(c, tipo):
                continue
            texto = c.GetTextValue() if hasattr(c, "GetTextValue") else ""
            try:
                valor = int(str(texto).strip()) if str(texto).strip() \
                    else c.GetValue()
            except ValueError:
                valor = c.GetValue()
            self.modelo.definir(chave, valor)

    def _ao_ok(self, evento):
        if self._aplicar():
            self.EndModal(wx.ID_OK)


def criar_campos_do_codigo(janela, lay, modelo):
    """Os campos do codigo secreto das trancadas: o codigo atual (se ja
    existe) e o novo, duas vezes. Devolve {campo: (rotulo, controle,
    existe)}; use `mostrar_campos_do_codigo` para mostrar so o que cabe."""
    guardado = bool(modelo.cfg.get("codigo_trancadas"))
    campos = {}
    for campo, rotulo, existe in (
            ("atual", "Código atual", guardado),
            ("novo", "Novo código (4 a 12 números)", True),
            ("repita", "Repita o novo código", True)):
        rot = wx.StaticText(janela, label=rotulo + ":")
        ctrl = wx.TextCtrl(janela, name=rotulo, style=wx.TE_PASSWORD,
                           size=(240, -1))
        ctrl.SetValue(modelo.codigo[campo])
        ctrl.Bind(wx.EVT_TEXT, lambda e, k=campo, c=ctrl:
                  modelo.definir_codigo(k, c.GetValue()))
        lay.Add(rot, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        lay.Add(ctrl, 0, wx.ALL, 8)
        campos[campo] = (rot, ctrl, existe)
    return campos


def mostrar_campos_do_codigo(campos, modelo):
    marcada = bool(modelo.valor("trancadas_exigir_codigo"))
    for campo, (rot, ctrl, existe) in campos.items():
        # o atual aparece sempre que ha codigo (ele e pedido tambem para
        # desligar); os novos, so com a exigencia marcada
        visivel = existe if campo == "atual" else marcada
        rot.Show(visivel)
        ctrl.Show(visivel)


class DialogoGrupoOpcoes(wx.Dialog):
    """As opcoes de um grupo (caixas de marcar e caixas combinadas), numa
    janela propria. O que for mudado vale como pendente na janela de
    configuracoes: so entra ao apertar OK ou Aplicar la."""

    def __init__(self, pai, titulo, opcoes):
        super().__init__(pai, title=titulo, style=wx.DEFAULT_DIALOG_STYLE)
        self.pai = pai
        self._em_foco = None
        self.caixas = {}
        self.campos_codigo = {}
        self._opcoes_escolha = {}
        lay = wx.BoxSizer(wx.VERTICAL)
        for o in opcoes:
            if o.numero:
                lay.Add(wx.StaticText(self, label=o.rotulo + ":"), 0,
                        wx.LEFT | wx.RIGHT | wx.TOP, 8)
                c = wx.SpinCtrl(self, min=o.numero[0], max=o.numero[1],
                                initial=int(pai.modelo.valor(o.chave)),
                                name=o.rotulo)
                # o campo do Windows so confirma ao sair dele: o texto
                # digitado tambem vale
                c.Bind(wx.EVT_SPINCTRL, lambda e, o=o, c=c:
                       pai.modelo.definir(o.chave, c.GetValue()))
                c.Bind(wx.EVT_TEXT, lambda e, o=o, c=c:
                       pai.modelo.definir(o.chave, c.GetValue()))
                c.Bind(wx.EVT_SET_FOCUS,
                       lambda e, o=o: self._ao_focar(e, o))
                lay.Add(c, 0, wx.ALL, 8)
                self.caixas[o.chave] = c
                continue
            if o.escolhas:
                # o rotulo nasce logo antes da caixa combinada: e o texto
                # que o leitor de tela usa como nome dela
                lay.Add(wx.StaticText(self, label=o.rotulo + ":"), 0,
                        wx.LEFT | wx.RIGHT | wx.TOP, 8)
                escolhas = pai.modelo.escolhas(o)
                c = wx.Choice(self, choices=[r for _, r in escolhas],
                              name=o.rotulo)
                c.SetSelection(pai.modelo.indice_da_escolha(o))
                c.Bind(wx.EVT_CHOICE, lambda e, o=o, c=c:
                       self._ao_escolher(o, c))
                c.Bind(wx.EVT_SET_FOCUS,
                       lambda e, o=o: self._ao_focar(e, o))
                lay.Add(c, 0, wx.ALL, 8)
                self.caixas[o.chave] = c
                self._opcoes_escolha[o.chave] = o
                continue
            if o.texto:
                # rotulo antes do campo (ordem que o leitor de tela segue)
                lay.Add(wx.StaticText(self, label=o.rotulo + ":"), 0,
                        wx.LEFT | wx.RIGHT | wx.TOP, 8)
                c = wx.TextCtrl(self, value=str(pai.modelo.valor(o.chave)
                                                or ""),
                                name=o.rotulo, size=(420, -1))
                c.Bind(wx.EVT_TEXT, lambda e, o=o, c=c:
                       pai.modelo.definir(o.chave, c.GetValue().strip()))
                c.Bind(wx.EVT_SET_FOCUS,
                       lambda e, o=o: self._ao_focar(e, o))
                lay.Add(c, 0, wx.ALL, 8)
                self.caixas[o.chave] = c
                if o.pasta:
                    b = wx.Button(self, label="Escolher a pasta...")
                    b.Bind(wx.EVT_BUTTON, lambda e, o=o, c=c:
                           self._escolher_pasta(o, c))
                    lay.Add(b, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
                continue
            c = wx.CheckBox(self, label=o.rotulo, name=o.rotulo)
            c.SetValue(bool(pai.modelo.valor(o.chave)))
            c.Bind(wx.EVT_CHECKBOX, lambda e, o=o, c=c: self._ao_marcar(o, c))
            c.Bind(wx.EVT_SET_FOCUS, lambda e, o=o: self._ao_focar(e, o))
            lay.Add(c, 0, wx.ALL, 8)
            self.caixas[o.chave] = c
            if o.chave == "trancadas_exigir_codigo":
                self.campos_codigo = criar_campos_do_codigo(
                    self, lay, pai.modelo)
                self._mostrar_campos_codigo()
            if o.chave == "navegador_lembrar_sites":
                # logo depois da caixa a que ele se refere
                self.botao_frase = wx.Button(
                    self, label="Levar senhas e campos do navegador comigo "
                                "(frase)...")
                self.botao_frase.Bind(
                    wx.EVT_BUTTON, lambda e: pai._levar_sites(dona=self))
                lay.Add(self.botao_frase, 0,
                        wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.botao_aviso = None
        if titulo == "Conteúdo falado":
            # o que o aviso de mensagem nova diz e conteudo falado tambem
            self.botao_aviso = wx.Button(
                self, label="Aviso falado de mensagem nova")
            self.botao_aviso.Bind(
                wx.EVT_BUTTON,
                lambda e: pai._abrir_aviso_nova(dona=self))
            lay.Add(self.botao_aviso, 0, wx.ALL, 8)
        fechar = wx.Button(self, wx.ID_OK, "Fechar")
        fechar.SetDefault()
        lay.Add(fechar, 0, wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetEscapeId(wx.ID_OK)
        self.SetSizerAndFit(lay)
        self.Bind(wx.EVT_CHAR_HOOK, self._ao_tecla)
        self.CentreOnParent()

    def _escolher_pasta(self, opcao, campo):
        dlg = wx.DirDialog(self, "Escolha a pasta: " + opcao.rotulo,
                           defaultPath=campo.GetValue().strip())
        try:
            if dlg.ShowModal() == wx.ID_OK:
                campo.SetValue(dlg.GetPath())
        finally:
            dlg.Destroy()
        campo.SetFocus()

    def _ao_escolher(self, opcao, caixa):
        modelo = self.pai.modelo
        modelo.definir(opcao.chave, modelo.escolhas(opcao)[
            caixa.GetSelection()][0])
        # a lista de uma pode depender do valor de outra (a velocidade do
        # audio depende do passo): refaz as que mudaram
        for chave, o in self._opcoes_escolha.items():
            if chave == opcao.chave:
                continue
            c = self.caixas[chave]
            novas = [r for _, r in modelo.escolhas(o)]
            if [c.GetString(i) for i in range(c.GetCount())] != novas:
                c.Set(novas)
                c.SetSelection(modelo.indice_da_escolha(o))

    def _ao_marcar(self, opcao, caixa):
        self.pai.modelo.definir(opcao.chave, caixa.GetValue())
        if caixa.GetValue():
            avisar_experimental(self, opcao)
        if opcao.chave == "trancadas_exigir_codigo":
            self._mostrar_campos_codigo()
        if opcao.chave == "navegador_lembrar_sites" and \
                not caixa.GetValue():
            self.pai._perguntar_apagar_sites(self)

    def _mostrar_campos_codigo(self):
        mostrar_campos_do_codigo(self.campos_codigo, self.pai.modelo)
        self.Layout()
        self.Fit()

    def _ao_focar(self, evento, opcao):
        evento.Skip()
        self._em_foco = opcao
        pai = self.pai
        if pai._espera is not None:
            pai._espera.Stop()
        if pai.fala is not None and pai.modelo.valor("falar_descricoes"):
            pai._espera = wx.CallLater(400, pai.fala.falar, opcao.descricao)

    def _ao_tecla(self, evento):
        if evento.GetKeyCode() == wx.WXK_F1 and self.pai.fala is not None \
                and self._em_foco is not None:
            self.pai.fala.falar(self._em_foco.descricao, interromper=True)
            return
        evento.Skip()


class DialogoProvedorIA(wx.Dialog):
    """Chave e modelo de um provedor de IA, com Obter modelos e Testar. As
    mudancas so entram nas configuracoes ao apertar OK aqui e, depois, OK ou
    Aplicar nas configuracoes."""

    AUTOMATICO = "(Automático)"

    def __init__(self, pai, provedor, ia, fala, modelo_atual, apagar_antes,
                 url_atual=""):
        from aurora_social.nucleo.ia import catalogo
        prov = catalogo.PROVEDORES[provedor]
        super().__init__(pai, title="Configurar " + prov.nome,
                         style=wx.DEFAULT_DIALOG_STYLE)
        self.prov, self.ia, self.fala = prov, ia, fala
        self.personalizado = provedor == catalogo.PERSONALIZADO
        self.chave, self.apagar = "", bool(apagar_antes)
        self.modelo = ""
        self.url = url_atual
        lay = wx.BoxSizer(wx.VERTICAL)
        self.situacao = wx.StaticText(self, label="")
        lay.Add(self.situacao, 0, wx.ALL, 10)
        if self.personalizado:
            lay.Add(wx.StaticText(
                self, label="Endereço do provedor (o início da API, por "
                            "exemplo https://api.deepseek.com/v1; com "
                            "http:// só vale para este computador, como "
                            "http://localhost:11434/v1 do Ollama):"), 0,
                wx.LEFT | wx.RIGHT, 10)
            self.campo_url = wx.TextCtrl(self, size=(420, -1),
                                         value=url_atual, name="Endereço")
            lay.Add(self.campo_url, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.StaticText(
            self, label="Chave (vazio mantém a atual; ela fica cifrada "
                        "neste computador e não vai no backup)%s:" % (
                            ". Deixe vazio se o servidor não pede chave"
                            if self.personalizado else "")), 0,
            wx.LEFT | wx.RIGHT | wx.TOP if self.personalizado
            else wx.LEFT | wx.RIGHT, 10)
        self.campo = wx.TextCtrl(self, style=wx.TE_PASSWORD, size=(420, -1),
                                 name="Chave")
        self.campo.Bind(wx.EVT_TEXT, lambda e: self._atualizar())
        lay.Add(self.campo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        lay.Add(wx.StaticText(
            self, label="Modelo (obrigatório; use o nome que o serviço "
                        "usa, ou Obter modelos):" if self.personalizado
            else "Modelo:"), 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        self.combo = wx.ComboBox(
            self, choices=([] if self.personalizado else [self.AUTOMATICO])
            + ia.lista_de_modelos(provedor),
            style=wx.CB_DROPDOWN, size=(420, -1), name="Modelo")
        self.combo.SetValue(modelo_atual or (
            "" if self.personalizado else self.AUTOMATICO))
        lay.Add(self.combo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        if self.personalizado:
            lay.Add(wx.StaticText(
                self, label="Serve para descrever imagens e figurinhas, "
                            "vídeos (por quadros) e redigir textos. Não "
                            "transcreve voz."), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        else:
            lay.Add(wx.StaticText(
                self, label="Automático: " + ", depois ".join(
                    (prov.modelo,) + prov.alternativos)), 0,
                wx.LEFT | wx.RIGHT | wx.TOP, 10)
        linha = wx.WrapSizer(wx.HORIZONTAL)
        botoes = [("&Obter modelos", self._obter_modelos),
                  ("&Testar", self._testar),
                  ("&Apagar a chave", self._apagar)]
        if not self.personalizado:
            botoes += [
                ("&Onde conseguir a chave", lambda: ia.abrir(prov.url_chave)),
                ("Política de &privacidade",
                 lambda: ia.abrir(prov.url_privacidade))]
        for rotulo, funcao in botoes:
            b = wx.Button(self, label=rotulo)
            b.Bind(wx.EVT_BUTTON, lambda e, f=funcao: f())
            linha.Add(b, 0, wx.RIGHT | wx.TOP, 6)
        lay.Add(linha, 0, wx.ALL, 10)
        lay.Add(self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0,
                wx.ALL | wx.ALIGN_RIGHT, 10)
        self.SetSizerAndFit(lay)
        self.Bind(wx.EVT_BUTTON, self._ok, id=wx.ID_OK)
        self.CentreOnParent()
        self._atualizar()
        (self.campo_url if self.personalizado else self.campo).SetFocus()

    def _atualizar(self):
        if self.apagar and not self.campo.GetValue().strip():
            texto = "a chave guardada será apagada ao aplicar"
        elif self.campo.GetValue().strip():
            texto = "chave digitada, será guardada ao aplicar"
            self.apagar = False
        else:
            texto = ("chave guardada" if self.ia.tem(self.prov.chave)
                     else "sem chave")
        self.situacao.SetLabel("%s: %s" % (self.prov.nome, texto))

    def _modelo_do_combo(self):
        valor = self.combo.GetValue().strip()
        return "" if valor == self.AUTOMATICO else valor

    def _ok(self, evt):
        self.chave = self.campo.GetValue().strip()
        self.modelo = self._modelo_do_combo()
        if self.personalizado:
            from aurora_social.nucleo.ia.provedores import endereco_valido
            self.url = self.campo_url.GetValue().strip()
            if self.url and not endereco_valido(self.url):
                self._mostrar(
                    "Endereço", False,
                    "O endereço precisa começar com https:// (ou http:// "
                    "para este computador, como o Ollama) e não pode ter "
                    "usuário, senha nem parâmetros.")
                self.campo_url.SetFocus()
                return
            if self.url and not self.modelo:
                self._mostrar("Modelo", False, "Escolha o modelo do "
                              "provedor. Use Obter modelos ou digite o nome.")
                self.combo.SetFocus()
                return
        evt.Skip()

    def _apagar(self):
        self.apagar = True
        self.campo.ChangeValue("")
        self._atualizar()
        if self.fala is not None:
            self.fala.falar("A chave será apagada quando você aplicar.",
                            interromper=True)

    def _falar(self, texto):
        if self.fala is not None:
            self.fala.falar(texto, interromper=True)

    def _testar(self):
        self._falar("Testando a conexão...")
        chave, modelo = self.campo.GetValue(), self._modelo_do_combo()
        extra = (self.campo_url.GetValue(),) if self.personalizado else ()

        def trabalho():
            ok, texto = self.ia.testar(self.prov.chave, chave, modelo,
                                       *extra)
            wx.CallAfter(self._mostrar, "Testar", ok, texto)
        threading.Thread(target=trabalho, daemon=True,
                         name="testar-ia").start()

    def _obter_modelos(self):
        self._falar("Obtendo a lista de modelos...")
        chave = self.campo.GetValue()
        extra = (self.campo_url.GetValue(),) if self.personalizado else ()

        def trabalho():
            ok, resultado = self.ia.obter_modelos(self.prov.chave, chave,
                                                  *extra)
            wx.CallAfter(self._modelos_obtidos, ok, resultado)
        threading.Thread(target=trabalho, daemon=True,
                         name="obter-modelos").start()

    def _modelos_obtidos(self, ok, resultado):
        if not self:
            return
        if not ok:
            self._mostrar("Obter modelos", False, resultado)
            return
        atual = self.combo.GetValue()
        self.combo.Set(([] if self.personalizado else [self.AUTOMATICO])
                       + resultado)
        self.combo.SetValue(atual)
        self._falar("%d modelos encontrados. Abra a caixa e escolha um%s." % (
            len(resultado), "" if self.personalizado
            else ", ou deixe em automático"))
        self.combo.SetFocus()

    def _mostrar(self, titulo, ok, texto):
        if not self:
            return
        self._falar(texto)
        wx.MessageBox(texto, titulo, wx.OK | (
            wx.ICON_INFORMATION if ok else wx.ICON_WARNING), self)
