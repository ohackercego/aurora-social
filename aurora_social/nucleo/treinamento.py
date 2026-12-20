# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Modo de treinamento do teclado: o que cada combinacao de teclas faz no
Aurora Social, dito em palavras. Sem wx, para testar em qualquer sistema.

`descricao` devolve (texto, chave): o texto a falar e, se a combinacao e
atalho de uma funcao de menu, a chave dela (a janela diz se esta disponivel).
"""
from aurora_social.nucleo import atalhos as at
from aurora_social.nucleo import plataforma

CONVERSAS, MENSAGENS, CAIXA, OUTRO = "conversas", "mensagens", "caixa", "outro"
_SISTEMA = "Windows" if plataforma.WIN else "Linux"

# vale em qualquer controle
_GERAIS = {
    "Tab": "Vai para o próximo controle da janela",
    "Shift+Tab": "Volta ao controle anterior da janela",
    "Shift+F10": "Abre o menu de contexto do item em foco",
    "F10": "Abre o menu da janela",
    "Alt+F4": "Fecha a janela do %s; no treinamento nada é fechado" % _SISTEMA,
    "Alt+Tab": "Troca de programa no %s" % _SISTEMA,
}

_LISTAS = {
    "Up": "Vai para o item anterior da lista",
    "Down": "Vai para o próximo item da lista",
    "Home": "Vai para o primeiro item da lista",
    "End": "Vai para o último item da lista",
    "PgUp": "Sobe uma página na lista",
    "PgDn": "Desce uma página na lista",
}

_POR_CONTEXTO = {
    CONVERSAS: {
        "Enter": "Abre a conversa selecionada",
        "Delete": "Apaga a conversa selecionada, depois de perguntar",
        "Ctrl+Space": "Liga o modo de seleção e marca a conversa em foco; "
                      "com o modo ligado, Espaço marca ou desmarca",
        "Ctrl+A": "Com o modo de seleção ligado, marca todas as conversas",
    },
    MENSAGENS: {
        "Enter": "Mostra os detalhes da mensagem ou, no marcador de "
                 "mensagens novas, vai para elas",
        "Delete": "Apaga a mensagem selecionada, depois de perguntar",
        "Ctrl+Space": "Liga o modo de seleção e marca a mensagem em foco; "
                      "com o modo ligado, Espaço marca ou desmarca",
        "Ctrl+A": "Com o modo de seleção ligado, marca todas as mensagens",
    },
}

_EDICAO = ("Tecla de edição de texto: move o cursor, seleciona, apaga, "
           "copia, cola ou desfaz, como em qualquer campo do %s" % _SISTEMA)


def _nome_do_caractere(canon):
    """A letra, o numero ou o simbolo de uma tecla sem modificador."""
    tecla = at.partes(canon)[3]
    return at.NOMES_DAS_TECLAS.get(tecla, tecla)


def descricao(canon, registro, foco=OUTRO, enter_envia=True, editavel=False):
    """(texto, chave) do que a combinacao `canon` faz com o foco em `foco`
    (CONVERSAS, MENSAGENS, CAIXA ou OUTRO). `editavel`: o foco e um campo de
    texto em que se pode escrever."""
    if not canon:
        return "Esta tecla não faz nada no Aurora Social.", None
    ctrl, alt, shift, tecla = at.partes(canon)
    texto, chave = None, None
    dono = registro.dono(canon) if registro is not None else None
    if editavel and at.e_de_edicao(canon):
        texto = _EDICAO
    elif canon == "Enter" and foco == CAIXA:
        texto = ("Envia a mensagem" if enter_envia
                 else "Quebra a linha; só Control Enter envia")
    elif canon == "Enter" and foco in _POR_CONTEXTO:
        texto = _POR_CONTEXTO[foco]["Enter"]
    elif dono is not None:
        texto = "%s: %s" % (dono.categoria, dono.rotulo)
        chave = dono.chave
    elif canon in _POR_CONTEXTO.get(foco, {}):
        texto = _POR_CONTEXTO[foco][canon]
    elif canon in _GERAIS:
        texto = _GERAIS[canon]
    elif foco in (CONVERSAS, MENSAGENS) and canon in _LISTAS:
        texto = _LISTAS[canon]
    elif foco in (CONVERSAS, MENSAGENS) and not (ctrl or alt) and \
            len(tecla) == 1 and tecla.isalnum():
        texto = "Pula para o próximo item que começa com %s" % tecla
    elif foco == CAIXA and not (ctrl or alt) and len(tecla) == 1:
        texto = "Escreve %s na caixa de mensagem" % _nome_do_caractere(canon)
    elif canon in at._RESERVADAS:
        texto = at._RESERVADAS[canon]
    else:
        texto = "Esta combinação não faz nada no Aurora Social"
    return texto, chave
