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

    Sem thread aberta: so as que nao sao respostas a uma mensagem da lista,
    pela hora da ULTIMA mensagem de cada thread (uma resposta nova leva a
    thread para o fim, perto de onde a leitura costuma estar). Com a thread
    `aberta` (id da raiz): a raiz e tudo o que a segue, por hora. Se a raiz
    sumiu, volta a mostrar tudo como sem thread."""
    mapa = raizes(msgs)
    contagem = contar(msgs, mapa)
    if aberta is not None and aberta in mapa:
        return [x for x in msgs if mapa[x.id] == aberta], contagem
    raizes_ = [x for x in msgs if mapa[x.id] == x.id]
    ultima = {}
    for x in msgs:
        r = mapa[x.id]
        ultima[r] = max(ultima.get(r, 0), x.data or 0)
    ordem = {x.id: i for i, x in enumerate(raizes_)}
    raizes_.sort(key=lambda x: (ultima[x.id], ordem[x.id]))
    return raizes_, contagem


def nao_lidas(todas, desde_id):
    """Ids das mensagens ainda nao lidas: as recebidas a partir de
    `desde_id` (a 1a nao lida) na lista `todas`."""
    if desde_id is None:
        return set()
    achou, ids = False, set()
    for x in todas:
        achou = achou or x.id == desde_id
        if achou and not x.minha:
            ids.add(x.id)
    return ids


def raiz_com_nao_lida(msgs, ids, aberta=None):
    """(raiz, id da 1a nao lida da thread) da primeira thread, na ordem da
    lista, que tem mensagem nao lida; (None, None) se nao ha. Com thread
    `aberta`, so olha ela."""
    if not ids:
        return None, None
    mapa = raizes(msgs)
    if aberta is not None and aberta in mapa:
        for x in msgs:
            if mapa[x.id] == aberta and x.id in ids:
                return aberta, x.id
        return None, None
    vistas, _ = visiveis(msgs)
    por_raiz = {}
    for x in msgs:
        if x.id in ids:
            por_raiz.setdefault(mapa[x.id], x.id)
    for x in vistas:
        if x.id in por_raiz:
            return x.id, por_raiz[x.id]
    return None, None


def contar_nao_lidas(msgs, ids, mapa=None):
    """{id da raiz: respostas nao lidas}, so das raizes que tem."""
    mapa = mapa if mapa is not None else raizes(msgs)
    contagem = {}
    for x in msgs:
        r = mapa[x.id]
        if r != x.id and x.id in ids:
            contagem[r] = contagem.get(r, 0) + 1
    return contagem


def rotulo(n, nao_lidas=0):
    """O trecho que a linha da raiz ganha: '3 respostas, 2 nao lidas, Enter
    abre a thread'."""
    texto = "%d %s" % (n, "resposta" if n == 1 else "respostas")
    if nao_lidas:
        texto += ", %d %s" % (nao_lidas, "não lida" if nao_lidas == 1
                              else "não lidas")
    return texto + ", Enter abre a thread"
