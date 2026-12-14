# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Encaminhar mensagens: o que enviar de cada uma e para onde. Sem wx.

O Aurora Social reenvia o conteudo (texto, ou o arquivo ja baixado com a legenda)
pelo envio normal de cada conta, entao vale entre conversas, contas e
servicos diferentes. Nao e o encaminhamento do proprio servico (sem o
aviso "Encaminhada").
"""
import os
from dataclasses import dataclass

from aurora_social.midia import armazem
from aurora_social.nucleo import modelos as m, publicar_status as ps


@dataclass
class Item:
    """Uma mensagem pronta para sair. tipo: "texto" (usa `texto`) ou
    "arquivo" (usa `caminho`, `tipo_midia` e `texto` como legenda).
    `nome_arquivo`: o nome original do arquivo, sem o codigo da mensagem que
    o armazem poe na frente (so faz sentido com tipo "arquivo")."""
    tipo: str
    texto: str = ""
    caminho: str = ""
    tipo_midia: str = ""
    nome_arquivo: str = ""
    origem: tuple = ()         # (conta_id, conversa_id, id) da mensagem original
    legenda_ia: str = ""       # descricao da IA, usada de legenda se nao ha outra
    caminho_audio: str = ""    # figurinha com som: o audio embutido, ja baixado
    segundos_audio: int = 0


MIDIAS = (m.FOTO, m.VIDEO, m.VOZ, m.AUDIO, m.DOCUMENTO, m.FIGURINHA)


LIMITE_LEGENDA_IA = 1000      # as legendas do WhatsApp e do Telegram vao a 1024


def legenda_da_ia(msg):
    """"Descrição: ..." feita pela IA para foto ou video, ou "". Voz, audio e
    figurinha nao levam legenda; PDF fica de fora (texto longo demais)."""
    if msg.tipo not in (m.FOTO, m.VIDEO):
        return ""
    ia = m.extras_de(msg)["ia"]
    texto = " ".join((ia.get("texto") or "").split())
    if not texto or ia.get("genero") not in ("imagem", "video"):
        return ""
    texto = "Descrição: " + texto
    if len(texto) > LIMITE_LEGENDA_IA:
        texto = texto[:LIMITE_LEGENDA_IA].rstrip() + "…"
    return texto


def tem_audio_embutido(msg):
    """Figurinha com som (o audio vem dentro dela)."""
    return msg.tipo == m.FIGURINHA and bool(msg.segundos)


def preparar(msg, caminho_da_midia, com_ia=False, caminho_do_audio=None):
    """Como `_preparar`, e anota de onde a mensagem veio (`origem`). `com_ia`:
    sem legenda, a descricao feita pela IA vai de legenda (`legenda_ia`).
    `caminho_do_audio(msg)`: o audio ja baixado de uma figurinha com som, ou
    None (a figurinha segue so com a imagem)."""
    item, motivo = _preparar(msg, caminho_da_midia)
    if item is not None:
        item.origem = (msg.conta_id, msg.conversa_id, msg.id)
        if caminho_do_audio is not None and tem_audio_embutido(msg):
            audio = caminho_do_audio(msg)
            if audio and os.path.isfile(audio):
                item.caminho_audio = audio
                item.segundos_audio = int(msg.segundos)
        if com_ia and item.tipo == "arquivo" and not item.texto:
            item.legenda_ia = legenda_da_ia(msg)
    return item, motivo


def _preparar(msg, caminho_da_midia):
    """(Item, "") ou (None, motivo): o que dizer da mensagem que nao da para
    encaminhar. `caminho_da_midia(msg)`: arquivo baixado, ou None."""
    if m.extras_de(msg)["apagada"]:
        return None, "mensagem apagada"
    if msg.tipo in MIDIAS:
        caminho = caminho_da_midia(msg)
        if not caminho or not os.path.isfile(caminho):
            return None, "%s ainda não baixado(a)" % m.NOMES_TIPOS[msg.tipo]
        return Item("arquivo", msg.texto if msg.tipo not in (
            m.VOZ, m.AUDIO, m.FIGURINHA) else "", caminho, msg.tipo,
            armazem.nome_para_copiar(msg, caminho)), ""
    texto = msg.texto or m.conteudo(msg, com_estado=False)
    if msg.tipo == m.AGUARDANDO or not texto:
        return None, "mensagem sem conteúdo"
    return Item("texto", texto), ""


STATUS_ID = "__meu_status__"     # destino especial: publicar como status
STATUS_TIPO = "status"


def eh_status(destino):
    return destino[1] == STATUS_ID


def para_status(item, servico):
    """"" se o item pode virar status (WhatsApp) ou historia (Telegram), ou o
    motivo de nao poder."""
    if item.tipo == "texto":
        if servico == "telegram":
            return "no Telegram a história precisa de foto ou vídeo"
        limite = ps.LIMITE_TEXTO.get(servico, 700)
        if len(item.texto) > limite:
            return "texto com mais de %d letras" % limite
        return ""
    if item.tipo_midia in (m.FOTO, m.VIDEO):
        limite = ps.LIMITE_TEXTO.get(servico, 700)
        if len(item.texto) > limite:
            return "legenda com mais de %d letras" % limite
        return ""
    if item.tipo_midia in (m.VOZ, m.AUDIO) and servico != "telegram":
        return ""
    return "só dá para publicar texto, foto, vídeo ou voz"


def destinos(conversas, contatos, conectada, trancadas=False, grupos=(),
             contas_status=()):
    """[(conta_id, conversa_id, nome, tipo)] para onde encaminhar, por nome:
    as conversas de contas conectadas (sem as trancadas, a menos que
    `trancadas`) e os contatos que ainda nao tem conversa. Antes de todos, o
    "Meu status" de cada conta de `contas_status` ([conta_id]; conversa_id
    STATUS_ID). As conversas de status de outras pessoas nao entram.

    conversas: [Conversa]; contatos: [(conta_id, id, nome, telefone)];
    conectada(conta_id) -> bool; grupos: [(conta_id, id, nome)] de que a
    conta participa e que ainda nao tem conversa guardada."""
    achados, vistos = [], set()
    for c in conversas:
        if not conectada(c.conta_id) or c.somente_leitura or (
                c.trancada and not trancadas) or c.tipo == STATUS_TIPO:
            continue
        achados.append((c.conta_id, c.id, c.nome, c.tipo))
        vistos.add((c.conta_id, c.id))
    for conta_id, id_, nome, telefone in contatos:
        if (conta_id, id_) in vistos or not conectada(conta_id):
            continue
        vistos.add((conta_id, id_))
        achados.append((conta_id, id_, nome or telefone or id_, "privada"))
    for conta_id, id_, nome in grupos:
        if (conta_id, id_) in vistos or not conectada(conta_id):
            continue
        vistos.add((conta_id, id_))
        achados.append((conta_id, id_, nome or id_, "grupo"))
    meu_status = [(cid, STATUS_ID, "Meu status", STATUS_TIPO)
                  for cid in contas_status if conectada(cid)]
    return meu_status + sorted(achados, key=lambda d: d[2].lower())


def ordenar(lista, ordem, data_de):
    """Os destinos em ordem alfabetica ou ("recentes") com a conversa mais
    recente primeiro; o "Meu status" fica sempre na frente. `data_de(destino)`
    -> data da ultima atividade, ou None."""
    from aurora_social.nucleo import nova_mensagem as nm
    status = [d for d in lista if eh_status(d)]
    resto = nm.ordenar([d for d in lista if not eh_status(d)], ordem,
                       data_de, nome_de=lambda d: d[2], id_de=lambda d: d)
    return status + resto


def filtrar(lista, busca):
    return [d for d in lista if m.casa_busca(d[2], busca)]


# O que a janela deixa escolher mostrar: valor e texto da caixa.
MODOS = (("tudo", "Conversas, contatos e grupos"),
         ("conversas", "Só conversas"),
         ("contatos", "Só contatos"),
         ("grupos", "Só grupos"))


def categorias(conversas, contatos, grupos=()):
    """{(conta_id, id): {"conversas", "contatos", "grupos"}} de cada destino:
    tem conversa, esta na agenda, e um grupo."""
    cat = {}
    for cid in {c.conta_id for c in conversas} | {t[0] for t in contatos} | \
            {g[0] for g in grupos}:
        cat[(cid, STATUS_ID)] = {"conversas"}
    for c in conversas:
        s = cat.setdefault((c.conta_id, c.id), set())
        s.add("conversas")
        if c.tipo == "grupo":
            s.add("grupos")
    for conta_id, id_, _nome, _tel in contatos:
        cat.setdefault((conta_id, id_), set()).add("contatos")
    for conta_id, id_, _nome in grupos:
        cat.setdefault((conta_id, id_), set()).add("grupos")
    return cat


def do_modo(lista, modo, cat):
    """Os destinos que cabem no modo ("tudo" deixa todos)."""
    if modo == "tudo":
        return list(lista)
    return [d for d in lista if modo in cat.get((d[0], d[1]), ())]
