# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fábio Scheffer Moraes
"""Conversas em threads: as respostas ficam agrupadas debaixo da mensagem que
abriu a conversa, como os e-mails agrupados do Gmail.

So muda o que a lista de mensagens mostra; nada e gravado. Uma resposta a uma
resposta entra na thread da primeira mensagem da cadeia. Resposta cuja
mensagem original nao esta na lista (ficou fora da janela carregada ou foi
limpa) continua aparecendo solta, como qualquer outra.
"""


def raiz_de(x, porid):
    """Id da mensagem que abre a thread de `x` (o proprio id de `x` se ela
    nao responde a nada que esteja na lista)."""
    visto = set()
    while x.resposta_a and x.resposta_a in porid and x.id not in visto:
        visto.add(x.id)
        x = porid[x.resposta_a]
    return x.id


def raizes(msgs):
    """{id da mensagem: id da raiz da thread dela}."""
    porid = {x.id: x for x in msgs}
    return {x.id: raiz_de(x, porid) for x in msgs}


def contar(msgs, mapa=None):
    """{id da raiz: quantas respostas tem}, so das raizes com resposta."""
    mapa = mapa if mapa is not None else raizes(msgs)
    contagem = {}
    for x in msgs:
        raiz = mapa[x.id]
        if raiz != x.id:
            contagem[raiz] = contagem.get(raiz, 0) + 1
    return contagem


def visiveis(msgs, aberta=None):
    """(mensagens a mostrar, {raiz: respostas}).

    Sem thread aberta: so as que nao sao respostas a uma mensagem da lista.
    Com a thread `aberta` (id da raiz): a raiz e tudo o que a segue. Se a
    raiz sumiu, volta a mostrar tudo como sem thread."""
    mapa = raizes(msgs)
    contagem = contar(msgs, mapa)
    if aberta is not None and aberta in mapa:
        return [x for x in msgs if mapa[x.id] == aberta], contagem
    return [x for x in msgs if mapa[x.id] == x.id], contagem


def rotulo(n):
    """O trecho que a linha da raiz ganha: '3 respostas, Enter abre'."""
    return "%d %s, Enter abre a thread" % (n, "resposta" if n == 1
                                          else "respostas")
