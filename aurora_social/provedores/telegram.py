# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor do Telegram (Telethon), numa thread com o seu proprio asyncio.

Nada aqui toca na janela: os resultados saem como eventos. O registro nunca
grava texto de mensagens, telefones completos, codigos ou senhas.
"""
import asyncio
import base64
import json
import logging
import os
import platform
import re
import sys
import threading
import time

from aurora_social import NOME, VERSAO, config
from aurora_social.midia import armazem
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import mencoes as nucleo_mencoes
from aurora_social.nucleo import pastas as pastas_nucleo
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import localizacao, ponte_web_app, previa_links, robos
from aurora_social.nucleo.ia import catalogo
from aurora_social.provedores.base import (PEDIR_CODIGO, PEDIR_SENHA,
                                      PEDIR_TELEFONE, DownloadCancelado,
                                      ErroBloqueio, ErroMidia, ErroPerfil,
                                      ErroPrivacidade, Provedor)

log = logging.getLogger("aurora_social.telegram")

LIMITE_CONVERSAS = 300
# Download em partes de 512 KB, 8 ao mesmo tempo: nos testes foi de 0,6 para
# cerca de 10 MB/s (docs/resultados-experimentos.md)
PARTE_DOWNLOAD = 512 * 1024
DOWNLOADS_PARALELOS = 8


# ----------------------------------------------------- conversao (testavel)
def tipo_da_mensagem(msg):
    """Tipo comum (modelos) de uma mensagem do Telethon."""
    if getattr(msg, "voice", None):
        return m.VOZ
    if getattr(msg, "video_note", None) or getattr(msg, "gif", None) or \
            getattr(msg, "video", None):
        return m.VIDEO
    if getattr(msg, "sticker", None):
        return m.FIGURINHA
    if getattr(msg, "photo", None):
        return m.FOTO
    if getattr(msg, "audio", None):
        return m.AUDIO
    if getattr(msg, "document", None):
        return m.DOCUMENTO
    if getattr(msg, "media", None) and not getattr(msg, "web_preview", None):
        return m.OUTRO
    return m.TEXTO


def _e_ao_vivo(msg):
    return type(getattr(msg, "media", None)).__name__ == "MessageMediaGeoLive"


def acoes_de_localizacao(msg):
    """O botao de acompanhar uma localizacao em tempo real, com a posicao
    atual: o Telegram a move editando a mensagem."""
    if not _e_ao_vivo(msg):
        return []
    acao = {"tipo": localizacao.ACAO_VER, "rotulo": localizacao.ROTULO_VER}
    geo = getattr(msg, "geo", None)
    if hasattr(geo, "lat"):
        acao["lat"], acao["lon"] = geo.lat, geo.long
    else:
        acao["encerrada"] = True       # GeoPointEmpty: a pessoa parou
    data = getattr(msg, "date", None)
    editada = getattr(msg, "edit_date", None) or data
    if editada is not None:
        acao["quando"] = editada.timestamp()
    periodo = getattr(msg.media, "period", 0) or 0
    if data is not None and periodo and periodo < 0x7FFFFFFF:
        acao["ate"] = data.timestamp() + periodo
    return [acao]


def _texto_extra(msg):
    """Descricao curta de tipos ainda sem suporte (enquete, local...)."""
    poll = getattr(msg, "poll", None)
    if poll is not None:
        try:
            return "enquete: " + poll.poll.question.text
        except AttributeError:
            return "enquete"
    geo = getattr(msg, "geo", None)
    if geo:
        if _e_ao_vivo(msg):
            return localizacao.TITULO_AO_VIVO   # o resto fica no botao
        venue = getattr(msg, "venue", None)
        return localizacao.descrever(
            getattr(geo, "lat", 0.0), getattr(geo, "long", 0.0),
            getattr(venue, "title", ""), getattr(venue, "address", ""))
    contato = getattr(msg, "contact", None)
    if contato is not None:
        nome = " ".join(p for p in (getattr(contato, "first_name", ""),
                                    getattr(contato, "last_name", "")) if p)
        telefone = getattr(contato, "phone_number", "") or ""
        if telefone and not telefone.startswith("+"):
            telefone = "+" + telefone
        return ", ".join(p for p in (
            "contato: " + nome if nome else "contato", telefone) if p)
    return ""


# como o aplicativo do Telegram para computador: e a ponte que a janela imita
PLATAFORMA_WEB = "tdesktop"


def comandos_de_bot_info(infos, usuarios=None):
    """[(texto a enviar, descricao)] a partir dos BotInfo do Telegram. Com
    `usuarios` ({id: @usuario do robo}, em grupo), o texto leva o endereco do
    robo: "/start@robo", que e como o grupo sabe para qual robo vai."""
    comandos = []
    for info in infos:
        if info is None:
            continue
        robo = (usuarios or {}).get(info.user_id, "")
        for c in info.commands or []:
            comandos.append(("/%s%s" % (c.command, "@" + robo if robo else ""),
                             c.description or ""))
    return comandos


def _dados_salvos(info):
    """O que o Telegram guardou de um pagamento anterior, para preencher a
    janela de dados."""
    if info is None:
        return {}
    dados = {"nome": getattr(info, "name", "") or "",
             "telefone": getattr(info, "phone", "") or "",
             "email": getattr(info, "email", "") or ""}
    end = getattr(info, "shipping_address", None)
    if end is not None:
        dados.update(rua1=end.street_line1, rua2=end.street_line2,
                     cidade=end.city, estado=end.state,
                     pais=end.country_iso2, cep=end.post_code)
    return dados


def _info_de_pagamento(pede, valores):
    from telethon.tl import types as T

    def v(chave):
        return (valores.get(chave) or "").strip()
    endereco = None
    if pede.get("endereco"):
        endereco = T.PostAddress(
            street_line1=v("rua1"), street_line2=v("rua2"), city=v("cidade"),
            state=v("estado"), country_iso2=v("pais").upper(),
            post_code=v("cep"))
    return T.PaymentRequestedInfo(
        name=v("nome") or None, phone=v("telefone") or None,
        email=v("email") or None, shipping_address=endereco)


def _tema_do_app():
    from telethon.tl import types as T
    return T.DataJSON(json.dumps(ponte_web_app.TEMA))


def dados_do_robo(info, usuarios=None):
    """O menu e a politica de privacidade de um BotInfo, junto dos comandos
    (no formato de ProvedorBase.comandos_do_robo)."""
    botao = getattr(info, "menu_button", None)
    url = getattr(botao, "url", "") or ""
    return {"comandos": comandos_de_bot_info([info], usuarios),
            "menu": {"texto": getattr(botao, "text", "") or "Menu", "url": url}
            if url else None,
            "privacidade": getattr(info, "privacy_policy_url", "") or ""}


def acoes_do_robo(msg):
    """Os botoes de robo como acoes (ver interface.robos). O que o Aurora Social
    nao sabe tocar fica como robo_indisponivel, para a pessoa saber que existe.
    Os que so abrem um link continuam em `botoes` (extras_do_telegram). Um robo
    que esconde o teclado deixa so a marca robo_ocultar_teclado."""
    markup = getattr(msg, "reply_markup", None)
    if type(markup).__name__ == "ReplyKeyboardHide":
        return [{"tipo": "robo_ocultar_teclado"}]
    teclado = type(markup).__name__ == "ReplyKeyboardMarkup"
    robo = str(getattr(msg, "sender_id", "") or "")
    acoes = []
    for linha in getattr(markup, "rows", None) or []:
        for b in getattr(linha, "buttons", None) or []:
            texto = getattr(b, "text", "") or "Botão"
            tipo = getattr(b, "type", None) or b
            nome = type(tipo).__name__
            for prefixo in ("InlineButtonType", "ButtonType",
                            "KeyboardButton"):
                nome = nome.replace(prefixo, "")
            if nome == "Url":
                continue
            if teclado and nome in ("", "Default"):
                acoes.append({"tipo": "robo_texto", "rotulo": texto})
            elif nome == "Callback" and getattr(tipo, "data", None):
                acoes.append({
                    "tipo": "robo_callback", "rotulo": texto,
                    "dados": base64.b64encode(bytes(tipo.data)).decode(),
                    "pede_senha": bool(getattr(tipo, "requires_password",
                                               False))})
            elif nome == "Copy":
                acoes.append({"tipo": "robo_copiar", "rotulo": texto,
                              "texto": getattr(tipo, "copy_text", "") or ""})
            elif nome in ("WebView", "SimpleWebView"):
                acoes.append({"tipo": "robo_web", "rotulo": texto + " (abre "
                              "no navegador)",
                              "url": getattr(tipo, "url", "") or "",
                              "robo": robo})
            elif nome == "Game":
                acoes.append({"tipo": "robo_jogo", "rotulo": texto})
            elif nome == "Buy":
                acoes.append({"tipo": "robo_compra", "rotulo": texto})
            elif nome == "SwitchInline":
                acoes.append({"tipo": "robo_inline", "rotulo": texto, "robo": robo,
                              "consulta": getattr(tipo, "query", "") or "",
                              "mesma": bool(getattr(tipo, "same_peer", False))})
            elif nome == "UrlAuth":
                acoes.append({"tipo": "robo_login", "rotulo": texto,
                              "url": getattr(tipo, "url", "") or "",
                              "botao": getattr(tipo, "button_id", 0) or 0})
            elif nome == "UserProfile":
                acoes.append({"tipo": "robo_perfil", "rotulo": texto,
                              "usuario_id": str(getattr(tipo, "user_id", ""))})
            elif nome == "RequestPhone":
                acoes.append({"tipo": "robo_telefone", "rotulo": texto})
            elif nome == "RequestGeoLocation":
                acoes.append({"tipo": "robo_local", "rotulo": texto})
            elif nome == "RequestPoll":
                acoes.append({"tipo": "robo_enquete", "rotulo": texto})
            elif nome == "RequestPeer":
                acoes.append({
                    "tipo": "robo_escolher", "rotulo": texto,
                    "botao": getattr(tipo, "button_id", 0) or 0,
                    "peer": {"RequestPeerTypeChat": "grupo",
                             "RequestPeerTypeBroadcast": "canal"}.get(
                        type(getattr(tipo, "peer_type", None)).__name__,
                        "privada")})
            elif nome == "Disabled":
                acoes.append({"tipo": "robo_indisponivel",
                              "rotulo": texto + " (desativado)"})
            else:
                acoes.append({"tipo": "robo_indisponivel", "rotulo": texto +
                              " (só no aplicativo oficial)"})
    return acoes


def somente_leitura_do_telegram(ent):
    """A conta nao pode escrever neste chat? Canal em que nao posta, grupo
    que so administradores usam, grupo de que saiu ou que foi desativado."""
    if ent is None:
        return False
    nome = type(ent).__name__
    if nome in ("ChatForbidden", "ChannelForbidden") or \
            getattr(ent, "left", False) or getattr(ent, "deactivated", False):
        return True
    direitos = getattr(ent, "admin_rights", None)
    admin = bool(getattr(ent, "creator", False) or direitos)
    if getattr(ent, "broadcast", False):
        return not (getattr(ent, "creator", False) or (
            direitos is not None and getattr(direitos, "post_messages",
                                             False)))
    for campo in ("banned_rights", "default_banned_rights"):
        r = getattr(ent, campo, None)
        if r is not None and getattr(r, "send_messages", False):
            return not admin or campo == "banned_rights" and not (
                getattr(ent, "creator", False))
    return False


SISTEMA_DA_CONTA = ("Linux" if sys.platform.startswith("linux")
                    else "Windows" if sys.platform == "win32"
                    else platform.system() or "Desktop")


def nome_de(entidade):
    """Nome para exibir de um usuario, grupo ou canal."""
    if entidade is None:
        return ""
    titulo = getattr(entidade, "title", None)
    if titulo:
        return titulo
    partes = [getattr(entidade, "first_name", "") or "",
              getattr(entidade, "last_name", "") or ""]
    nome = " ".join(p for p in partes if p).strip()
    if nome:
        return nome
    usuario = getattr(entidade, "username", "")
    return "@" + usuario if usuario else ""


LIMITE_BUSCAS_POR_VEZ = 10     # @usuarios novos resolvidos a cada lote


def _trecho(texto, offset, tamanho):
    """O Telegram conta posicoes em unidades UTF-16."""
    dados = texto.encode("utf-16-le")
    return dados[offset * 2:(offset + tamanho) * 2].decode("utf-16-le",
                                                           "ignore")


def _endereco(texto):
    return texto if texto.lower().startswith(("http://", "https://")) \
        else "https://" + texto


def _url_do_botao(botao):
    """Endereco de um botao que abre um link; '' para os outros (voto,
    callback, compra...). Vale para o formato novo do Telethon (o tipo do
    botao carrega o endereco) e para o antigo (KeyboardButtonUrl)."""
    tipo = getattr(botao, "type", None)
    if type(tipo).__name__ == "InlineButtonTypeUrl":
        return getattr(tipo, "url", "") or ""
    if type(botao).__name__ == "KeyboardButtonUrl":
        return getattr(botao, "url", "") or ""
    return ""


RE_CONVITE_TELEGRAM = re.compile(
    r"(?:t(?:elegram)?\.me/(?:\+|joinchat/)|tg://join\?invite=)"
    r"([A-Za-z0-9_-]{10,})", re.I)
RE_PUBLICO_TELEGRAM = re.compile(
    r"(?:^|[/@])(?:https?://)?(?:t|telegram)\.me/([A-Za-z][A-Za-z0-9_]{3,31})"
    r"/?(?:\?.*)?$", re.I)
RESERVADOS_TELEGRAM = {"joinchat", "addstickers", "addemoji", "share",
                       "proxy", "socks", "login", "setlanguage", "addtheme",
                       "bg", "boost", "iv", "invoice", "contact", "c", "s",
                       "m", "giftcode", "confirmphone"}


def motivo_do_convite(erro):
    """O que dizer quando a consulta de um convite ou de um t.me/nome falha:
    so o que o Telegram diz expirado ou cancelado e "expirou"; o resto tem a
    sua propria frase (antes tudo virava "o convite não vale mais", e um
    erro de rede ou uma espera do Telegram parecia um link morto)."""
    nome = type(erro).__name__
    if nome == "InviteHashExpiredError":
        return "O convite expirou. Peça um link novo a quem o enviou."
    if nome in ("InviteHashInvalidError", "InviteHashEmptyError"):
        return "O link de convite não é válido ou foi cancelado."
    if nome in ("UsernameNotOccupiedError", "UsernameInvalidError",
                "ValueError"):
        return ("Esse nome não existe no Telegram: o grupo, canal ou robô "
                "pode ter sido apagado ou trocado de nome.")
    if nome in ("ChannelPrivateError", "ChatForbiddenError"):
        return ("Este grupo ou canal é privado ou você foi removido dele. "
                "Só entra com um link de convite.")
    if nome == "FloodWaitError":
        segundos = getattr(erro, "seconds", 0)
        return ("O Telegram pediu para esperar%s antes de consultar de "
                "novo." % (" %d segundos" % segundos if segundos else ""))
    if nome in ("TimeoutError", "ConnectionError", "RPCError",
                "ServerError", "RuntimeError"):
        return "O Telegram não respondeu agora. Tente de novo em instantes."
    return "Não consegui consultar o convite (%s)." % nome


def entradas_do_telegram(links):
    """Botoes "Entrar" para os links de convite (t.me/+codigo, joinchat) e
    de grupos e canais publicos (t.me/nome). Tipo "entrar" nas acoes."""
    entradas, vistos = [], set()
    for url, _texto in links:
        achou = RE_CONVITE_TELEGRAM.search(url)
        if achou and achou.group(1) not in vistos:
            vistos.add(achou.group(1))
            entradas.append({"tipo": "entrar", "modo": "convite",
                             "codigo": achou.group(1),
                             "rotulo": "Entrar no grupo ou canal (convite)"})
            continue
        publico = RE_PUBLICO_TELEGRAM.search(url)
        if publico and publico.group(1).lower() not in RESERVADOS_TELEGRAM \
                and "usuario:" + publico.group(1).lower() not in vistos:
            vistos.add("usuario:" + publico.group(1).lower())
            entradas.append({"tipo": "entrar", "modo": "publico",
                             "usuario": publico.group(1),
                             "rotulo": "Abrir ou entrar em @%s" %
                             publico.group(1)})
    return entradas


# Cada pessoa (ou canal) com historias vira uma "conversa" de tipo status,
# `status:<id>`, com as historias como mensagens (id = id da historia)
PREFIXO_STATUS = "status:"

# Grupo com topicos (forum): o grupo e uma conversa da lista e cada topico e
# uma conversa `<grupo>#<topico>` ("Grupo › Tópico"), que a janela esconde da
# lista e abre quando a pessoa escolhe o topico. O Geral e sempre o numero 1.
SEPARADOR_TOPICO = "#"
TOPICO_GERAL = 1


def id_do_topico(chat_id, topico):
    return "%s%s%d" % (chat_id, SEPARADOR_TOPICO, int(topico))


def separar_topico(conversa_id):
    """(id do chat, topico) de uma conversa; topico 0 = conversa comum."""
    chat, sep, topico = str(conversa_id).partition(SEPARADOR_TOPICO)
    if sep and topico.isdigit():
        return chat, int(topico)
    return str(conversa_id), 0


def topico_da_mensagem(msg):
    """Topico de uma mensagem de grupo com topicos: o do cabecalho de
    resposta ou, sem ele, o Geral."""
    resp = getattr(msg, "reply_to", None)
    if resp is None or not getattr(resp, "forum_topic", False):
        return TOPICO_GERAL
    return int(getattr(resp, "reply_to_top_id", 0) or
               getattr(resp, "reply_to_msg_id", 0) or TOPICO_GERAL)


def nome_do_topico(grupo, titulo):
    return "%s › %s" % (grupo, titulo or "Tópico")
ATUALIZAR_HISTORIAS_A_CADA = 10      # segundos, entre duas buscas


def tipo_de_historia(media):
    """foto, video, audio ou documento de uma historia (ou outro)."""
    nome = type(media).__name__
    if nome == "MessageMediaPhoto":
        return m.FOTO
    doc = getattr(media, "document", None)
    if nome == "MessageMediaDocument" and doc is not None:
        for a in getattr(doc, "attributes", None) or []:
            ntipo = type(a).__name__
            if ntipo == "DocumentAttributeVideo":
                return m.VIDEO
            if ntipo == "DocumentAttributeAudio":
                return m.AUDIO
        return m.DOCUMENTO
    return m.OUTRO


def dados_da_midia_de_historia(media):
    """(segundos, nome do arquivo, tamanho, mime) da midia da historia."""
    segundos, nome, tamanho, mime = 0, "", 0, ""
    doc = getattr(media, "document", None)
    if doc is not None:
        tamanho = int(getattr(doc, "size", 0) or 0)
        mime = getattr(doc, "mime_type", "") or ""
        for a in getattr(doc, "attributes", None) or []:
            segundos = int(getattr(a, "duration", 0) or segundos)
            nome = getattr(a, "file_name", "") or nome
    foto = getattr(media, "photo", None)
    if foto is not None:
        mime = "image/jpeg"
        tamanhos = [getattr(t, "size", 0) or 0
                    for t in getattr(foto, "sizes", None) or []]
        tamanho = int(max(tamanhos)) if tamanhos else 0
    return segundos, nome, tamanho, mime


def mensagem_de_historia(conta_id, sid, item, nome, pid):
    """Mensagem para uma historia (StoryItem)."""
    media = getattr(item, "media", None)
    segundos, arquivo, tamanho, _ = dados_da_midia_de_historia(media)
    data = getattr(item, "date", None)
    return m.Mensagem(
        conta_id=conta_id, conversa_id=sid, id=str(item.id), autor=nome,
        minha=bool(getattr(item, "out", False)),
        data=data.timestamp() if data is not None else time.time(),
        tipo=tipo_de_historia(media), texto=getattr(item, "caption", "") or "",
        segundos=segundos, nome_arquivo=arquivo, tamanho=tamanho,
        remetente=str(pid))


def previa_do_telegram(msg):
    """A previa de link que o Telegram montou para a mensagem (titulo,
    descricao e nome do site); {} se nao ha."""
    pagina = getattr(msg, "web_preview", None)
    if pagina is None:
        return {}
    return m.previa_de_link(getattr(pagina, "url", "") or "",
                            getattr(pagina, "title", "") or "",
                            getattr(pagina, "description", "") or "",
                            getattr(pagina, "site_name", "") or "")


def extras_do_telegram(msg):
    """(links, botoes, mencoes) de uma mensagem do Telethon.

    links: [(endereco, texto visivel)], incluindo os escondidos atras de um
    texto; botoes: so os que abrem um endereco; mencoes: @usuario (a
    resolucao do nome e do id e feita depois) e mencoes por id."""
    texto = getattr(msg, "message", "") or ""
    links, mencoes = [], []
    vistos = set()
    for ent in getattr(msg, "entities", None) or []:
        nome = type(ent).__name__
        visivel = _trecho(texto, getattr(ent, "offset", 0),
                          getattr(ent, "length", 0))
        if nome == "MessageEntityTextUrl" and getattr(ent, "url", ""):
            url = ent.url
            if url not in vistos:
                vistos.add(url)
                links.append((url, visivel or url))
        elif nome == "MessageEntityUrl" and visivel:
            url = _endereco(visivel)
            if url not in vistos:
                vistos.add(url)
                links.append((url, visivel))
        elif nome == "MessageEntityMention" and visivel.startswith("@"):
            nova = {"usuario": visivel[1:]}
            if nova not in mencoes:
                mencoes.append(nova)
        elif nome == "MessageEntityMentionName":
            nova = {"id": str(ent.user_id), "nome": visivel}
            if nova not in mencoes:
                mencoes.append(nova)
    contato = getattr(msg, "contact", None)
    if contato is not None:
        nome_c = " ".join(p for p in (getattr(contato, "first_name", ""),
                                      getattr(contato, "last_name", "")) if p)
        telefone = getattr(contato, "phone_number", "") or ""
        if telefone and not telefone.startswith("+"):
            telefone = "+" + telefone
        id_c = getattr(contato, "user_id", 0) or 0
        if nome_c or telefone:
            mencoes.append({"nome": nome_c, "telefone": telefone,
                            "id": str(id_c) if id_c else ""})
    botoes = []
    markup = getattr(msg, "reply_markup", None)
    for linha in getattr(markup, "rows", None) or []:
        for b in getattr(linha, "buttons", None) or []:
            url = _url_do_botao(b)
            if url:
                botoes.append((getattr(b, "text", "") or url, url))
    return links, botoes, mencoes


def prazo_da_mensagem(msg):
    """Segundos das mensagens temporarias (ttl_period) de uma mensagem; 0 se
    nao ha."""
    try:
        return int(getattr(msg, "ttl_period", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _texto_de(x):
    """O texto de um campo que pode ser str ou TextWithEntities."""
    return str(getattr(x, "text", x) or "")


def aplicar_resultados(enq, results):
    """Poe em `enq` (dict da enquete) as contagens e as opcoes em que eu votei,
    a partir dos PollResults do Telegram. Sem os numeros (o Telegram esconde
    ate a pessoa votar), so o total, se vier."""
    if results is None:
        return enq
    lista = getattr(results, "results", None) or []
    if lista:
        por_opcao = {bytes(r.option).hex(): r for r in lista}
        enq["contagem"] = [int(getattr(por_opcao.get(i), "voters", 0) or 0)
                           for i in enq["ids"]]
        enq["meus"] = [n for n, i in enumerate(enq["ids"])
                       if getattr(por_opcao.get(i), "chosen", False)]
    elif getattr(results, "results", None) is not None:
        enq["meus"] = []
    total = getattr(results, "total_voters", None)
    if total is not None:
        enq["total"] = int(total)
    return enq


def enquete_do_telegram(msg):
    """Dados da enquete de uma mensagem do Telethon ({} se nao e enquete)."""
    media = getattr(msg, "poll", None)
    poll = getattr(media, "poll", None)
    if poll is None:
        return {}
    respostas = list(getattr(poll, "answers", None) or [])
    if not respostas:
        return {}
    enq = {"pergunta": _texto_de(poll.question),
           "opcoes": [_texto_de(a.text) for a in respostas],
           "ids": [bytes(a.option).hex() for a in respostas],
           "maximo": len(respostas) if getattr(poll, "multiple_choice",
                                               False) else 1,
           "encerrada": bool(getattr(poll, "closed", False)),
           "anonima": not bool(getattr(poll, "public_voters", False)),
           "poll_id": str(getattr(poll, "id", "") or "")}
    return aplicar_resultados(enq, getattr(media, "results", None))


def aviso_de_membros(msg):
    """Frase do aviso de que alguem entrou ou saiu do grupo; "" para os demais
    avisos de servico."""
    acao = getattr(msg, "action", None)
    tipo = type(acao).__name__
    if tipo not in ("MessageActionChatJoinedByLink",
                    "MessageActionChatJoinedByRequest",
                    "MessageActionChatAddUser", "MessageActionChatDeleteUser"):
        return ""
    quem = "Você" if getattr(msg, "out", False) else \
        nome_de(getattr(msg, "sender", None)) or "Alguém"
    if tipo == "MessageActionChatJoinedByLink":
        return "%s entrou no grupo por um convite." % quem
    if tipo == "MessageActionChatJoinedByRequest":
        return "%s entrou no grupo com o pedido aprovado." % quem
    remetente = getattr(msg, "sender_id", None)
    envolvidos = getattr(acao, "users", None) or \
        [getattr(acao, "user_id", None)]
    if all(x == remetente for x in envolvidos):
        return "%s %s do grupo." % (quem, "saiu") \
            if tipo == "MessageActionChatDeleteUser" else \
            "%s entrou no grupo." % quem
    nomes = [nome_de(x) for x in getattr(msg, "action_entities", None) or ()
             if x is not None and getattr(x, "id", None) != remetente]
    outros = ", ".join(n for n in nomes if n) or "um participante"
    if tipo == "MessageActionChatDeleteUser":
        return "%s removeu %s do grupo." % (quem, outros)
    return "%s adicionou %s ao grupo." % (quem, outros)


def converter(msg, conta_id, conversa_id, lidas_ate=0, nome_padrao=""):
    """Mensagem do Telethon -> modelos.Mensagem (None para os avisos de servico
    que nao sao de entrada ou saida de membros)."""
    if getattr(msg, "action", None) is not None:
        aviso = aviso_de_membros(msg)
        if not aviso:
            return None
        data = getattr(msg, "date", None)
        return m.Mensagem(
            conta_id=conta_id, conversa_id=str(conversa_id), id=str(msg.id),
            autor="", data=data.timestamp() if data is not None else time.time(),
            tipo=m.AVISO_MEMBROS, texto=aviso)
    tipo = tipo_da_mensagem(msg)
    texto = getattr(msg, "message", "") or ""
    if tipo == m.OUTRO:
        texto = _texto_extra(msg) or texto
    arq = getattr(msg, "file", None) if tipo not in (m.TEXTO, m.OUTRO) \
        else None
    segundos = int(round(getattr(arq, "duration", 0) or 0)) if arq else 0
    nome_arquivo = (getattr(arq, "name", "") or "") if arq else ""
    tamanho = (getattr(arq, "size", 0) or 0) if arq else 0
    minha = bool(getattr(msg, "out", False))
    if minha:
        autor = ""
    else:
        autor = nome_de(getattr(msg, "sender", None)) or \
            (getattr(msg, "post_author", "") or "") or nome_padrao
    estado = ""
    if minha:
        estado = m.LIDA if lidas_ate and msg.id <= lidas_ate else m.ENVIADA
    resposta = getattr(msg, "reply_to", None)
    resposta_a = getattr(resposta, "reply_to_msg_id", None) if resposta \
        else None
    data = getattr(msg, "date", None)
    nova = m.Mensagem(
        conta_id=conta_id, conversa_id=str(conversa_id), id=str(msg.id),
        autor=autor, minha=minha,
        data=data.timestamp() if data is not None else time.time(),
        tipo=tipo, texto=texto, segundos=segundos,
        nome_arquivo=nome_arquivo, tamanho=tamanho, estado=estado,
        resposta_a=str(resposta_a) if resposta_a else "")
    nova.expira = m.expira_em(nova.data, prazo_da_mensagem(msg))
    respostas = getattr(msg, "replies", None)
    comentavel = respostas is not None and \
        getattr(respostas, "comments", False) is True
    links, botoes, mencoes = extras_do_telegram(msg)
    m.guardar_extras(nova, links, botoes, mencoes,
                     acoes=entradas_do_telegram(links) + (
                         [] if minha else acoes_do_robo(msg)) +
                     acoes_de_localizacao(msg),
                     previa=previa_do_telegram(msg))
    enquete = enquete_do_telegram(msg)
    if enquete:
        m.atualizar_extras(nova, enquete=enquete)
    if getattr(msg, "fwd_from", None) is not None:
        m.atualizar_extras(nova, encaminhada=True)
    if comentavel:
        # post de canal com comentarios (o canal tem grupo de discussao)
        m.atualizar_extras(nova, comentavel=True, comentarios=int(
            getattr(respostas, "replies", 0) or 0))
    if getattr(msg, "pinned", False) is True:
        m.atualizar_extras(nova, fixada=True)
    # o Telegram marca as mensagens que citam esta conta (@ ou nome)
    if not minha and getattr(msg, "mentioned", False) is True:
        m.atualizar_extras(nova, citou_voce=True)
    # voz ou audio que o Telegram diz ja ter sido tocado (em outro aparelho)
    if not minha and tipo in (m.VOZ, m.AUDIO) and \
            getattr(msg, "media_unread", None) is False:
        m.atualizar_extras(nova, ouvida=True)
    return nova


# --------------------------------------------------------- privacidade
_COM_EXCECOES = ("PrivacyValueAllowUsers", "PrivacyValueDisallowUsers",
                 "PrivacyValueAllowChatParticipants",
                 "PrivacyValueDisallowChatParticipants",
                 "PrivacyValueAllowPremium", "PrivacyValueAllowBots",
                 "PrivacyValueDisallowBots")


def valor_das_regras(regras):
    """all, contacts ou none, conforme as regras de privacidade do Telegram;
    None quando ha excecoes por pessoa ou grupo (so o aplicativo as edita)
    ou o valor e desconhecido."""
    nomes = [type(r).__name__ for r in regras or ()]
    if any(n in _COM_EXCECOES for n in nomes):
        return None
    if "PrivacyValueAllowAll" in nomes:
        return "all"
    if "PrivacyValueAllowContacts" in nomes:
        return "contacts"
    if "PrivacyValueDisallowAll" in nomes:
        return "none"
    return None


# campo -> tipo da chave de privacidade do Telegram
CHAVES_PRIVACIDADE = {"last": "InputPrivacyKeyStatusTimestamp",
                      "status": "InputPrivacyKeyAbout",
                      "groupadd": "InputPrivacyKeyChatInvite"}
_REGRA_DO_VALOR = {"all": "InputPrivacyValueAllowAll",
                   "contacts": "InputPrivacyValueAllowContacts",
                   "none": "InputPrivacyValueDisallowAll"}


def silencio_do_dialogo(d):
    """0.0 (com som), -1.0 (para sempre) ou o timestamp do fim do silencio
    de um dialogo do Telegram."""
    try:
        ate = d.dialog.notify_settings.mute_until
    except AttributeError:
        return 0.0
    if not ate:
        return 0.0
    ate = ate.timestamp() if hasattr(ate, "timestamp") else float(ate)
    if ate <= time.time():
        return 0.0
    return -1.0 if ate > time.time() + 5 * 365 * 86400 else ate


def tipo_da_conversa(dialogo):
    if getattr(dialogo, "is_channel", False) and not \
            getattr(dialogo, "is_group", False):
        return "canal"
    if getattr(dialogo, "is_group", False):
        return "grupo"
    return "privada"


# ---------------------------------------------------------------- provedor
class ProvedorTelegram(Provedor):
    servico = "telegram"

    def __init__(self, conta, barramento, banco, pedir, credenciais,
                 pasta_sessoes=None, perguntar_telefone=False):
        super().__init__(conta, barramento, banco, pedir)
        self.credenciais = credenciais          # (api_id, api_hash)
        # conta nova: sempre mostra o campo do numero (com a sugestao)
        self.perguntar_telefone = perguntar_telefone
        self.usuario = ""                       # @usuario da conta, ao conectar
        self.pasta_sessoes = pasta_sessoes or config.pasta("sessoes")
        self.cliente = None
        self._loop = None
        self._thread = None
        self._entidades = {}                    # conversa_id -> InputPeer
        # conversa_id -> (mencoes, reacoes, marcada como nao lida) por ler no
        # Telegram, que a contagem de nao lidas nao mostra
        self._pendencias = {}
        self._observada = None                  # conversa com a presenca aberta
        self._varridas = set()                  # pessoas dos contatos online
        self._cancelar_varredura = threading.Event()
        self._historias_em = 0.0                # ultima busca de historias
        self._conversas = {}                    # conversa_id -> Conversa
        # conversas com bots que estavam arquivadas e ficam assim, mesmo que
        # o Telegram as tire da pasta enquanto o bot responde
        self._rearquivando = set()
        self._foruns = set()                    # grupos com topicos (ids)
        self._usuarios = {}                     # @usuario -> dados ou None
        self._pronto = threading.Event()
        self._chamadas = None                   # ChamadasTelegram, se houver
        self._destino_video = None              # f(cid, largura, altura, rgb)

    # ----------------------------------------------------------- execucao
    def iniciar(self):
        if self._thread is not None:
            return
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._rodar, name="telegram-" + self.conta.id, daemon=True)
        self._thread.start()

    def _rodar(self):
        asyncio.set_event_loop(self._loop)
        self._loop.create_task(self._protegido(self._conectar()))
        try:
            self._loop.run_forever()
        finally:
            self._loop.close()

    def _agendar(self, corotina):
        if self._loop is None or self._loop.is_closed():
            corotina.close()
            return None
        return asyncio.run_coroutine_threadsafe(
            self._protegido(corotina), self._loop)

    async def _protegido(self, corotina):
        from telethon import errors
        try:
            return await corotina
        except errors.FloodWaitError as e:
            log.warning("limite do Telegram: esperar %ss", e.seconds)
            self._avisar("O Telegram pediu para esperar %d segundos antes "
                         "de tentar de novo." % e.seconds)
        except (ConnectionError, OSError) as e:
            log.warning("falha de conexao: %r", e)
            self._avisar("Sem conexão com o Telegram. Ele tenta reconectar "
                         "sozinho.")
        except Exception:
            log.exception("erro no provedor do Telegram")
            self._avisar("Erro no Telegram. Os detalhes estão no log.")

    def contatos_da_conta(self):
        """[(id, nome, telefone)] dos contatos salvos na conta do Telegram
        (os mesmos que o aplicativo mostra em Contatos)."""
        try:
            return self._executar(self._ler_contatos())
        except Exception:
            log.info("não consegui ler os contatos do Telegram")
            return []

    async def _ler_contatos(self):
        from telethon.tl import functions
        r = await self.cliente(functions.contacts.GetContactsRequest(hash=0))
        achados = []
        for u in getattr(r, "users", None) or []:
            if getattr(u, "bot", False) or getattr(u, "deleted", False):
                continue
            nome = nome_de(u)
            if not nome:
                continue
            fone = getattr(u, "phone", "") or ""
            achados.append((str(u.id), nome, "+" + fone if fone else ""))
        return achados

    def resolver_destinatario(self, texto):
        """@usuario, telefone de contato ou id: acha a pessoa no Telegram."""
        try:
            return self._executar(self._resolver_destinatario(texto))
        except Exception:
            log.info("não achei o destinatário no Telegram")
            return None

    async def _resolver_destinatario(self, texto):
        from telethon import utils
        entidade = await self.cliente.get_entity(texto)
        cid = str(utils.get_peer_id(entidade))
        self._entidades[cid] = await self.cliente.get_input_entity(entidade)
        return cid, nome_de(entidade)

    # ------------------------------------------- bot de descricao (IA)
    def perguntar_bot_texto(self, bot, texto, idioma=None, tempo=60,
                            calma=4.0):
        """Manda o texto ao bot (@nome) e devolve o que ele responder (a
        traducao, no caso do bot tradutor). Como `perguntar_bot`. Com
        `idioma` (nome em ingles, como em IDIOMAS), se o bot responder pedindo
        para escolher o idioma por botoes, aperta o botao desse idioma e
        espera a traducao."""
        if len(texto) > LIMITE_DE_TEXTO_AO_BOT:
            raise RuntimeError("o texto é grande demais para o bot")
        return self.perguntar_bot(bot, None, False, tempo, calma, texto,
                                  idioma)

    def perguntar_bot(self, bot, caminho, voz, tempo=120, calma=6.0,
                      texto=None, idioma=None):
        """Manda o arquivo ao bot (@nome) e devolve o texto que ele responder.
        Bloqueia: chamar fora da janela. So vale o que o bot manda depois do
        envio e que cita este envio (ou nao cita nada); o texto que ele
        edita (\"processando...\" e depois a resposta) conta pelo valor
        final. Levanta RuntimeError com o motivo."""
        if self._loop is None or self._loop.is_closed() or \
                self.cliente is None:
            raise RuntimeError("a conta do Telegram não está conectada")
        if getattr(self, "_bot_ocupado", False):
            raise RuntimeError("já há um pedido ao bot em andamento")
        self._bot_ocupado = True
        try:
            return asyncio.run_coroutine_threadsafe(
                self._perguntar_bot(bot, caminho, voz, tempo, calma, texto,
                                    idioma),
                self._loop).result(timeout=tempo + calma + 60)
        except RuntimeError:
            raise
        except Exception as e:
            raise RuntimeError("o bot não respondeu (%s)" % type(e).__name__)
        finally:
            self._bot_ocupado = False

    async def _perguntar_bot(self, bot, caminho, voz, tempo, calma,
                             texto=None, idioma=None):
        bot = "@" + bot.lstrip("@")
        ent = await self.cliente.get_entity(bot)
        # Quem arquiva a conversa com o bot quer que ele trabalhe nos
        # bastidores: o Telegram tira a conversa da pasta quando se escreve
        # nela e quando o bot responde, entao ela volta para la no fim
        try:
            from telethon import utils
            cid = str(utils.get_peer_id(ent))
        except Exception:
            cid = None
        conv = self._conversas.get(cid) if cid else None
        estava_arquivada = bool(conv is not None and conv.arquivada)
        if estava_arquivada:
            self._rearquivando.add(cid)
        try:
            return await self._conversar_com_o_bot(
                ent, caminho, voz, tempo, calma, texto, idioma)
        finally:
            if estava_arquivada:
                await self._rearquivar(ent, cid)

    async def _rearquivar(self, ent, cid):
        """Marca como lida e poe de volta em Arquivadas a conversa com o bot
        que estava arquivada antes do pedido."""
        try:
            await self.cliente.send_read_acknowledge(ent)
        except Exception as e:
            log.info("conversa com o bot: não marquei como lida (%s)",
                     type(e).__name__)
        try:
            await self.cliente.edit_folder(ent, 1)
            log.info("conversa com o bot arquivada de novo")
        except Exception as e:
            log.warning("conversa com o bot: não arquivei de novo (%s)",
                        type(e).__name__)
        finally:
            self._rearquivando.discard(cid)
        conv = self._conversas.get(cid)
        if conv is not None:
            conv.arquivada = True
            conv.nao_lidas = 0

    async def _conversar_com_o_bot(self, ent, caminho, voz, tempo, calma,
                                   texto, idioma):
        if texto is not None:
            enviada = await self.cliente.send_message(ent, texto)
            log.info("texto enviado ao bot (%d caracteres)", len(texto))
        else:
            enviada = await self.cliente.send_file(ent, caminho,
                                                   voice_note=voz)
            log.info("pedido enviado ao bot de descrição")
        fim = time.monotonic() + tempo
        visto, mudou_em = None, None
        aceitos = {enviada.id}      # as respostas podem citar o pedido ou o
        #                             pedido de idioma que o bot mandou
        pedido_de_idioma = {}       # id -> texto, depois de apertar o botao
        apertou = False
        while time.monotonic() < fim:
            await asyncio.sleep(1.5)
            achadas = await self.cliente.get_messages(
                ent, min_id=enviada.id, limit=20)
            textos = []
            for x in sorted(achadas, key=lambda y: y.id):
                if x.out:
                    continue
                conteudo = (x.message or "").strip()
                botoes = getattr(x, "buttons", None)
                if idioma and not apertou and botoes:
                    rotulos = [[b.text for b in linha] for linha in botoes]
                    alvo = catalogo.botao_do_idioma(rotulos, idioma)
                    log.info("o bot pede o idioma; botões: %s", rotulos)
                    if alvo is None:
                        raise RuntimeError(
                            "o bot pede para escolher o idioma e não achei "
                            "o botão de %s" % idioma)
                    await x.click(*alvo)
                    apertou = True
                    pedido_de_idioma[x.id] = conteudo
                    aceitos.add(x.id)
                    visto, mudou_em = None, None
                    log.info("botão de idioma apertado: %s",
                             rotulos[alvo[0]][alvo[1]])
                    continue
                if x.id in pedido_de_idioma and \
                        conteudo == pedido_de_idioma[x.id]:
                    continue        # ainda e o pedido de idioma, sem mudar
                if not conteudo:
                    continue
                ref = getattr(getattr(x, "reply_to", None),
                              "reply_to_msg_id", None)
                if ref and ref not in aceitos:
                    log.info("resposta do bot a outro pedido ignorada")
                    continue
                textos.append(conteudo)
            if not textos:
                continue
            agora = time.monotonic()
            if textos != visto:
                visto, mudou_em = textos, agora
            elif agora - mudou_em >= calma:
                log.info("resposta do bot: %d partes", len(textos))
                return "\n\n".join(textos)
        if visto:
            return "\n\n".join(visto)
        log.warning("o bot não respondeu em %d s (nenhuma mensagem nova "
                    "dele)", tempo)
        raise RuntimeError(
            "o bot não respondeu a tempo (esperei %d segundos). Ele pode "
            "estar fora do ar; escolha outro provedor de descrição em "
            "Configurações, Inteligência artificial" % tempo)

    # ------------------------------------------------------ privacidade
    def _executar(self, corotina, espera=20):
        """Roda no loop do Telegram e devolve o resultado (ou levanta o
        erro), sem o aviso generico de _protegido."""
        if self._loop is None or self._loop.is_closed():
            corotina.close()
            raise ErroPrivacidade("A conta do Telegram não está conectada.")
        return asyncio.run_coroutine_threadsafe(
            corotina, self._loop).result(timeout=espera)

    def privacidade(self):
        try:
            return self._executar(self._ler_privacidade())
        except Exception:
            log.exception("não consegui ler a privacidade do Telegram")
            return None

    async def _ler_privacidade(self):
        from telethon.tl import functions, types
        valores = {}
        for campo, nome in CHAVES_PRIVACIDADE.items():
            tipo = getattr(types, nome, None)
            if tipo is None:
                continue
            r = await self.cliente(functions.account.GetPrivacyRequest(
                tipo()))
            valores[campo] = valor_das_regras(r.rules)
        g = await self.cliente(
            functions.account.GetGlobalPrivacySettingsRequest())
        valores["readreceipts"] = "none" if getattr(
            g, "hide_read_marks", False) else "all"
        valores["keeparchived"] = "keep" if getattr(
            g, "keep_archived_unmuted", False) else "unarchive"
        return valores

    def definir_privacidade(self, campo, valor):
        try:
            self._executar(self._gravar_privacidade(campo, valor))
        except ErroPrivacidade:
            raise
        except Exception as e:
            if "PREMIUM" in str(e).upper():
                raise ErroPrivacidade(
                    "Esta opção exige Telegram Premium.") from e
            raise

    async def _gravar_privacidade(self, campo, valor):
        from telethon.tl import functions, types
        if campo in ("readreceipts", "keeparchived"):
            atual = await self.cliente(
                functions.account.GetGlobalPrivacySettingsRequest())
            if campo == "readreceipts":
                atual.hide_read_marks = valor == "none"
            else:
                # o Telegram tira a conversa de Arquivadas quando chega
                # mensagem, a nao ser que esteja silenciada; com isto ligado
                # ela fica, como no WhatsApp (tambem as de pastas)
                atual.keep_archived_unmuted = valor == "keep"
                atual.keep_archived_folders = valor == "keep"
            await self.cliente(functions.account.SetGlobalPrivacySettingsRequest(
                settings=atual))
            return
        tipo = getattr(types, CHAVES_PRIVACIDADE.get(campo, ""), None)
        regra = getattr(types, _REGRA_DO_VALOR.get(valor, ""), None)
        if tipo is None or regra is None:
            raise ErroPrivacidade("Esta opção não existe no Telegram.")
        await self.cliente(functions.account.SetPrivacyRequest(
            key=tipo(), rules=[regra()]))

    # ------------------------------------------------------------ perfil
    PODE_EDITAR_PERFIL = True
    PERFIL_SOBRENOME = True

    def _executar_perfil(self, corotina, falha):
        """Como _executar, mas todo erro vira ErroPerfil com o texto `falha`."""
        try:
            return self._executar(corotina)
        except ErroPerfil:
            raise
        except ErroPrivacidade as e:          # conta nao conectada
            raise ErroPerfil(str(e)) from e
        except Exception as e:
            log.exception("perfil do Telegram")
            raise ErroPerfil(falha) from e

    def meu_perfil(self):
        return self._executar_perfil(
            self._ler_perfil(), "Não consegui ler o seu perfil no Telegram.")

    async def _ler_perfil(self):
        from telethon.tl import functions, types
        eu = await self.cliente.get_me()
        completo = await self.cliente(functions.users.GetFullUserRequest(
            types.InputUserSelf()))
        return {"nome": getattr(eu, "first_name", "") or "",
                "sobrenome": getattr(eu, "last_name", "") or "",
                "recado": getattr(completo.full_user, "about", "") or ""}

    def salvar_perfil(self, mudancas, foto=None):
        return self._executar_perfil(
            self._gravar_perfil(mudancas, foto),
            "Não consegui salvar o perfil no Telegram.")

    async def _gravar_perfil(self, mudancas, foto):
        import io
        from telethon import errors
        from telethon.tl import functions
        feitos, erros = [], []
        campos = {"nome": "first_name", "sobrenome": "last_name",
                  "recado": "about"}
        pedido = {campos[c]: mudancas[c] for c in campos if c in mudancas}
        if pedido:
            try:
                await self.cliente(functions.account.UpdateProfileRequest(
                    **pedido))
                feitos += [c for c in campos if c in mudancas]
            except errors.FirstNameInvalidError:
                erros.append(("nome", "o Telegram não aceitou esse nome."))
            except errors.AboutTooLongError:
                erros.append(("recado", "passou do limite do Telegram (70 "
                              "caracteres; 140 com Premium)."))
            except errors.FloodWaitError as e:
                erros.append(("nome", "o Telegram pediu para esperar %d "
                              "segundos." % e.seconds))
            except Exception as e:
                log.warning("perfil do Telegram: %s", type(e).__name__)
                erros.append(("nome", "o Telegram não aceitou (%s)."
                              % type(e).__name__))
        if foto:
            try:
                arquivo = io.BytesIO(foto)
                arquivo.name = "foto.jpg"
                enviado = await self.cliente.upload_file(arquivo)
                await self.cliente(functions.photos.UploadProfilePhotoRequest(
                    file=enviado))
                feitos.append("foto")
            except (errors.PhotoInvalidError, errors.ImageProcessFailedError):
                erros.append(("foto", "o Telegram não aceitou essa imagem."))
            except Exception as e:
                log.warning("foto do Telegram: %s", type(e).__name__)
                erros.append(("foto", "o Telegram não aceitou (%s)."
                              % type(e).__name__))
        return feitos, erros

    # ------------------------------------------------------- bloqueados
    PODE_BLOQUEAR = True

    def _executar_bloqueio(self, corotina, falha):
        """Como _executar, mas todo erro vira ErroBloqueio com o texto
        `falha` (ou o proprio texto, quando ja e um ErroBloqueio)."""
        try:
            return self._executar(corotina)
        except ErroBloqueio:
            raise
        except ErroPrivacidade as e:          # conta nao conectada
            raise ErroBloqueio(str(e)) from e
        except Exception as e:
            log.exception("bloqueados do Telegram")
            raise ErroBloqueio(falha) from e

    def bloqueados(self):
        return self._executar_bloqueio(
            self._ler_bloqueados(),
            "Não consegui ler a lista de bloqueados do Telegram.")

    async def _ler_bloqueados(self):
        from telethon.tl import functions
        achados, vistos, inicio = [], set(), 0
        while True:
            r = await self.cliente(functions.contacts.GetBlockedRequest(
                offset=inicio, limit=100))
            bloqueados = getattr(r, "blocked", None) or []
            por_id = {u.id: u for u in getattr(r, "users", None) or []}
            for b in bloqueados:
                u = por_id.get(getattr(b.peer_id, "user_id", None))
                if u is None or str(u.id) in vistos:
                    continue
                vistos.add(str(u.id))
                fone = getattr(u, "phone", "") or ""
                achados.append((str(u.id), nome_de(u) or str(u.id),
                                "+" + fone if fone else ""))
            inicio += len(bloqueados)
            if not bloqueados or inicio >= getattr(r, "count", inicio):
                return achados

    def _id_de_pessoa(self, conversa_id):
        """Id numerico do usuario da conversa; so pessoas se bloqueiam."""
        try:
            id_ = int(conversa_id)
        except ValueError:
            id_ = 0
        if id_ <= 0:
            raise ErroBloqueio("Só dá para bloquear pessoas.")
        return id_

    def esta_bloqueado(self, conversa_id):
        self._id_de_pessoa(conversa_id)
        return self._executar_bloqueio(
            self._ver_se_bloqueado(conversa_id),
            "Não consegui ver se a pessoa está bloqueada no Telegram.")

    async def _ver_se_bloqueado(self, conversa_id):
        from telethon.tl import functions
        completo = await self.cliente(functions.users.GetFullUserRequest(
            await self._entidade(conversa_id)))
        return bool(getattr(completo.full_user, "blocked", False))

    def bloquear(self, conversa_id, bloquear=True):
        self._id_de_pessoa(conversa_id)
        self._executar_bloqueio(
            self._mudar_bloqueio(conversa_id, bloquear),
            "O Telegram não aceitou %s a pessoa."
            % ("bloquear" if bloquear else "desbloquear"))

    async def _mudar_bloqueio(self, conversa_id, bloquear):
        from telethon.tl import functions
        pedido = functions.contacts.BlockRequest if bloquear \
            else functions.contacts.UnblockRequest
        await self.cliente(pedido(id=await self._entidade(conversa_id)))

    def _avisar(self, texto, grave=False):
        self.barramento.publicar(ev.Aviso(self.conta.id, texto, grave))

    def _estado(self, estado, detalhe=""):
        log.info("estado: %s %s", estado, detalhe)
        self.barramento.publicar(ev.EstadoConta(self.conta.id, estado,
                                                detalhe))

    def parar(self):
        if self._loop is None or self._loop.is_closed():
            return

        async def fechar():
            if self.cliente is not None:
                try:
                    await self.cliente.disconnect()
                except Exception:
                    log.exception("erro ao desconectar")
            self._loop.stop()
        try:
            asyncio.run_coroutine_threadsafe(fechar(), self._loop)
        except RuntimeError:
            return
        if self._thread is not None:
            self._thread.join(timeout=6)

    # -------------------------------------------------------------- login
    async def _perguntar(self, etapa, erro=""):
        return await asyncio.get_running_loop().run_in_executor(
            None, self.pedir, etapa, erro)

    def _novo_cliente(self):
        from telethon import TelegramClient
        api_id, api_hash = self.credenciais
        caminho = os.path.join(self.pasta_sessoes, self.conta.id)
        # raise_last_call_error: esgotadas as tentativas, vem o erro do
        # Telegram, e nao um ValueError generico (relato do Valmir,
        # 03/11/2026: "erro do Telegram (ValueError)" numa falha do servidor)
        return TelegramClient(
            caminho, api_id, api_hash, device_model=NOME,
            system_version=SISTEMA_DA_CONTA, app_version=VERSAO,
            lang_code="pt", system_lang_code="pt-BR",
            raise_last_call_error=True)

    async def _desistir_de_conectar(self):
        """Sem isto o cliente seguiria reconectando sozinho, para sempre, em
        uma conta que nao vai mais ficar pronta."""
        try:
            await self.cliente.disconnect()
        except Exception:
            log.exception("erro ao desconectar")
        self._estado(ev.DESCONECTADA, "falha ao conectar")

    async def _conectar(self):
        from telethon import errors, events
        from telethon.tl import types as tipos
        self._estado(ev.CONECTANDO)
        inicio = time.perf_counter()
        self.cliente = self._novo_cliente()
        try:
            # a sessao ja guarda o aparelho autorizado: sem isto o Telethon
            # manda InitConnection de novo e o Telegram trata a conexao como
            # um aparelho NOVO (aparece outro "Aurora Social" na lista)
            sessao = getattr(self.cliente, "session", None)
            if sessao is not None:
                async_maybe = getattr(sessao, "set_dc", None)
                if async_maybe is not None:
                    resultado = async_maybe(sessao.dc_id,
                                            sessao.server_address,
                                            sessao.port)
                    if asyncio.iscoroutine(resultado):
                        await resultado
            await self.cliente.connect()
            log.info("conectou aos servidores em %.2fs",
                     time.perf_counter() - inicio)
            if not await self.cliente.is_user_authorized():
                if not await self._login():
                    self._estado(ev.PRECISA_LOGIN, "login cancelado")
                    await self.cliente.disconnect()
                    return
            eu = await self.cliente.get_me()
        except Exception as e:
            await self._desistir_de_conectar()
            if isinstance(e, (errors.FloodWaitError, ConnectionError,
                              OSError)):
                raise                   # _protegido tem o aviso de cada um
            log.exception("não consegui conectar ao Telegram")
            self._avisar("Não consegui conectar ao Telegram. Os detalhes "
                         "estão no log.", True)
            return
        telefone = "+" + eu.phone if getattr(eu, "phone", None) else \
            self.conta.telefone
        self.conta.nome = nome_de(eu) or self.conta.nome
        self.conta.telefone = telefone
        # so em memoria: serve ao formulario de feedback (muita gente nao
        # tem @usuario, e ele pode mudar)
        self.usuario = ("@" + eu.username
                        if getattr(eu, "username", None) else "")
        self.barramento.publicar(ev.ContaPronta(
            self.conta.id, self.conta.nome, telefone))
        self.cliente.add_event_handler(self._ao_receber, events.NewMessage())
        self.cliente.add_event_handler(
            self._ao_ler, events.MessageRead(inbox=False))
        self.cliente.add_event_handler(self._ao_acao_no_chat,
                                       events.ChatAction())
        self.cliente.add_event_handler(self._ao_mensagens_apagadas,
                                       events.MessageDeleted())
        self.cliente.add_event_handler(
            self._ao_conteudo_lido,
            events.Raw((tipos.UpdateReadMessagesContents,
                        tipos.UpdateChannelReadMessagesContents)))
        self.cliente.add_event_handler(self._ao_usuario, events.UserUpdate())
        self.cliente.add_event_handler(
            self._ao_reacoes, events.Raw(tipos.UpdateMessageReactions))
        self.cliente.add_event_handler(
            self._ao_enquete, events.Raw(tipos.UpdateMessagePoll))
        self.cliente.add_event_handler(
            self._ao_historia, events.Raw(tipos.UpdateStory))
        self.cliente.add_event_handler(self._ao_editada,
                                       events.MessageEdited())
        self.cliente.add_event_handler(
            self._ao_fixar, events.Raw((tipos.UpdatePinnedMessages,
                                        tipos.UpdatePinnedChannelMessages)))
        self._estado(ev.CONECTADA)
        self._pronto.set()
        await self._atualizar_conversas()
        await self._iniciar_chamadas()

    async def _login(self):
        """Pede telefone, codigo e senha pela interface. False se cancelar."""
        from telethon import errors
        telefone = "" if self.perguntar_telefone else self.conta.telefone
        erro = ""
        while True:
            if not telefone:
                resposta = await self._perguntar(PEDIR_TELEFONE, erro)
                if resposta is None:
                    return False
                self.conta.telefone = resposta
                telefone = m.normalizar_telefone(resposta)
                if telefone is None:
                    erro = "Número inválido. Use DDD e número, por exemplo " \
                           "51 99999 8888."
                    continue
            try:
                await self.cliente.send_code_request(telefone)
                log.info("codigo pedido para %s",
                         config.mascarar_telefone(telefone))
                self.perguntar_telefone = False
                break
            except errors.PhoneNumberInvalidError:
                erro = "O Telegram não reconheceu esse número."
                telefone = ""
            except errors.PhoneNumberBannedError:
                self._avisar("Esse número está bloqueado no Telegram.", True)
                return False
        self.conta.telefone = telefone

        erro = ""
        while True:
            codigo = await self._perguntar(PEDIR_CODIGO, erro)
            if codigo is None:
                return False
            codigo = "".join(c for c in codigo if c.isdigit())
            try:
                await self.cliente.sign_in(telefone, codigo)
                log.info("login com codigo concluido")
                return True
            except errors.PhoneCodeInvalidError:
                erro = "Código incorreto. Confira e digite de novo."
            except errors.PhoneCodeExpiredError:
                await self.cliente.send_code_request(telefone)
                erro = "O código expirou. Um novo código foi enviado."
            except errors.SessionPasswordNeededError:
                break

        erro = ""
        while True:
            senha = await self._perguntar(PEDIR_SENHA, erro)
            if senha is None:
                return False
            try:
                await self.cliente.sign_in(password=senha)
                log.info("login com senha de duas etapas concluido")
                return True
            except errors.PasswordHashInvalidError:
                erro = "Senha incorreta. Tente de novo."

    # ---------------------------------------------------------- conversas
    def atualizar_conversas(self):
        self._agendar(self._atualizar_conversas())

    def atualizar_conversas_avisando(self, ao_terminar):
        async def tudo():
            ok = False
            try:
                await self._atualizar_conversas()
                ok = True
            finally:
                ao_terminar(ok)
        if self._agendar(tudo()) is None:
            ao_terminar(False)

    async def _atualizar_conversas(self):
        inicio = time.perf_counter()
        lista = []
        citacoes = {x.id: x.citacoes
                    for x in self.banco.conversas(self.conta.id)}
        # O Telegram so devolve a pasta principal (0) se nao se pede a
        # pasta de arquivadas (1): sao duas buscas. Quem diz se esta arquivada
        # e a propria conversa, nao a busca que a trouxe.
        vistas = set()
        dialogos = []                  # o que as pastas precisam saber
        ultimas = []                   # (conversa, ultima mensagem dela)
        for pasta in (0, 1):
            async for d in self.cliente.iter_dialogs(
                    limit=LIMITE_CONVERSAS, folder=pasta):
                cid = str(d.id)
                if cid in vistas:
                    continue
                vistas.add(cid)
                dialogos.append(self._dados_para_pastas(d, cid))
                self._entidades[cid] = d.input_entity
                c = m.Conversa(
                    conta_id=self.conta.id, id=cid,
                    nome=d.name or "Sem nome",
                    servico=self.servico, tipo=tipo_da_conversa(d),
                    nao_lidas=d.unread_count or 0,
                    data=d.date.timestamp() if d.date else 0.0,
                    lidas_ate=getattr(d.dialog, "read_outbox_max_id", 0) or 0,
                    arquivada=getattr(d, "folder_id", None) == 1 or
                    cid in self._rearquivando,
                    fixada=bool(getattr(d, "pinned", False)),
                    silenciada_ate=silencio_do_dialogo(d),
                    somente_leitura=somente_leitura_do_telegram(
                        getattr(d, "entity", None)),
                    temporaria_s=int(getattr(d.dialog, "ttl_period", 0) or 0))
                # o Telegram conta as mencoes e respostas nao lidas; a conta
                # guardada cobre o que chegou ao vivo
                c.citacoes = max(
                    citacoes.get(cid, 0),
                    int(getattr(d.dialog, "unread_mentions_count", 0) or 0))
                self._conversas[cid] = c
                if getattr(d, "message", None) is not None and \
                        not getattr(getattr(d, "entity", None), "forum",
                                    False):
                    ultimas.append((c, d.message))
                self._notar_chat_de_voz(cid, getattr(d, "entity", None))
                self._pendencias[cid] = (
                    int(getattr(d.dialog, "unread_mentions_count", 0) or 0),
                    int(getattr(d.dialog, "unread_reactions_count", 0) or 0),
                    bool(getattr(d.dialog, "unread_mark", False)))
                if getattr(getattr(d, "entity", None), "forum", False):
                    topicos = await self._conversas_de_topicos(d, c)
                    if topicos:
                        # o grupo fica na lista e a janela pergunta o topico
                        # ao abrir; os topicos viajam junto, fora da lista
                        self._foruns.add(cid)
                        c.data = max([c.data] + [t.data for t in topicos])
                        c.nao_lidas = sum(t.nao_lidas for t in topicos)
                        lista += topicos
                lista.append(c)
        self.banco.salvar_conversas(lista)
        await self._guardar_ultimas(ultimas)
        if vistas:      # lista vazia = algo errado: nao apaga nada
            n = self.banco.esquecer_conversas_fora(self.conta.id, vistas)
            if n:
                log.info("conversas esquecidas (o Telegram nao as lista): %d",
                         n)
        log.info("conversas: %d em %.2fs", len(lista),
                 time.perf_counter() - inicio)
        await self._atualizar_pastas(dialogos)
        lista += [c for c in self._conversas.values() if c.tipo == "status"]
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, lista))
        self._publicar_chats_de_voz()
        await self._atualizar_historias()

    async def _guardar_ultimas(self, ultimas):
        """O Telegram manda, junto de cada conversa, a ultima mensagem dela.
        Com o Aurora Social fechado (ou sem aviso ao vivo) o contador e a data
        da conversa mudam, mas a mensagem nao estava guardada: o trecho da
        lista ficava com a anterior. Guarda so as que faltam (gravar de
        novo apagaria o que so existe aqui, como a transcricao)."""
        novas = []
        for c, msg in ultimas:
            try:
                if not getattr(msg, "id", None) or self.banco.mensagem(
                        self.conta.id, c.id, str(msg.id)) is not None:
                    continue
                x = converter(msg, self.conta.id, c.id, c.lidas_ate, c.nome)
                if x is not None:
                    novas.append(x)
            except Exception:
                log.exception("guardar a última mensagem de uma conversa")
        if not novas:
            return
        try:
            await self._resolver_mencoes(novas)
            self.banco.salvar_mensagens(novas)
            log.info("última mensagem guardada de %d conversas", len(novas))
        except Exception:
            log.exception("guardar as últimas mensagens das conversas")

    # ------------------------------------------------------------ pastas
    def _dados_para_pastas(self, d, cid):
        ent = getattr(d, "entity", None)
        usuario = bool(getattr(d, "is_user", False))
        return {"id": cid, "usuario": usuario,
                "contato": bool(getattr(ent, "contact", False)),
                "bot": bool(getattr(ent, "bot", False)) and usuario,
                "grupo": bool(getattr(d, "is_group", False)),
                "canal": bool(getattr(d, "is_channel", False)) and not
                bool(getattr(d, "is_group", False)),
                "silenciada": silencio_do_dialogo(d) != 0.0,
                "nao_lida": bool(d.unread_count) or bool(
                    getattr(d.dialog, "unread_mark", False)),
                "arquivada": getattr(d, "folder_id", None) == 1}

    def pastas(self):
        return list(getattr(self, "_pastas", []))

    def pode_editar_pastas(self):
        return True

    def definir_pasta(self, conversa_id, pasta_id, incluir):
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return False, "Não achei esta conversa no Telegram."
        try:
            return self._executar(self._definir_pasta(
                entidade, conversa_id, str(pasta_id), bool(incluir)))
        except Exception as e:
            log.warning("pasta do Telegram não mudou: %s: %s",
                        type(e).__name__, str(e)[:120])
            return False, "O Telegram não aceitou a mudança da pasta."

    async def _definir_pasta(self, entidade, cid, pasta_id, incluir):
        from telethon import utils
        from telethon.tl import types as tipos
        from telethon.tl.functions.messages import (
            GetDialogFiltersRequest, UpdateDialogFilterRequest)
        resposta = await self.cliente(GetDialogFiltersRequest())
        f = next((x for x in getattr(resposta, "filters", resposta)
                  if isinstance(x, tipos.DialogFilter)
                  and str(x.id) == pasta_id), None)
        if f is None:
            return False, ("Não achei a pasta (pastas compartilhadas não "
                           "podem ser mudadas aqui).")

        def sem(lista):
            return [p for p in lista
                    if str(utils.get_peer_id(p)) != str(cid)]
        f.exclude_peers = sem(f.exclude_peers)
        if incluir:
            if not any(str(utils.get_peer_id(p)) == str(cid)
                       for p in f.include_peers):
                f.include_peers = list(f.include_peers) + [entidade]
        else:
            f.include_peers = sem(f.include_peers)
            f.pinned_peers = sem(f.pinned_peers)
            if any(getattr(f, k, False) for k in (
                    "contacts", "non_contacts", "groups", "broadcasts",
                    "bots")):
                # a pasta pega a conversa por regra: tira por exclusao
                f.exclude_peers = list(f.exclude_peers) + [entidade]
        await self.cliente(UpdateDialogFilterRequest(id=f.id, filter=f))
        novas = []
        for i, nome, conjunto in getattr(self, "_pastas", []):
            if i == pasta_id:
                conjunto = set(conjunto)
                (conjunto.add if incluir else conjunto.discard)(str(cid))
            novas.append((i, nome, conjunto))
        self._pastas = novas
        log.info("pasta do Telegram %s: conversa %s", pasta_id,
                 "incluída" if incluir else "tirada")
        return True, "Conversa %s a pasta." % (
            "colocada na" if incluir else "tirada da")

    async def _atualizar_pastas(self, dialogos):
        """Le as pastas da conta e guarda, de cada uma, as conversas que ela
        mostra. Falha aqui nao atrapalha a lista de conversas."""
        try:
            from telethon import utils
            from telethon.tl import types as tipos
            from telethon.tl.functions.messages import GetDialogFiltersRequest
            resposta = await self.cliente(GetDialogFiltersRequest())
            filtros = getattr(resposta, "filters", resposta)

            def ids(pessoas):
                saida = []
                for p in pessoas or ():
                    try:
                        saida.append(str(utils.get_peer_id(p)))
                    except Exception:
                        pass
                return saida

            pastas = []
            for f in filtros:
                if not isinstance(f, (tipos.DialogFilter,
                                      tipos.DialogFilterChatlist)):
                    continue            # "todas as conversas" nao e pasta
                titulo = getattr(f, "title", "")
                titulo = getattr(titulo, "text", titulo)
                dados = {
                    "id": str(f.id), "nome": titulo or "Pasta sem nome",
                    "incluir": ids(getattr(f, "include_peers", ())) +
                    ids(getattr(f, "pinned_peers", ())),
                    "excluir": ids(getattr(f, "exclude_peers", ()))}
                for campo, chave in (
                        ("contacts", "contatos"),
                        ("non_contacts", "nao_contatos"),
                        ("groups", "grupos"), ("broadcasts", "canais"),
                        ("bots", "bots"),
                        ("exclude_muted", "sem_silenciadas"),
                        ("exclude_read", "sem_lidas"),
                        ("exclude_archived", "sem_arquivadas")):
                    dados[chave] = bool(getattr(f, campo, False))
                p = pastas_nucleo.pasta_de_dados(dados)
                pastas.append((p["id"], p["nome"],
                               pastas_nucleo.membros(p, dialogos)))
            if pastas != getattr(self, "_pastas", None):
                log.info("pastas do Telegram: %s", [
                    (n, len(c)) for _i, n, c in pastas])
            self._pastas = pastas
        except Exception:
            log.exception("não consegui ler as pastas do Telegram")

    PODE_TEMPORARIAS = True

    def definir_temporaria(self, conversa_id, segundos):
        """Liga ou desliga as mensagens temporarias (setHistoryTTL)."""
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return
        self._agendar(self._definir_temporaria(conversa_id, entidade,
                                               int(segundos or 0)))

    async def _definir_temporaria(self, conversa_id, entidade, segundos):
        from telethon.tl.functions.messages import SetHistoryTTLRequest
        try:
            await self.cliente(SetHistoryTTLRequest(peer=entidade,
                                                    period=segundos))
        except Exception as e:
            log.warning("mensagens temporárias: falhou: %s", type(e).__name__)
            self.barramento.publicar(ev.Aviso(
                self.conta.id, "Não consegui mudar as mensagens temporárias "
                "(%s)." % type(e).__name__, True))
            return
        conv = self._conversas.get(conversa_id)
        if conv is not None:
            self._temporaria_mudou(conv, segundos, True)

    def _temporaria_mudou(self, conv, segundos, minha):
        """O prazo das mensagens temporarias mudou (aqui ou em outro
        aparelho)."""
        if conv.temporaria_s == segundos:
            return
        conv.temporaria_s = segundos
        self.banco.salvar_conversas([conv])
        lista = sorted(self._conversas.values(), key=lambda c: -c.data)
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id,
                                                         lista))
        self.barramento.publicar(ev.Aviso(
            self.conta.id, "%s as mensagens temporárias de %s: %s." % (
                "Você mudou" if minha else "Mudaram", conv.nome,
                m.texto_periodo(segundos, "telegram"))))

    def fixar_conversa(self, conversa_id, fixar):
        """Fixa a conversa no topo (ou tira a fixacao) na conta."""
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return False
        from telethon.tl.functions.messages import ToggleDialogPinRequest
        self._agendar(self.cliente(ToggleDialogPinRequest(
            peer=entidade, pinned=bool(fixar))))
        return True

    def silenciar_conversa(self, conversa_id, silenciar, segundos=0):
        """Silencia a conversa por `segundos` (0 = para sempre) ou reativa."""
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return False
        from telethon.tl.functions.account import UpdateNotifySettingsRequest
        from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
        ate = 0
        if silenciar:
            ate = int(time.time() + segundos) if segundos else 2 ** 31 - 1
        self._agendar(self.cliente(UpdateNotifySettingsRequest(
            peer=InputNotifyPeer(peer=entidade),
            settings=InputPeerNotifySettings(mute_until=ate))))
        return True

    def arquivar_conversa(self, conversa_id, arquivar):
        """Move a conversa para a pasta Arquivadas (ou de volta) na conta."""
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return False
        self._agendar(self.cliente.edit_folder(entidade, 1 if arquivar else 0))
        return True

    # ----------------------------------------- detalhes da conversa
    def _sincrono(self, corotina, tempo=20):
        futuro = self._agendar(corotina)
        if futuro is None:
            return None
        try:
            return futuro.result(tempo)
        except Exception:
            log.info("consulta ao Telegram sem resposta")
            return None

    def dados_do_contato(self, conversa_id):
        async def ler():
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
            dados = {}
            if getattr(ent, "phone", None):
                dados["telefone"] = "+" + ent.phone.lstrip("+")
            if getattr(ent, "username", None):
                dados["usuario"] = "@" + ent.username
            if getattr(ent, "bot", False):
                from telethon.tl import functions
                r = await self.cliente(functions.users.GetFullUserRequest(ent))
                info = r.full_user.bot_info
                dados["recado"] = getattr(info, "description", "") or \
                    r.full_user.about or ""
            return dados
        return self._sincrono(ler()) or {}

    COMANDOS_DO_ROBO = True

    def comandos_do_robo(self, conversa_id):
        async def ler():
            from telethon.tl import functions
            from telethon.tl import types as tl
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
            if isinstance(ent, tl.User):
                if not ent.bot:
                    return dados_do_robo(None)
                r = await self.cliente(functions.users.GetFullUserRequest(ent))
                return dados_do_robo(r.full_user.bot_info)
            if isinstance(ent, tl.Channel):
                r = await self.cliente(
                    functions.channels.GetFullChannelRequest(ent))
            else:
                r = await self.cliente(
                    functions.messages.GetFullChatRequest(ent.id))
            usuarios = {u.id: u.username for u in r.users
                        if getattr(u, "bot", False) and u.username}
            return {"comandos": comandos_de_bot_info(r.full_chat.bot_info,
                                                     usuarios),
                    "menu": None, "privacidade": ""}
        return self._sincrono(ler())

    def link_web_do_robo(self, conversa_id, url, robo="", menu=False):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            bot = await self.cliente.get_input_entity(int(robo)) if robo \
                else ent
            r = await self.cliente(functions.messages.RequestWebViewRequest(
                peer=ent, bot=bot, platform=PLATAFORMA_WEB, url=url,
                from_bot_menu=menu, theme_params=_tema_do_app()))
            return r.url
        return self._sincrono(ler()) or ""

    def link_app_do_robo(self, conversa_id, app="", inicio=""):
        async def ler():
            from telethon.tl import functions, types as T
            ent = await self._entidade(conversa_id)
            if app:
                r = await self.cliente(
                    functions.messages.RequestAppWebViewRequest(
                        peer=ent, app=T.InputBotAppShortName(ent, app),
                        platform=PLATAFORMA_WEB, write_allowed=False,
                        start_param=inicio or None,
                        theme_params=_tema_do_app()))
            else:
                r = await self.cliente(
                    functions.messages.RequestMainWebViewRequest(
                        peer=ent, bot=ent, platform=PLATAFORMA_WEB,
                        start_param=inicio or None,
                        theme_params=_tema_do_app()))
            return r.url
        return self._sincrono(ler()) or ""

    def resolver_usuario(self, usuario):
        async def ler():
            from telethon.tl import types as T
            ent = await self.cliente.get_entity(usuario)
            self._entidades[str(ent.id)] = await self.cliente.get_input_entity(
                ent)
            if isinstance(ent, T.User):
                return {"id": str(ent.id), "nome": nome_de(ent) or usuario,
                        "tipo": "privada", "robo": bool(ent.bot)}
            return {"id": str(ent.id), "nome": nome_de(ent) or usuario,
                    "tipo": "canal" if getattr(ent, "broadcast", False)
                    else "grupo", "robo": False}
        return self._sincrono(ler())

    def iniciar_robo(self, conversa_id, parametro):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.StartBotRequest(
                bot=ent, peer=ent, start_param=parametro))
            return True
        return bool(self._sincrono(ler()))

    def enviar_dados_do_app(self, conversa_id, rotulo, dados):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.SendWebViewDataRequest(
                bot=ent, button_text=rotulo, data=dados))
            return True
        return bool(self._sincrono(ler()))

    def metodo_do_app(self, conversa_id, nome, params):
        async def ler():
            from telethon.tl import functions, types as T
            ent = await self._entidade(conversa_id)
            r = await self.cliente(functions.bots.InvokeWebViewCustomMethodRequest(
                bot=ent, custom_method=nome,
                params=T.DataJSON(json.dumps(params))))
            return r.data
        return self._executar(ler(), 30)

    def url_do_jogo(self, msg):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(msg.conversa_id)
            r = await self.cliente(functions.messages.GetBotCallbackAnswerRequest(
                peer=ent, msg_id=int(msg.id), game=True))
            return r.url
        return self._executar(ler(), 30) or ""

    def compartilhar_telefone(self, conversa_id):
        async def ler():
            from telethon.tl import functions, types as T
            eu = await self.cliente.get_me()
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.SendMediaRequest(
                peer=ent, message="", media=T.InputMediaContact(
                    phone_number="+" + eu.phone.lstrip("+"),
                    first_name=eu.first_name or "",
                    last_name=eu.last_name or "", vcard="")))
            return True
        return bool(self._sincrono(ler()))

    def enviar_conversa_ao_robo(self, msg, acao, conversa_id):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(msg.conversa_id)
            escolhida = await self._entidade(conversa_id)
            await self.cliente(functions.messages.SendBotRequestedPeerRequest(
                peer=ent, msg_id=int(msg.id), button_id=acao.get("botao", 0),
                requested_peers=[escolhida]))
            return True
        return bool(self._sincrono(ler()))

    def resultados_inline(self, conversa_id, robo, consulta):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            bot = await self.cliente.get_input_entity(int(robo))
            r = await self.cliente(functions.messages.GetInlineBotResultsRequest(
                bot=bot, peer=ent, query=consulta, offset=""))
            return {"consulta_id": r.query_id, "itens": [
                (i.id, " - ".join(p for p in (
                    getattr(i, "title", ""), getattr(i, "description", ""))
                    if p) or i.type) for i in r.results]}
        return self._executar(ler(), 30)

    def enviar_inline(self, conversa_id, consulta_id, resultado):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.SendInlineBotResultRequest(
                peer=ent, query_id=consulta_id, id=resultado))
            return True
        return bool(self._sincrono(ler()))

    def pedir_login(self, msg, acao):
        """{'url'} se ja entrou; {'dominio', 'escrita'} se precisa confirmar."""
        async def ler():
            from telethon.tl import functions, types as T
            ent = await self._entidade(msg.conversa_id)
            r = await self.cliente(functions.messages.RequestUrlAuthRequest(
                peer=ent, msg_id=int(msg.id), button_id=acao.get("botao", 0),
                url=acao.get("url")))
            if isinstance(r, T.UrlAuthResultRequest):
                return {"dominio": r.domain,
                        "escrita": bool(r.request_write_access)}
            return {"url": getattr(r, "url", "") or acao.get("url", "")}
        return self._executar(ler(), 30)

    def aceitar_login(self, msg, acao, escrever):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(msg.conversa_id)
            r = await self.cliente(functions.messages.AcceptUrlAuthRequest(
                write_allowed=escrever, peer=ent, msg_id=int(msg.id),
                button_id=acao.get("botao", 0), url=acao.get("url")))
            return getattr(r, "url", "") or acao.get("url", "")
        return self._executar(ler(), 30)

    def formulario_de_pagamento(self, conversa_id, msg_id="", slug=""):
        """O que a janela precisa para confirmar e pagar. As chaves com _ voltam
        em `pagar`."""
        async def ler():
            from telethon.tl import functions, types as T
            if slug:
                fatura = T.InputInvoiceSlug(slug)
            else:
                fatura = T.InputInvoiceMessage(
                    await self._entidade(conversa_id), int(msg_id))
            f = await self.cliente(functions.payments.GetPaymentFormRequest(
                invoice=fatura, theme_params=_tema_do_app()))
            i = f.invoice
            estrelas = type(f).__name__ == "PaymentFormStars"
            return {
                "estrelas": estrelas, "titulo": f.title,
                "preco": robos.preco(i.currency, sum(
                    p.amount for p in i.prices)),
                "teste": bool(i.test), "url": getattr(f, "url", "") or "",
                "pede": {"nome": bool(i.name_requested),
                         "telefone": bool(i.phone_requested),
                         "email": bool(i.email_requested),
                         "endereco": bool(i.shipping_address_requested)},
                "salvos": _dados_salvos(getattr(f, "saved_info", None)),
                "_moeda": i.currency,
                "_total": sum(p.amount for p in i.prices),
                "_id": f.form_id, "_fatura": fatura}
        return self._executar(ler(), 30)

    def validar_dados(self, formulario, valores, salvar=False):
        """Entrega os dados ao Telegram, que os confere com o vendedor. Guarda
        o resultado em `formulario` e devolve as opcoes de entrega:
        [(id, rotulo, total com a entrega)]. Levanta erro se ele recusar."""
        async def ler():
            from telethon.tl import functions
            r = await self.cliente(functions.payments.ValidateRequestedInfoRequest(
                invoice=formulario["_fatura"],
                info=_info_de_pagamento(formulario["pede"], valores),
                save=salvar))
            formulario["_info_id"] = r.id
            return [(o.id, "%s, %s" % (o.title, robos.preco(
                formulario["_moeda"], sum(p.amount for p in o.prices))),
                formulario["_total"] + sum(p.amount for p in o.prices))
                for o in r.shipping_options or []]
        return self._executar(ler(), 30)

    def pagar(self, formulario, credenciais=None):
        """{'ok': True} ou {'verificar': endereco}."""
        async def ler():
            from telethon.tl import functions, types as T
            if formulario["estrelas"]:
                r = await self.cliente(functions.payments.SendStarsFormRequest(
                    form_id=formulario["_id"], invoice=formulario["_fatura"]))
            else:
                r = await self.cliente(functions.payments.SendPaymentFormRequest(
                    form_id=formulario["_id"], invoice=formulario["_fatura"],
                    credentials=T.InputPaymentCredentials(
                        T.DataJSON(json.dumps(credenciais))),
                    requested_info_id=formulario.get("_info_id"),
                    shipping_option_id=formulario.get("_envio_id")))
            url = getattr(r, "url", "")
            return {"verificar": url} if url else {"ok": True}
        return self._executar(ler(), 60)

    def permitir_escrita_do_robo(self, conversa_id):
        async def ler():
            from telethon.tl import functions
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.bots.AllowSendMessageRequest(bot=ent))
            return True
        return bool(self._sincrono(ler()))

    def responder_acao(self, msg, acao):
        """Toca um botao de robo: a resposta do teclado vai como mensagem, e
        o botao da mensagem avisa o robo (a resposta chega por _tocar_callback
        e, se ele mudar a mensagem, por _ao_editada)."""
        tipo = acao.get("tipo")
        if tipo == "robo_texto":
            conv = self._conversas.get(msg.conversa_id)
            em_grupo = conv is not None and conv.tipo == "grupo"
            self._agendar(self._enviar(msg.conversa_id, acao.get("rotulo", ""),
                                       msg.id if em_grupo else "", None))
        elif tipo == "robo_callback":
            self._agendar(self._tocar_callback(msg, acao))
        else:
            raise NotImplementedError

    async def _tocar_callback(self, msg, acao):
        from telethon import errors
        from telethon.tl import functions
        try:
            ent = await self._entidade(msg.conversa_id)
            senha = None
            if acao.get("senha"):
                from telethon.password import compute_check
                dados = await self.cliente(functions.account.GetPasswordRequest())
                senha = compute_check(dados, acao["senha"])
            r = await self.cliente(functions.messages.GetBotCallbackAnswerRequest(
                peer=ent, msg_id=int(msg.id),
                data=base64.b64decode(acao.get("dados", "")), password=senha))
        except errors.BotResponseTimeoutError:
            self._avisar("O robô não respondeu ao botão.")
            return
        except Exception as e:
            log.warning("botão de robô: %s", type(e).__name__)
            self._avisar("Não consegui tocar o botão (%s)." % type(e).__name__)
            return
        self._avisar(r.message or r.url or "Botão tocado: %s." %
                     acao.get("rotulo", ""), bool(r.alert))

    FOTO_DO_GRUPO = True
    FOTO_DO_CONTATO = True

    def foto_do_grupo(self, conversa_id):
        """Baixa a foto atual do grupo: (True, bytes) ou (False, texto)."""
        return self._baixar_foto(conversa_id, "Este grupo")

    def foto_do_contato(self, conversa_id):
        """Baixa a foto de perfil do contato: (True, bytes) ou (False,
        texto)."""
        return self._baixar_foto(conversa_id, "Este contato")

    def _baixar_foto(self, conversa_id, quem):
        async def ler():
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
            return await self.cliente.download_profile_photo(ent, file=bytes)
        try:
            dados = self._executar(ler(), 40)
        except ErroPrivacidade:
            return False, "Sem conexão com o Telegram."
        except Exception as e:
            log.info("foto de perfil: %s", type(e).__name__)
            return False, "Não consegui baixar a foto."
        if not dados:
            return False, "%s não tem foto (ou ela não está visível)." % quem
        return True, bytes(dados)

    def detalhes_do_grupo(self, conversa_id):
        async def ler():
            from telethon.tl import functions, types as T
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
            gente = []
            async for u in self.cliente.iter_participants(ent, limit=500):
                papel = type(getattr(u, "participant", None)).__name__
                gente.append({
                    "id": str(u.id), "nome": nome_de(u),
                    "telefone": ("+" + u.phone) if getattr(u, "phone", None)
                    else "", "usuario": ("@" + u.username)
                    if getattr(u, "username", None) else "",
                    "admin": "Admin" in papel or "Creator" in papel,
                    "dono": "Creator" in papel, "eu": bool(
                        getattr(u, "is_self", False))})
            gente.sort(key=lambda x: (not x["dono"], not x["admin"],
                                      x["nome"].lower()))
            sobre = ""
            try:
                if isinstance(ent, T.Channel):
                    cheio = await self.cliente(
                        functions.channels.GetFullChannelRequest(ent))
                else:
                    cheio = await self.cliente(
                        functions.messages.GetFullChatRequest(ent.id))
                sobre = cheio.full_chat.about or ""
            except Exception:
                pass
            direitos = getattr(ent, "admin_rights", None)
            return {
                "nome": nome_de(ent), "descricao": sobre, "dono": "",
                "criado_em": ent.date.timestamp() if getattr(
                    ent, "date", None) else 0.0,
                "anuncio": bool(getattr(getattr(
                    ent, "default_banned_rights", None), "send_messages",
                    False)),
                "trancado": bool(getattr(getattr(
                    ent, "default_banned_rights", None), "change_info",
                    False)), "comunidade": False,
                "da_comunidade": False,
                "sou_admin": bool(getattr(ent, "creator", False) or direitos),
                "participantes": gente}
        return self._sincrono(ler(), 40)

    def previa_do_convite(self, msg, acao):
        return self._sincrono(self._previa(acao), 25) or {
            "erro": "O Telegram não respondeu."}

    async def _previa(self, acao):
        from telethon.tl import functions, types as T
        try:
            if acao.get("modo") == "convite":
                r = await self.cliente(functions.messages.CheckChatInviteRequest(
                    acao["codigo"]))
                tipo_da_resposta = type(r).__name__
                if isinstance(r, T.ChatInviteAlready):
                    return {"nome": nome_de(getattr(r, "chat", None)),
                            "membros": 0, "descricao": "",
                            "ja_participa": True}
                # ChatInvite traz o titulo; ChatInvitePeek (canal que da para
                # espiar sem entrar) traz so o `chat`: nada daqui pode
                # supor um campo que a resposta nao tenha
                nome = getattr(r, "title", None) or \
                    nome_de(getattr(r, "chat", None)) or "este grupo ou canal"
                membros = getattr(r, "participants_count", None)
                if membros is None:
                    membros = getattr(getattr(r, "chat", None),
                                      "participants_count", 0)
                return {"nome": nome, "membros": int(membros or 0),
                        "descricao": getattr(r, "about", "") or "",
                        "ja_participa": False,
                        "tipo": "canal" if getattr(r, "broadcast", False)
                        or (tipo_da_resposta == "ChatInvitePeek"
                            and getattr(getattr(r, "chat", None),
                                        "broadcast", False))
                        else ""}
            ent = await self.cliente.get_entity(acao["usuario"])
            if isinstance(ent, T.User):
                # nao e grupo nem canal: a janela abre a conversa (e, num
                # robo ainda nao iniciado, oferece iniciar)
                return {"pessoa": True, "robo": bool(ent.bot),
                        "nome": nome_de(ent) or acao["usuario"]}
            return {"nome": nome_de(ent), "membros": int(
                getattr(ent, "participants_count", 0) or 0), "descricao": "",
                "ja_participa": bool(not getattr(ent, "left", True))}
        except Exception as e:
            # o texto do erro diz qual campo faltou (um AttributeError so com
            # o tipo nao dizia nada); o codigo do convite nao entra no log
            log.warning("prévia do convite falhou: %s: %s (modo %s)",
                        type(e).__name__, e, acao.get("modo"),
                        exc_info=isinstance(e, (AttributeError, TypeError,
                                                 KeyError)))
            return {"erro": motivo_do_convite(e)}

    def entrar_no_grupo(self, msg, acao):
        return self._sincrono(self._entrar(acao), 30) or (
            False, "O Telegram não respondeu.")

    async def _entrar(self, acao):
        from telethon import errors
        from telethon.tl import functions
        try:
            if acao.get("modo") == "convite":
                await self.cliente(functions.messages.ImportChatInviteRequest(
                    acao["codigo"]))
            else:
                ent = await self.cliente.get_entity(acao["usuario"])
                await self.cliente(functions.channels.JoinChannelRequest(ent))
        except errors.InviteRequestSentError:
            return True, ("O pedido para entrar foi enviado. Um "
                          "administrador precisa aprovar.")
        except errors.UserAlreadyParticipantError:
            return False, "Você já está neste grupo ou canal."
        except Exception as e:
            log.warning("entrar falhou: %s", type(e).__name__)
            return False, ("O Telegram não deixou entrar (%s)." %
                           type(e).__name__)
        self._agendar(self._atualizar_conversas())
        return True, "Você entrou."

    def administrar_grupo(self, conversa_id, acao, valor=None):
        resposta = self._sincrono(
            self._administrar(conversa_id, acao, valor), 45)
        return resposta or (False, "O Telegram não respondeu.")

    async def _administrar(self, cid, acao, valor):
        from telethon.tl import functions, types as T
        try:
            ent = await self.cliente.get_entity(self._chat_id(cid))
            peer = await self.cliente.get_input_entity(ent)
            canal = isinstance(ent, T.Channel)
            if acao == "nome":
                if canal:
                    await self.cliente(functions.channels.EditTitleRequest(
                        ent, valor))
                else:
                    await self.cliente(
                        functions.messages.EditChatTitleRequest(
                            ent.id, valor))
                return True, "Nome do grupo mudado."
            if acao == "descricao":
                await self.cliente(functions.messages.EditChatAboutRequest(
                    peer, valor))
                return True, "Descrição do grupo mudada."
            if acao in ("anuncio", "trancado"):
                atuais = getattr(ent, "default_banned_rights", None)
                flags = {k: v for k, v in (atuais.to_dict().items()
                                           if atuais else [])
                         if isinstance(v, bool)}
                flags["send_messages" if acao == "anuncio"
                      else "change_info"] = bool(valor)
                await self.cliente(
                    functions.messages.EditChatDefaultBannedRightsRequest(
                        peer, T.ChatBannedRights(until_date=None, **flags)))
                if acao == "anuncio":
                    return True, ("Agora só administradores enviam "
                                  "mensagens." if valor else
                                  "Agora todos enviam mensagens.")
                return True, ("Agora só administradores editam o grupo."
                              if valor else "Agora todos editam o grupo.")
            if acao == "adicionar":
                texto = str(valor).strip()
                digitos = "".join(c for c in texto if c.isdigit())
                if texto.startswith("id:") and digitos:
                    alvo = int(digitos)       # contato escolhido na lista
                else:
                    alvo = texto if texto.startswith("@") else (
                        "+" + digitos if digitos else "")
                if not alvo:
                    return False, "Digite @usuário ou o telefone com país."
                usuario = await self.cliente.get_entity(alvo)
                if canal:
                    await self.cliente(functions.channels.InviteToChannelRequest(
                        ent, [usuario]))
                else:
                    await self.cliente(functions.messages.AddChatUserRequest(
                        ent.id, usuario, fwd_limit=50))
                return True, "Participante adicionado."
            if acao in ("remover", "promover", "rebaixar"):
                usuario = await self.cliente.get_entity(int(valor))
                if acao == "remover":
                    await self.cliente.kick_participant(ent, usuario)
                    return True, "Participante removido."
                if acao == "promover":
                    await self.cliente.edit_admin(
                        ent, usuario, is_admin=True, change_info=True,
                        delete_messages=True, ban_users=True,
                        invite_users=True, pin_messages=True)
                    return True, "Agora é administrador."
                await self.cliente.edit_admin(ent, usuario, is_admin=False)
                return True, "Deixou de ser administrador."
            if acao in ("link", "revogar_link"):
                convite = await self.cliente(
                    functions.messages.ExportChatInviteRequest(
                        peer, legacy_revoke_permanent=(
                            True if acao == "revogar_link" else None)))
                return True, convite.link
            if acao == "sair":
                await self.cliente.delete_dialog(ent)
                return True, "Você saiu do grupo."
        except Exception as e:
            log.warning("administrar grupo (%s) falhou: %s", acao,
                        type(e).__name__)
            return False, "O Telegram não aceitou (%s)." % type(e).__name__
        return False, "Ação desconhecida."

    def administrar_canal(self, conversa_id, acao, valor=None):
        resposta = self._sincrono(
            self._administrar_canal(conversa_id, acao, valor), 45)
        return resposta or (False, "O Telegram não respondeu.")

    async def _administrar_canal(self, cid, acao, valor):
        from telethon.tl import functions, types as T
        try:
            ent = await self.cliente.get_entity(self._chat_id(cid))
            peer = await self.cliente.get_input_entity(ent)
            if acao == "silenciar":
                await self.cliente(functions.account.UpdateNotifySettingsRequest(
                    peer=T.InputNotifyPeer(peer=peer),
                    settings=T.InputPeerNotifySettings(
                        mute_until=2 ** 31 - 1 if valor else 0)))
                return True, ("Canal silenciado." if valor
                              else "Som do canal reativado.")
            if acao == "deixar_de_seguir":
                if isinstance(ent, T.Channel):
                    await self.cliente(functions.channels.LeaveChannelRequest(
                        peer))
                else:
                    await self.cliente.delete_dialog(ent)
                return True, "Você deixou de seguir o canal."
        except Exception as e:
            log.warning("administrar canal (%s) falhou: %s", acao,
                        type(e).__name__)
            return False, "O Telegram não aceitou (%s)." % type(e).__name__
        return False, "Ação desconhecida."

    CRIA = ("grupo", "canal")

    def criar_conversa(self, tipo, nome, descricao="", participantes=(),
                       topicos=False):
        return self._sincrono(
            self._criar(tipo, nome, descricao, participantes, topicos),
            60) or (False, "O Telegram não respondeu.", "")

    async def _criar(self, tipo, nome, descricao, participantes, topicos):
        from telethon import utils
        from telethon.tl import functions
        grupo = tipo == "grupo"
        try:
            r = await self.cliente(functions.channels.CreateChannelRequest(
                title=nome, about=descricao, broadcast=not grupo,
                megagroup=grupo, forum=True if grupo and topicos else None))
            canal = r.chats[0]
        except Exception as e:
            log.warning("criar %s falhou: %s", tipo, type(e).__name__)
            return False, ("O Telegram não deixou criar (%s)." %
                           type(e).__name__), ""
        faltaram = []
        if participantes:
            alvos = []
            for texto in participantes:
                alvo = texto if texto.startswith("@") else (
                    m.normalizar_telefone(texto) or "")
                try:
                    alvos.append(await self.cliente.get_input_entity(alvo))
                except Exception:
                    faltaram.append(texto)
            if alvos:
                try:
                    await self.cliente(functions.channels.InviteToChannelRequest(
                        canal, alvos))
                except Exception as e:
                    log.info("convite aos participantes falhou (%s)",
                             type(e).__name__)
                    faltaram = list(participantes)
        cid = str(utils.get_peer_id(canal))
        self._entidades[cid] = utils.get_input_peer(canal)
        try:
            await self._atualizar_conversas()
        except Exception:
            log.info("lista de conversas nao atualizou depois de criar")
        log.info("%s criado pelo Aurora Social", tipo)
        aviso = ""
        if faltaram:
            aviso = (" Não consegui adicionar: %s." % ", ".join(faltaram))
        return True, aviso.strip(), (
            id_do_topico(cid, TOPICO_GERAL) if grupo and topicos else cid)

    PODE_CRIAR_TOPICO = True

    def criar_topico(self, conversa_id, titulo):
        return self._sincrono(self._criar_topico(conversa_id, titulo),
                              60) or (False, "O Telegram não respondeu.", "")

    async def _criar_topico(self, conversa_id, titulo):
        from telethon.tl import functions, types
        chat = separar_topico(conversa_id)[0]
        titulo = " ".join((titulo or "").split())[:128]
        if not titulo:
            return False, "Escreva o nome do tópico.", ""
        try:
            ent = await self._entidade(chat)
            r = await self.cliente(functions.messages.CreateForumTopicRequest(
                peer=ent, title=titulo))
        except Exception as e:
            nome = type(e).__name__
            texto = str(e).upper()
            log.warning("criar tópico falhou: %s", nome)
            if "ADMIN" in texto or "RIGHT" in texto or "FORBIDDEN" in texto:
                return False, ("Você não tem permissão para criar tópicos "
                               "neste grupo."), ""
            if "FORUM" in texto or "TOPIC" in texto:
                return False, ("Este grupo não está dividido em tópicos, ou "
                               "o Telegram recusou o nome."), ""
            return False, "O Telegram não deixou criar o tópico (%s)." % nome, ""
        topico = None
        for u in getattr(r, "updates", []):
            msg = getattr(u, "message", None)
            if isinstance(getattr(msg, "action", None),
                          types.MessageActionTopicCreate):
                topico = msg.id
                break
        try:
            await self._atualizar_conversas()
        except Exception:
            log.info("lista de conversas nao atualizou depois do topico")
        log.info("tópico criado pelo Aurora Social")
        return True, "", (id_do_topico(chat, topico) if topico else "")

    @staticmethod
    def _canal_silenciado(cheio):
        try:
            ate = cheio.full_chat.notify_settings.mute_until
        except AttributeError:
            return False
        if not ate:
            return False
        ate = ate.timestamp() if hasattr(ate, "timestamp") else float(ate)
        return ate > time.time()

    def detalhes_do_canal(self, conversa_id):
        async def ler():
            from telethon.tl import functions
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
            cheio = await self.cliente(
                functions.channels.GetFullChannelRequest(ent))
            direitos = getattr(ent, "admin_rights", None)
            usuario = getattr(ent, "username", None)
            participa = not getattr(ent, "left", False)
            return {
                "nome": nome_de(ent), "descricao": cheio.full_chat.about or "",
                "seguidores": int(cheio.full_chat.participants_count or 0),
                "verificado": bool(getattr(ent, "verified", False)),
                "participa": participa,
                "silenciado": self._canal_silenciado(cheio), "papel": (
                    "dono" if getattr(ent, "creator", False) else
                    "administrador" if direitos else
                    "seguidor" if participa else
                    "você não segue este canal"),
                "criado_em": ent.date.timestamp() if getattr(
                    ent, "date", None) else 0.0,
                "link": ("https://t.me/" + usuario) if usuario else "",
                "sou_admin": bool(getattr(ent, "creator", False) or direitos)}
        return self._sincrono(ler(), 30)

    def administrar_canal(self, conversa_id, acao, valor=None):
        resposta = self._sincrono(
            self._administrar_canal(conversa_id, acao, valor), 45)
        return resposta or (False, "O Telegram não respondeu.")

    async def _administrar_canal(self, cid, acao, valor):
        from telethon.tl import functions
        from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
        try:
            ent = await self.cliente.get_entity(self._chat_id(cid))
            if acao == "silenciar":
                ate = 2 ** 31 - 1 if valor else 0
                peer = await self.cliente.get_input_entity(ent)
                await self.cliente(
                    functions.account.UpdateNotifySettingsRequest(
                        peer=InputNotifyPeer(peer=peer),
                        settings=InputPeerNotifySettings(mute_until=ate)))
                return True, ("Canal silenciado." if valor
                              else "Som do canal reativado.")
            if acao == "deixar_de_seguir":
                await self.cliente.delete_dialog(ent)
                self._agendar(self._atualizar_conversas())
                return True, "Você deixou de seguir o canal."
        except Exception as e:
            log.warning("administrar canal (%s) falhou: %s", acao,
                        type(e).__name__)
            return False, "O Telegram não aceitou (%s)." % type(e).__name__
        return False, "Ação desconhecida."

    JANELA_EDICAO = 48 * 3600     # o Telegram deixa editar por 48 horas

    def editar_mensagem(self, msg, texto):
        self._agendar(self._editar(msg, texto))

    async def _editar(self, msg, texto):
        try:
            ent = await self._entidade(msg.conversa_id)
            await self.cliente.edit_message(ent, int(msg.id), texto)
        except Exception as e:
            log.warning("edição falhou: %s", type(e).__name__)
            self._avisar("Não consegui editar a mensagem (%s)." %
                         type(e).__name__, False)
            return
        x = self.banco.mensagem(self.conta.id, msg.conversa_id, msg.id)
        if x is None:
            return
        x.texto = texto
        m.atualizar_extras(x, editada=True)
        self.banco.salvar_mensagens([x])
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, msg.conversa_id, x, "editada"))

    # ----------------------------------------------------------- historias
    async def _atualizar_historias(self):
        """Busca as historias de quem voce segue e as guarda como mensagens
        da "conversa" de cada pessoa; as que sumiram saem. Nunca levanta."""
        try:
            await self._buscar_historias()
        except Exception as e:
            log.info("historias do Telegram indisponiveis (%s)",
                     type(e).__name__)

    async def _buscar_historias(self):
        from telethon import utils
        from telethon.tl import functions, types as tipos
        pares, proximo, estado = [], None, None
        for _ in range(5):
            r = await self.cliente(functions.stories.GetAllStoriesRequest(
                next=proximo, state=estado))
            if not hasattr(r, "peer_stories"):
                return                      # nada novo, ou sem suporte
            usuarios = {u.id: u for u in getattr(r, "users", [])}
            canais = {c.id: c for c in getattr(r, "chats", [])}
            pares += [(ps, usuarios, canais) for ps in r.peer_stories]
            if not getattr(r, "has_more", False):
                break
            proximo, estado = True, r.state
        eu = None
        atuais, novas = {}, []
        for ps, usuarios, canais in pares:
            pid = utils.get_peer_id(ps.peer)
            ent = usuarios.get(getattr(ps.peer, "user_id", None)) or \
                canais.get(getattr(ps.peer, "channel_id", None))
            meu = bool(getattr(ent, "is_self", False) or
                       getattr(ent, "self", False))
            nome = "Você" if meu else (nome_de(ent) or str(pid))
            itens = [s for s in ps.stories if isinstance(s, tipos.StoryItem)]
            if not itens:
                continue
            sid = PREFIXO_STATUS + str(pid)
            lidas = getattr(ps, "max_read_id", 0) or 0
            msgs = [mensagem_de_historia(self.conta.id, sid, s, nome, pid)
                    for s in itens]
            for x in msgs:
                x.minha = x.minha or meu
            conv = m.Conversa(
                conta_id=self.conta.id, id=sid,
                nome="Meu status" if meu else "Histórias de " + nome,
                servico=self.servico, tipo="status",
                nao_lidas=0 if meu else len(
                    [s for s in itens if s.id > lidas]),
                data=max(x.data for x in msgs))
            try:
                self._entidades[str(pid)] = await \
                    self.cliente.get_input_entity(ps.peer)
            except Exception:
                pass
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens(msgs)
            atuais[sid] = {x.id for x in msgs}
            novas.append(conv)
            self._conversas[sid] = conv
        # o que sumiu (expirou ou foi apagado) sai do computador tambem
        mudou = bool(novas)
        for sid in [c.id for c in list(self._conversas.values())
                    if c.tipo == "status"]:
            if sid not in atuais:
                self.banco.apagar_conversa(self.conta.id, sid, 0)
                self._conversas.pop(sid, None)
                mudou = True
                continue
            velhas = [(self.conta.id, sid, x.id) for x in
                      self.banco.mensagens(self.conta.id, sid, 10 ** 4)
                      if x.id not in atuais[sid]]
            if velhas:
                self.banco.apagar_mensagens(velhas)
        self._historias_em = time.time()
        if mudou:
            self.barramento.publicar(ev.ConversasAtualizadas(
                self.conta.id, sorted(self._conversas.values(),
                                      key=lambda c: -c.data)))

    PODE_PUBLICAR_STATUS = True

    def publicar_status(self, texto, anexo=None, publico="contatos",
                        mencoes=()):
        """Publica uma historia (foto ou video, com a legenda). `publico`:
        "contatos" ou "todos"."""
        if anexo is None:
            self._avisar("No Telegram a história precisa de foto ou vídeo.",
                         False)
            return
        self._agendar(self._publicar_historia(texto, anexo, publico))

    async def _publicar_historia(self, texto, anexo, publico):
        from telethon.tl import functions, types as tipos
        try:
            arquivo = await self.cliente.upload_file(anexo.caminho)
            if anexo.tipo == m.FOTO:
                media = tipos.InputMediaUploadedPhoto(file=arquivo)
            else:
                media = tipos.InputMediaUploadedDocument(
                    file=arquivo, mime_type=anexo.mime or "video/mp4",
                    attributes=[tipos.DocumentAttributeVideo(
                        duration=anexo.segundos, w=anexo.largura or 720,
                        h=anexo.altura or 1280, supports_streaming=True)])
            regra = tipos.InputPrivacyValueAllowAll() if publico == "todos" \
                else tipos.InputPrivacyValueAllowContacts()
            await self.cliente(functions.stories.SendStoryRequest(
                peer=tipos.InputPeerSelf(), media=media,
                privacy_rules=[regra], caption=texto or None,
                random_id=int.from_bytes(os.urandom(8), "big", signed=True),
                period=86400))
        except Exception as e:
            nome = type(e).__name__
            log.warning("publicar historia falhou: %s", nome)
            premium = "premium" in str(e).lower()
            self._avisar("Não consegui publicar a história: %s." % (
                "o Telegram pede uma conta Premium para isso" if premium
                else _motivo(e)), False)
            return
        log.info("historia publicada")
        self._avisar("História publicada.", False)
        await self._atualizar_historias()

    async def _ao_historia(self, evento):
        """Uma historia nova (ou mudou): atualiza, no maximo a cada poucos
        segundos."""
        if time.time() - self._historias_em >= ATUALIZAR_HISTORIAS_A_CADA:
            await self._atualizar_historias()

    async def _midia_da_historia(self, msg):
        """A midia da historia, no formato que o download espera."""
        import types as tipos_py
        from telethon.tl import functions
        ent = await self._entidade(msg.conversa_id[len(PREFIXO_STATUS):])
        r = await self.cliente(functions.stories.GetStoriesByIDRequest(
            peer=ent, id=[int(msg.id)]))
        itens = [s for s in getattr(r, "stories", []) if hasattr(s, "media")]
        if not itens:
            return None
        _, _, tamanho, mime = dados_da_midia_de_historia(itens[0].media)
        return tipos_py.SimpleNamespace(
            media=itens[0].media,
            file=tipos_py.SimpleNamespace(mime_type=mime, size=tamanho))

    async def _ver_historias(self, sid):
        """Marca as historias da pessoa como vistas (ela fica sabendo)."""
        from telethon.tl import functions
        ent = await self._entidade(sid[len(PREFIXO_STATUS):])
        ids = [int(x.id) for x in self.banco.mensagens(
            self.conta.id, sid, 10 ** 4) if not x.minha]
        if ids:
            await self.cliente(functions.stories.ReadStoriesRequest(
                peer=ent, max_id=max(ids)))
        conv = self._conversas.get(sid)
        if conv is not None:
            conv.nao_lidas = 0
        self.banco.atualizar_conversa(self.conta.id, sid, nao_lidas=0)

    def responder_status(self, mensagem, texto):
        """Resposta em particular a uma historia: vai para a conversa com
        quem a publicou, citando a historia."""
        if mensagem.minha:
            return
        self._agendar(self._responder_historia(mensagem, texto))

    async def _responder_historia(self, msg, texto):
        from telethon.tl import functions, types as tipos
        try:
            ent = await self._entidade(msg.conversa_id[len(PREFIXO_STATUS):])
            await self.cliente(functions.messages.SendMessageRequest(
                peer=ent, message=texto,
                random_id=int.from_bytes(os.urandom(8), "big", signed=True),
                reply_to=tipos.InputReplyToStory(peer=ent,
                                                 story_id=int(msg.id))))
        except Exception as e:
            log.warning("resposta a historia falhou: %s", type(e).__name__)
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, msg.conversa_id, texto, _motivo(e),
                devolver_texto=True))

    PODE_ENVIAR_LOCALIZACAO = True

    def enviar_localizacao(self, conversa_id, latitude, longitude):
        self._agendar(self._enviar_localizacao(conversa_id, latitude,
                                               longitude))

    async def _enviar_localizacao(self, cid, latitude, longitude):
        from telethon.tl import types as tipos
        try:
            ent = await self._entidade(cid)
            enviada = await self.cliente.send_message(
                ent, reply_to=self._resposta_em(cid, ""),
                file=tipos.InputMediaGeoPoint(
                    tipos.InputGeoPoint(latitude, longitude)))
        except Exception as e:
            log.warning("enviar localização falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar a localização (%s)." % _motivo(e),
                         False)
            return
        await self._registrar_enviada(enviada, cid)

    PODE_FIXAR = True

    def fixar_mensagem(self, mensagem, fixar, segundos=0):
        self._agendar(self._fixar_mensagem(mensagem, fixar))

    async def _fixar_mensagem(self, msg, fixar):
        try:
            ent = await self._entidade(msg.conversa_id)
            if fixar:
                await self.cliente.pin_message(ent, int(msg.id), notify=False)
            else:
                await self.cliente.unpin_message(ent, int(msg.id))
        except Exception as e:
            log.warning("fixar mensagem falhou: %s", type(e).__name__)
            self._avisar("Não consegui %s a mensagem (%s)." % (
                "fixar" if fixar else "desafixar", _motivo(e)), False)
            return
        x = self.banco.mensagem(self.conta.id, msg.conversa_id, msg.id)
        if x is not None:
            m.atualizar_extras(x, fixada=bool(fixar))
            self.banco.salvar_mensagens([x])
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, msg.conversa_id, x, "fixada", "Você"))

    async def _ao_fixar(self, evento):
        """Fixada ou desafixada em outro aparelho ou por outra pessoa. O mesmo
        aviso vem do que se fez aqui: sem mudanca, nada a dizer."""
        from telethon import utils
        from telethon.tl import types as tipos
        try:
            peer = getattr(evento, "peer", None) or \
                tipos.PeerChannel(evento.channel_id)
            cid = str(utils.get_peer_id(peer))
            for id_ in evento.messages:
                x = self.banco.mensagem(self.conta.id, cid, str(id_))
                if x is None or m.extras_de(x)["fixada"] == bool(evento.pinned):
                    continue
                m.atualizar_extras(x, fixada=bool(evento.pinned))
                self.banco.salvar_mensagens([x])
                self.barramento.publicar(ev.MensagemAtualizada(
                    self.conta.id, cid, x, "fixada"))
        except Exception:
            log.exception("fixação de mensagem no Telegram")

    def fixadas_no_servico(self, conversa_id):
        try:
            return self._executar(self._ler_fixadas(conversa_id))
        except Exception:
            log.info("não consegui ler as mensagens fixadas do Telegram")
            return None

    async def _ler_fixadas(self, cid):
        from telethon.tl import types as tipos
        ent = await self._entidade(cid)
        achadas = await self.cliente.get_messages(
            ent, limit=100, filter=tipos.InputMessagesFilterPinned)
        ids, fora = set(), []
        for msg in achadas:
            ids.add(str(msg.id))
            x = self.banco.mensagem(self.conta.id, cid, str(msg.id))
            if x is None:
                nova = converter(msg, self.conta.id, cid)
                if nova is not None:
                    fora.append(m.atualizar_extras(nova, fixada=True))
            elif not m.extras_de(x)["fixada"]:
                m.atualizar_extras(x, fixada=True)
                self.banco.salvar_mensagens([x])
        for x in self.banco.mensagens_fixadas(self.conta.id, cid):
            if x.id not in ids:
                m.atualizar_extras(x, fixada=False)
                self.banco.salvar_mensagens([x])
        return fora

    PODE_ENVIAR_CONTATOS = True

    def enviar_contatos(self, conversa_id, contatos):
        self._agendar(self._enviar_contatos(conversa_id, list(contatos)))

    async def _enviar_contatos(self, cid, contatos):
        """Um cartao por mensagem: o Telegram nao junta varios numa so."""
        from telethon.tl import types as tipos
        for nome, telefone in contatos:
            try:
                ent = await self._entidade(cid)
                enviada = await self.cliente.send_message(
                    ent, reply_to=self._resposta_em(cid, ""),
                    file=tipos.InputMediaContact(
                        phone_number=telefone, first_name=nome[:64],
                        last_name="", vcard=""))
            except Exception as e:
                log.warning("enviar contato falhou: %s", type(e).__name__)
                self._avisar("Não consegui enviar o contato %s (%s)." % (
                    nome, _motivo(e)), False)
                continue
            await self._registrar_enviada(enviada, cid)

    PODE_CRIAR_ENQUETE = True

    def criar_enquete(self, conversa_id, pergunta, opcoes, multipla,
                      anonima=True):
        self._agendar(self._criar_enquete(
            conversa_id, pergunta, list(opcoes), multipla, anonima))

    async def _criar_enquete(self, cid, pergunta, opcoes, multipla, anonima):
        from telethon.tl import types as tipos

        def texto(t):
            return tipos.TextWithEntities(text=t, entities=[])
        try:
            ent = await self._entidade(cid)
            poll = tipos.Poll(
                id=0, question=texto(pergunta), hash=0,
                answers=[tipos.PollAnswer(text=texto(o), option=bytes([i]))
                         for i, o in enumerate(opcoes)],
                multiple_choice=bool(multipla),
                public_voters=not anonima)
            enviada = await self.cliente.send_message(
                ent, file=tipos.InputMediaPoll(poll=poll))
        except Exception as e:
            log.warning("criar enquete falhou: %s", type(e).__name__)
            self._avisar("Não consegui criar a enquete (%s)." % _motivo(e),
                         False)
            return
        await self._registrar_enviada(enviada, cid)

    PODE_VOTAR = True

    def votar_enquete(self, mensagem, escolhas):
        self._agendar(self._votar_enquete(mensagem, escolhas))

    def atualizar_enquete(self, mensagem):
        self._agendar(self._atualizar_enquete(mensagem))

    async def _votar_enquete(self, msg, escolhas):
        from telethon.tl import functions
        enq = m.enquete_de(msg)
        try:
            if not enq or not enq["ids"]:
                raise ValueError("enquete sem opções")
            ent = await self._entidade(msg.conversa_id)
            await self.cliente(functions.messages.SendVoteRequest(
                peer=ent, msg_id=int(msg.id),
                options=[bytes.fromhex(enq["ids"][i]) for i in escolhas]))
        except Exception as e:
            log.warning("voto em enquete falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar o voto (%s)." %
                         type(e).__name__, False)
            return
        await self._atualizar_enquete(msg, avisar=False, quem="Você")

    async def _atualizar_enquete(self, msg, avisar=True, quem=""):
        """Busca de novo a mensagem da enquete para ter o resultado atual."""
        try:
            ent = await self._entidade(msg.conversa_id)
            atual = await self.cliente.get_messages(ent, ids=int(msg.id))
            novo = enquete_do_telegram(atual)
            if not novo:
                return
        except Exception as e:
            log.warning("atualizar enquete falhou: %s", type(e).__name__)
            if avisar:
                self._avisar("Não consegui atualizar a enquete (%s)." %
                             type(e).__name__, False)
            return
        self._guardar_enquete(msg.conversa_id, msg.id, novo, quem)

    def _guardar_enquete(self, cid, mid, enquete, quem=""):
        x = self.banco.mensagem(self.conta.id, cid, mid)
        if x is None:
            return
        m.atualizar_extras(x, enquete=enquete)
        self.banco.salvar_mensagens([x])
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, cid, x, "enquete", quem))

    async def _ao_enquete(self, evento):
        """Alguem votou (ou a enquete foi encerrada)."""
        try:
            x = self.banco.mensagem_da_enquete(self.conta.id,
                                               evento.poll_id)
            if x is None:
                return
            enq = m.enquete_de(x)
            antes = m.votantes_da_enquete(enq)
            poll = getattr(evento, "poll", None)
            if poll is not None:
                enq["encerrada"] = bool(getattr(poll, "closed", False))
            aplicar_resultados(enq, getattr(evento, "results", None))
            # o Telegram nao diz quem votou: so avisa que alguem votou
            self._guardar_enquete(
                x.conversa_id, x.id, enq,
                "alguém" if m.votantes_da_enquete(enq) > antes else "")
        except Exception:
            log.exception("erro ao tratar voto em enquete")

    PODE_REAGIR = True

    def reagir(self, mensagem, emoji):
        self._agendar(self._reagir(mensagem, emoji))

    async def _reagir(self, msg, emoji):
        from telethon import errors
        from telethon.tl import functions, types as tipos
        try:
            if msg.conversa_id.startswith(PREFIXO_STATUS):
                ent = await self._entidade(
                    msg.conversa_id[len(PREFIXO_STATUS):])
                await self.cliente(functions.stories.SendReactionRequest(
                    peer=ent, story_id=int(msg.id),
                    reaction=tipos.ReactionEmoji(emoticon=emoji)
                    if emoji else tipos.ReactionEmpty()))
            else:
                ent = await self._entidade(msg.conversa_id)
                await self.cliente(functions.messages.SendReactionRequest(
                    peer=ent, msg_id=int(msg.id),
                    reaction=[tipos.ReactionEmoji(emoticon=emoji)]
                    if emoji else []))
        except errors.ReactionInvalidError:
            self._avisar("O Telegram não aceita este emoji como reação "
                         "nesta conversa.", False)
            return
        except Exception as e:
            log.warning("reação falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar a reação (%s)." %
                         type(e).__name__, False)
            return
        x = self.banco.mensagem(self.conta.id, msg.conversa_id, msg.id)
        if x is None:
            return
        reacoes = [y for y in m.extras_de(x)["reacoes"]
                   if not y.get("minha")]
        if emoji:
            reacoes.append({"id": "eu", "quem": "Você", "emoji": emoji,
                            "minha": True})
        m.atualizar_extras(x, reacoes=reacoes)
        self.banco.salvar_mensagens([x])
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, msg.conversa_id, x, "reacao", "Você", emoji))

    async def _ao_reacoes(self, evento):
        """Reacoes de outras pessoas (e a minha, feita em outro aparelho)."""
        try:
            cid = self._id_do_peer(evento.peer)
            x = self.banco.mensagem(self.conta.id, cid, str(evento.msg_id))
            if x is None:
                return
            antigas = {(r.get("id"), r.get("emoji"))
                       for r in m.extras_de(x)["reacoes"]}
            reacoes = []
            recentes = getattr(evento.reactions, "recent_reactions", None) \
                or []
            for r in recentes:
                emoji = getattr(r.reaction, "emoticon", "")
                if not emoji:
                    continue
                if r.my:
                    reacoes.append({"id": "eu", "quem": "Você",
                                    "emoji": emoji, "minha": True})
                    continue
                pid = getattr(r.peer_id, "user_id", 0)
                try:
                    quem = nome_de(await self.cliente.get_entity(r.peer_id))
                except Exception:
                    quem = ""
                reacoes.append({"id": str(pid), "quem": quem or "alguém",
                                "emoji": emoji})
            if not recentes:
                # grupos grandes: o Telegram so manda a contagem
                for r in getattr(evento.reactions, "results", []):
                    emoji = getattr(r.reaction, "emoticon", "")
                    if emoji:
                        reacoes.append({"id": "n" + emoji, "emoji": emoji,
                                        "quem": "%d pessoa%s" % (
                                            r.count,
                                            "" if r.count == 1 else "s")})
            novas = {(r.get("id"), r.get("emoji")) for r in reacoes}
            if novas == antigas:
                return
            m.atualizar_extras(x, reacoes=reacoes)
            self.banco.salvar_mensagens([x])
            nova = [r for r in reacoes
                    if (r.get("id"), r.get("emoji")) not in antigas]
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, cid, x, "reacao",
                nova[0]["quem"] if nova else "",
                nova[0]["emoji"] if nova else ""))
        except Exception:
            log.exception("erro ao tratar reações")

    @staticmethod
    def _id_do_peer(peer):
        from telethon import utils
        return str(utils.get_peer_id(peer))

    SAI_DE_GRUPO = True

    def sair_do_grupo(self, conversa_id):
        """Sai do grupo (no Telegram, sair apaga tambem o historico da
        conta)."""
        entidade = self._entidades.get(conversa_id)
        if entidade is None:
            return False
        self._agendar(self.cliente.delete_dialog(entidade))
        return True

    async def _resolver_mencoes(self, mensagens):
        """Acha o id e o nome de quem foi mencionado por @usuario (com cache;
        poucas buscas por vez, para nao irritar o limite do Telegram)."""
        buscas = 0
        for x in mensagens:
            extras = m.extras_de(x)
            mudou = False
            for men in extras["mencoes"]:
                usuario = men.get("usuario")
                if not usuario or men.get("id"):
                    continue
                if usuario not in self._usuarios:
                    if buscas >= LIMITE_BUSCAS_POR_VEZ:
                        continue
                    buscas += 1
                    self._usuarios[usuario] = await self._buscar_usuario(
                        usuario)
                dados = self._usuarios.get(usuario)
                if dados:
                    men.update(dados)
                    mudou = True
            if mudou:
                m.guardar_extras(x, extras["links"], extras["botoes"],
                                 extras["mencoes"])

    async def _buscar_usuario(self, usuario):
        try:
            ent = await self.cliente.get_entity(usuario)
        except Exception as e:
            log.info("não achei um @usuario mencionado (%s; %d letras, "
                     "só ASCII: %s, termina em bot: %s)",
                     type(e).__name__, len(usuario), usuario.isascii(),
                     usuario.lower().endswith("bot"))
            return None
        nome = nome_de(ent)
        if nome == "@" + usuario:
            nome = ""
        return {"id": str(ent.id), "nome": nome}

    async def _conversas_de_topicos(self, d, grupo):
        """Conversas dos topicos de um grupo com topicos, ou [] se o
        Telegram nao deu a lista (o grupo fica como uma conversa so)."""
        from telethon.tl import functions
        try:
            r = await self.cliente(functions.messages.GetForumTopicsRequest(
                peer=d.input_entity, offset_date=None, offset_id=0,
                offset_topic=0, limit=100))
        except Exception as e:
            log.info("topicos do grupo indisponiveis (%s)", type(e).__name__)
            return []
        datas = {x.id: x.date for x in getattr(r, "messages", [])}
        conversas = []
        for t in r.topics:
            if not hasattr(t, "title"):
                continue            # ForumTopicDeleted
            cid = id_do_topico(grupo.id, t.id)
            data = datas.get(getattr(t, "top_message", 0))
            c = m.Conversa(
                conta_id=self.conta.id, id=cid,
                nome=nome_do_topico(grupo.nome, t.title),
                servico=self.servico, tipo="grupo",
                nao_lidas=int(getattr(t, "unread_count", 0) or 0),
                data=data.timestamp() if data else grupo.data,
                lidas_ate=grupo.lidas_ate, arquivada=grupo.arquivada,
                fixada=bool(getattr(t, "pinned", False)),
                silenciada_ate=grupo.silenciada_ate,
                somente_leitura=grupo.somente_leitura or bool(
                    getattr(t, "closed", False)))
            self._conversas[cid] = c
            self._entidades[cid] = d.input_entity
            conversas.append(c)
        return conversas

    async def _conversa_do_topico(self, chat, grupo_nome, topico):
        """Conversa de um topico que ainda nao se conhece (topico novo)."""
        from telethon.tl import functions
        cid = id_do_topico(chat, topico)
        conv = self._conversas.get(cid)
        if conv is not None:
            return conv
        titulo = "Geral" if topico == TOPICO_GERAL else ""
        try:
            ent = await self._entidade(str(chat))
            r = await self.cliente(functions.messages.GetForumTopicsByIDRequest(
                peer=ent, topics=[topico]))
            titulo = next((t.title for t in r.topics
                           if hasattr(t, "title")), titulo)
        except Exception as e:
            log.info("titulo do topico indisponivel (%s)", type(e).__name__)
        conv = m.Conversa(self.conta.id, cid,
                          nome_do_topico(grupo_nome, titulo), self.servico,
                          "grupo")
        self._conversas[cid] = conv
        self._entidades[cid] = self._entidades.get(str(chat))
        return conv

    PODE_COMENTAR = True

    def comentarios_de(self, conversa_id, post_id, resumo=""):
        """Abre os comentarios de um post de canal: (True, "", Conversa) ou
        (False, texto, None). Os comentarios moram no grupo de discussao do
        canal, numa conversa propria (`canal#c<post>`, escondida da lista
        como as de topicos) que le e responde a mensagem do post la."""
        try:
            return self._executar(self._comentarios_de(
                str(conversa_id), int(post_id), resumo))
        except Exception as e:
            log.warning("comentários não abertos: %s: %s",
                        type(e).__name__, str(e)[:120])
            return False, "Este post não aceita comentários.", None

    async def _comentarios_de(self, canal, post, resumo):
        from telethon.tl import functions
        ent = await self._entidade(canal)
        r = await self.cliente(functions.messages.GetDiscussionMessageRequest(
            peer=ent, msg_id=post))
        if not r.messages:
            return False, "Este post não tem grupo de comentários.", None
        topo = r.messages[0]
        grupo = await self.cliente.get_input_entity(topo.peer_id)
        cid = "%s%sc%d" % (canal, SEPARADOR_TOPICO, post)
        nome = ("Comentários de %s" % resumo) if resumo \
            else "Comentários do post"
        conv = m.Conversa(self.conta.id, cid, nome, self.servico, "grupo")
        self._conversas[cid] = conv
        self._entidades[cid] = grupo
        if not hasattr(self, "_topo_dos_comentarios"):
            self._topo_dos_comentarios = {}
        self._topo_dos_comentarios[cid] = int(topo.id)
        log.info("comentários do post %d: %d no grupo de discussão", post,
                 int(getattr(getattr(topo, "replies", None), "replies", 0)
                     or 0))
        return True, "", conv

    def _resposta_em(self, conversa_id, resposta_a):
        """A que mensagem a nova responde: a escolhida ou, na conversa de um
        topico (fora o Geral), o proprio topico, que e onde ela vai cair; nos
        comentarios de um post, a mensagem do post no grupo de discussao."""
        if resposta_a:
            return int(resposta_a)
        topo = getattr(self, "_topo_dos_comentarios", {}).get(conversa_id)
        if topo:
            return topo
        topico = separar_topico(conversa_id)[1]
        return topico if topico > TOPICO_GERAL else None

    def _chat_id(self, conversa_id):
        """Id numerico do chat de uma conversa (a de um topico e do grupo)."""
        return int(separar_topico(conversa_id)[0])

    async def _entidade(self, conversa_id):
        ent = self._entidades.get(conversa_id)
        if ent is None:
            chat = separar_topico(conversa_id)[0]
            ent = self._entidades.get(chat)
            if ent is None:
                ent = await self.cliente.get_input_entity(int(chat))
                self._entidades[chat] = ent
            self._entidades[conversa_id] = ent
        return ent

    # ---------------------------------------------------------- mensagens
    def carregar_mensagens(self, conversa_id, limite=50):
        self._agendar(self._carregar(conversa_id, limite))

    async def _carregar(self, conversa_id, limite):
        if conversa_id.startswith(PREFIXO_STATUS):
            self.barramento.publicar(ev.MensagensCarregadas(
                self.conta.id, conversa_id,
                self.banco.mensagens(self.conta.id, conversa_id, 10 ** 4)))
            return
        ent = await self._entidade(conversa_id)
        conv = self._conversas.get(conversa_id)
        lidas_ate = conv.lidas_ate if conv else 0
        nome = conv.nome if conv else ""
        msgs = []
        topico = separar_topico(conversa_id)[1]
        topo = getattr(self, "_topo_dos_comentarios", {}).get(conversa_id)
        if topo:
            fonte = self.cliente.iter_messages(ent, limit=limite,
                                               reply_to=topo)
        elif topico > TOPICO_GERAL:
            fonte = self.cliente.iter_messages(ent, limit=limite,
                                               reply_to=topico)
        else:
            fonte = self.cliente.iter_messages(
                ent, limit=limite * 5 if topico else limite)
        vieram = servico_ou_outro = 0
        async for msg in fonte:
            vieram += 1
            if topico == TOPICO_GERAL and topico_da_mensagem(msg) != topico:
                servico_ou_outro += 1
                continue            # de outro topico: nao entra no Geral
            x = converter(msg, self.conta.id, conversa_id, lidas_ate, nome)
            if x is None:
                servico_ou_outro += 1
            else:
                msgs.append(x)
                if len(msgs) >= limite:
                    break
        msgs.reverse()
        await self._resolver_mencoes(msgs)
        self.banco.salvar_mensagens(msgs)
        log.info("mensagens carregadas: %d (o servidor mandou %d, total dele "
                 "%s, de serviço ou outro tópico %d, chat %s)", len(msgs),
                 vieram, getattr(fonte, "total", "?"), servico_ou_outro,
                 type(ent).__name__)
        self.barramento.publicar(
            ev.MensagensCarregadas(self.conta.id, conversa_id, msgs))

    suporta_busca_global = True

    def buscar_global(self, texto, modo="tudo", filtro="qualquer", limite=50,
                      espera=60, cursor=None):
        """A busca do aplicativo do Telegram: pessoas, bots, grupos e canais
        (nas conversas da conta e publicos), mensagens de todas as conversas
        (com filtro de tipo) e posts publicos de canais. Devolve um
        busca_global.ResultadoGlobal. `cursor`: o `proximo` de um resultado
        anterior, para trazer a pagina seguinte de mensagens e posts (as
        pessoas, grupos e canais vem todos de uma vez)."""
        from telethon import errors
        if self._loop is None or self._loop.is_closed() or \
                self.cliente is None:
            raise RuntimeError("A conta do Telegram não está conectada.")
        try:
            return asyncio.run_coroutine_threadsafe(
                self._buscar_global(texto, modo, filtro, limite, cursor),
                self._loop).result(timeout=espera)
        except errors.FloodWaitError as e:
            raise RuntimeError("O Telegram pediu para esperar %d segundos "
                               "antes de buscar de novo." % e.seconds)
        except (asyncio.TimeoutError, TimeoutError):
            raise RuntimeError("O Telegram não respondeu a tempo.")
        except Exception as e:
            log.info("busca global falhou: %r", e)
            raise RuntimeError("Não consegui buscar no Telegram (%s)." %
                               type(e).__name__)

    async def _buscar_global(self, texto, modo, filtro, limite, cursor=None):
        from telethon import errors
        from aurora_social.nucleo import busca_global as bg
        r = bg.ResultadoGlobal()
        continuando = cursor is not None
        cursor = cursor or {}
        proximo = {}
        if modo in ("tudo", "chats") and texto and not continuando:
            try:
                r.chats = await self._buscar_chats(texto)
            except errors.FloodWaitError:
                raise
            except Exception as e:
                log.info("busca de conversas falhou: %r", e)
                r.avisos.append("Não consegui buscar pessoas, grupos e "
                                "canais.")
        if modo in ("tudo", "mensagens") and (
                not continuando or cursor.get("mensagens")):
            r.mensagens, proximo["mensagens"] = await self._buscar_mensagens(
                texto, filtro, limite, cursor.get("mensagens"))
        if modo in ("tudo", "posts") and texto and (
                not continuando or cursor.get("posts")):
            try:
                r.posts, proximo["posts"] = await self._buscar_posts(
                    texto, limite, cursor.get("posts"))
            except errors.FloodWaitError:
                raise
            except Exception as e:
                log.info("busca de posts publicos falhou: %r", e)
                if modo == "posts":
                    r.avisos.append("O Telegram não fez a busca de posts "
                                    "públicos agora (%s). Ela tem limite "
                                    "por dia." % type(e).__name__)
        r.proximo = {k: v for k, v in proximo.items() if v} or None
        log.info("busca global: %d conversas, %d mensagens, %d posts "
                 "(%s); mais: %s", len(r.chats), len(r.mensagens),
                 len(r.posts), "página seguinte" if continuando
                 else "primeira página",
                 ", ".join(sorted(r.proximo)) if r.proximo else "não")
        return r

    async def _buscar_chats(self, texto):
        """Pessoas, bots, grupos e canais: os da conta e os publicos."""
        from telethon import utils
        from telethon.tl import functions, types as T
        from aurora_social.nucleo import busca_global as bg
        r = await self.cliente(functions.contacts.SearchRequest(
            q=texto, limit=30))
        entidades = {}
        for e in list(r.users) + list(r.chats):
            entidades[utils.get_peer_id(e)] = e
        meus = {utils.get_peer_id(p) for p in r.my_results}
        vistos, saida = set(), []
        for peer in list(r.my_results) + list(r.results):
            pid = utils.get_peer_id(peer)
            ent = entidades.get(pid)
            if pid in vistos or ent is None:
                continue
            vistos.add(pid)
            cid = str(pid)
            bot = bool(getattr(ent, "bot", False))
            if isinstance(ent, T.Channel):
                tipo = "grupo" if getattr(ent, "megagroup", False) or \
                    getattr(ent, "gigagroup", False) else "canal"
            elif isinstance(ent, T.Chat):
                tipo = "grupo"
            else:
                tipo = "privada"
            conv = self._conversas.get(cid) or m.Conversa(
                self.conta.id, cid, nome_de(ent) or "Sem nome", self.servico,
                tipo, somente_leitura=somente_leitura_do_telegram(ent))
            try:
                self._entidades.setdefault(cid, utils.get_input_peer(ent))
            except Exception:
                pass
            saida.append(bg.ResultadoChat(
                conv, getattr(ent, "username", "") or "",
                int(getattr(ent, "participants_count", 0) or 0),
                pid in meus or cid in self._conversas, bot))
        return saida

    async def _buscar_mensagens(self, texto, filtro, limite, cursor=None):
        """Mensagens de todas as conversas da conta, no servidor, uma pagina
        por vez. Devolve ([(Mensagem, Conversa)], cursor da seguinte ou
        None)."""
        from telethon.tl import functions, types as T
        from aurora_social.nucleo import busca_global as bg
        nome = bg.filtro_do_telegram(filtro)
        filtro_tl = getattr(T, nome)() if nome else T.InputMessagesFilterEmpty()
        taxa, par, ultimo_id = cursor or (0, T.InputPeerEmpty(), 0)
        r = await self.cliente(functions.messages.SearchGlobalRequest(
            q=texto or "", filter=filtro_tl, min_date=None, max_date=None,
            offset_rate=taxa, offset_peer=par, offset_id=ultimo_id,
            limit=limite))
        return await self._pagina_de_achados(r, limite)

    async def _buscar_posts(self, texto, limite, cursor=None):
        """Posts publicos de canais, mesmo de canais que a conta nao segue,
        uma pagina por vez. Devolve (achados, cursor da seguinte ou None)."""
        from telethon.tl import functions, types as T
        taxa, par, ultimo_id = cursor or (0, T.InputPeerEmpty(), 0)
        r = await self.cliente(functions.channels.SearchPostsRequest(
            offset_rate=taxa, offset_peer=par, offset_id=ultimo_id,
            limit=limite, query=texto))
        return await self._pagina_de_achados(r, limite)

    async def _pagina_de_achados(self, r, limite):
        """Converte uma pagina de mensagens do servidor e calcula o cursor da
        seguinte: o mesmo que o Telethon usa (taxa da resposta, conversa e id
        da ultima mensagem). Sem cursor quando a pagina veio menor que o
        pedido ou nao e uma fatia."""
        from telethon import utils
        from telethon.tl import types as T
        entidades = {}
        for e in list(getattr(r, "users", [])) + list(
                getattr(r, "chats", [])):
            entidades[utils.get_peer_id(e)] = e
        achados, ultima = [], None
        for msg in getattr(r, "messages", []):
            if isinstance(msg, T.MessageEmpty):
                continue
            try:
                msg._finish_init(self.cliente, entidades, None)
            except Exception:
                pass
            ultima = msg
            par = await self._achado_de_mensagem(
                msg, entidades.get(utils.get_peer_id(msg.peer_id)))
            if par is not None:
                achados.append(par)
        proximo = None
        if ultima is not None and not isinstance(r, T.messages.Messages) \
                and len(getattr(r, "messages", [])) >= limite:
            entrada = getattr(ultima, "input_chat", None)
            if entrada is None:
                try:
                    entrada = utils.get_input_peer(
                        entidades[utils.get_peer_id(ultima.peer_id)])
                except Exception:
                    entrada = T.InputPeerEmpty()
            proximo = (int(getattr(r, "next_rate", 0) or 0), entrada,
                       ultima.id)
        return achados, proximo

    async def _achado_de_mensagem(self, msg, chat=None):
        """(Mensagem, Conversa) de uma mensagem devolvida pela busca. A
        conversa que a conta ainda nao tem e criada so na resposta: ela so
        passa a existir de verdade quando a pessoa a abre (adotar_conversa)."""
        from telethon import utils
        try:
            cid = str(utils.get_peer_id(msg.peer_id))
            conv = self._conversas.get(cid)
            if conv is None:
                if chat is None:
                    chat = await msg.get_chat()
                conv = m.Conversa(
                    self.conta.id, cid, nome_de(chat) or "Sem nome",
                    self.servico,
                    "canal" if getattr(msg, "is_channel", False) and
                    not getattr(msg, "is_group", False) else
                    "grupo" if getattr(msg, "is_group", False)
                    else "privada",
                    data=msg.date.timestamp() if msg.date else 0.0,
                    somente_leitura=somente_leitura_do_telegram(chat))
                try:
                    if chat is not None:
                        entrada = utils.get_input_peer(chat)
                    else:
                        entrada = await self.cliente.get_input_entity(
                            msg.peer_id)
                    self._entidades.setdefault(cid, entrada)
                except Exception:
                    pass
            x = converter(msg, self.conta.id, cid, conv.lidas_ate, conv.nome)
            return (x, conv) if x is not None else None
        except Exception:
            log.exception("resultado da busca global")
            return None

    def adotar_conversa(self, conv):
        """A conversa achada pela busca passa a fazer parte da conta (a
        pessoa vai abri-la)."""
        self._conversas.setdefault(conv.id, conv)

    def entrar_em_conversa(self, conversa_id):
        """Entra no grupo ou canal publico. Devolve (ok, texto)."""
        return self._sincrono(self._entrar_em(conversa_id), 30) or (
            False, "O Telegram não respondeu.")

    async def _entrar_em(self, conversa_id):
        from telethon import errors
        from telethon.tl import functions
        try:
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.channels.JoinChannelRequest(ent))
        except errors.InviteRequestSentError:
            return True, ("O pedido para entrar foi enviado. Um "
                          "administrador precisa aprovar.")
        except errors.UserAlreadyParticipantError:
            return False, "Você já está neste grupo ou canal."
        except Exception as e:
            log.warning("entrar falhou: %s", type(e).__name__)
            return False, ("O Telegram não deixou entrar (%s)." %
                           type(e).__name__)
        self._agendar(self._atualizar_conversas())
        return True, "Você entrou."

    def buscar_mais_antigas(self, conversa_id, quantas):
        if conversa_id.startswith(PREFIXO_STATUS):
            return "Esta conversa não tem mensagens mais antigas para buscar."
        x = self.banco.mensagem_mais_antiga(self.conta.id, conversa_id)
        try:
            ancora = int(x.id) if x is not None else 0
        except ValueError:
            ancora = 0
        self._agendar(self._carregar_antigas(conversa_id, quantas, ancora))
        return ""

    async def _carregar_antigas(self, conversa_id, limite, ancora):
        """As `limite` anteriores a mensagem `ancora` (0: as mais novas)."""
        msgs = []
        try:
            ent = await self._entidade(conversa_id)
            conv = self._conversas.get(conversa_id)
            lidas_ate = conv.lidas_ate if conv else 0
            nome = conv.nome if conv else ""
            topico = separar_topico(conversa_id)[1]
            topo = getattr(self, "_topo_dos_comentarios", {}).get(conversa_id)
            if topo:
                fonte = self.cliente.iter_messages(
                    ent, limit=limite, offset_id=ancora, reply_to=topo)
            elif topico > TOPICO_GERAL:
                fonte = self.cliente.iter_messages(
                    ent, limit=limite, offset_id=ancora, reply_to=topico)
            else:
                fonte = self.cliente.iter_messages(
                    ent, limit=limite * 5 if topico else limite,
                    offset_id=ancora)
            async for msg in fonte:
                if topico == TOPICO_GERAL and \
                        topico_da_mensagem(msg) != topico:
                    continue
                x = converter(msg, self.conta.id, conversa_id, lidas_ate, nome)
                if x is not None:
                    msgs.append(x)
                    if len(msgs) >= limite:
                        break
            msgs.reverse()
            await self._resolver_mencoes(msgs)
            self.banco.salvar_mensagens(msgs)
        except Exception:
            log.warning("mensagens mais antigas não carregadas", exc_info=True)
            self.barramento.publicar(ev.MaisAntigas(
                self.conta.id, conversa_id, 0,
                "Não consegui buscar as mensagens mais antigas."))
            return
        log.info("mensagens mais antigas carregadas: %d", len(msgs))
        self.barramento.publicar(ev.MaisAntigas(
            self.conta.id, conversa_id, len(msgs), "" if msgs else
            "Esta conversa não tem mensagens mais antigas."))

    def baixar_arquivo(self, msg, base, progresso, cancelado):
        if self._loop is None or self._loop.is_closed() or \
                self.cliente is None:
            raise ErroMidia("Sem conexão com o Telegram.")
        futuro = asyncio.run_coroutine_threadsafe(
            self._baixar(msg, base, progresso, cancelado), self._loop)
        return futuro.result()

    async def _baixar(self, msg, base, progresso, cancelado):
        if msg.conversa_id.startswith(PREFIXO_STATUS):
            original = await self._midia_da_historia(msg)
        else:
            ent = await self._entidade(msg.conversa_id)
            original = await self.cliente.get_messages(ent, ids=int(msg.id))
        if original is None or not getattr(original, "media", None):
            raise ErroMidia("O Telegram não tem mais a mídia desta mensagem.")
        arquivo = getattr(original, "file", None)
        caminho = armazem.com_extensao(base, armazem.extensao(
            getattr(arquivo, "mime_type", ""), msg.tipo, msg.nome_arquivo))
        parcial = caminho + ".parte"

        def andamento(feito, total):
            if cancelado():
                raise DownloadCancelado()
            if total:
                progresso(int(feito * 100 / total))
        tamanho = int(getattr(arquivo, "size", 0) or 0)
        try:
            progresso(0)
            inicio = time.perf_counter()
            if tamanho >= 2 * PARTE_DOWNLOAD:
                await self._baixar_em_partes(original, parcial, tamanho,
                                             andamento)
            else:
                await self.cliente.download_media(
                    original, file=parcial, progress_callback=andamento)
            gasto = max(time.perf_counter() - inicio, 0.001)
            log.info("mídia do Telegram: %s em %.1fs (%.2f MB/s)",
                     m.tamanho_legivel(tamanho), gasto,
                     tamanho / 1048576 / gasto)
            if cancelado():
                raise DownloadCancelado()
            os.replace(parcial, caminho)
        except (DownloadCancelado, ErroMidia):
            raise
        except Exception as e:
            log.warning("download falhou: %s", type(e).__name__)
            raise ErroMidia("O Telegram não entregou a mídia (%s)."
                            % type(e).__name__)
        finally:
            if os.path.exists(parcial):
                os.remove(parcial)
        progresso(100)
        return caminho

    async def _baixar_em_partes(self, original, destino, tamanho, andamento):
        """Varios trechos em andamento juntos: o trabalhador i baixa as
        partes i, i+N, i+2N... e grava cada uma na posicao certa."""
        n = DOWNLOADS_PARALELOS
        total = (tamanho + PARTE_DOWNLOAD - 1) // PARTE_DOWNLOAD
        feitos = [0]
        with open(destino, "wb") as f:
            f.truncate(tamanho)
        f = open(destino, "r+b")
        try:
            async def trabalhador(i):
                limite = (total - i + n - 1) // n
                if limite <= 0:
                    return
                k = 0
                async for dados in self.cliente.iter_download(
                        original.media, offset=i * PARTE_DOWNLOAD,
                        stride=n * PARTE_DOWNLOAD, chunk_size=PARTE_DOWNLOAD,
                        request_size=PARTE_DOWNLOAD, limit=limite,
                        file_size=tamanho):
                    f.seek((i + k * n) * PARTE_DOWNLOAD)
                    f.write(dados)
                    k += 1
                    feitos[0] += len(dados)
                    andamento(feitos[0], tamanho)
            tarefas = [asyncio.ensure_future(trabalhador(i))
                       for i in range(n)]
            try:
                await asyncio.gather(*tarefas)
            except BaseException:
                for t in tarefas:
                    t.cancel()
                raise
        finally:
            f.close()

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        self._agendar(self._enviar(conversa_id, texto, resposta_a, mencoes))

    # ------------------------------------------------ mensagens agendadas
    PODE_AGENDAR = True

    # encaminhar de verdade: o Telegram mostra "Encaminhada de ..."
    PODE_ENCAMINHAR_ORIGINAL = True

    def encaminhar_original(self, conversa_id, origem_conversa_id, msg_id):
        self._agendar(self._encaminhar_original(conversa_id,
                                                origem_conversa_id, msg_id))

    async def _encaminhar_original(self, conversa_id, origem_id, msg_id):
        inicio = time.perf_counter()
        try:
            destino = await self._entidade(conversa_id)
            origem = await self._entidade(origem_id)
            enviada = await self.cliente.forward_messages(
                destino, int(msg_id), origem)
            if isinstance(enviada, (list, tuple)):
                enviada = enviada[0]
        except Exception as e:
            log.warning("encaminhar falhou: %s", type(e).__name__)
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, "", _motivo(e),
                devolver_texto=False))
            return
        log.info("mensagem encaminhada em %.2fs", time.perf_counter() - inicio)
        await self._registrar_enviada(enviada, conversa_id)

    def agendar_texto(self, conversa_id, texto, quando, resposta_a="",
                      mencoes=None):
        return self._sincrono(
            self._agendar_texto(conversa_id, texto, quando, resposta_a,
                                mencoes), 30) or (
            False, "O Telegram não respondeu. A mensagem não foi agendada.")

    async def _agendar_texto(self, conversa_id, texto, quando, resposta_a,
                             mencoes):
        try:
            ent = await self._entidade(conversa_id)
            enviar, entidades = await self._com_mencoes(texto, mencoes)
            await self.cliente.send_message(
                ent, enviar, schedule=quando.astimezone(),
                reply_to=self._resposta_em(conversa_id, resposta_a),
                link_preview=previa_links.LIGADAS["enviar"],
                **({"formatting_entities": entidades} if entidades else {}))
        except Exception as e:
            log.warning("agendar falhou: %s", type(e).__name__)
            return False, _motivo(e)
        log.info("mensagem agendada (%d caracteres)", len(texto))
        return True, ""

    def agendar_arquivo(self, conversa_id, anexo, legenda, quando,
                        resposta_a="", mencoes=None):
        # o envio do arquivo para o Telegram pode demorar: tempo largo
        return self._sincrono(
            self._agendar_arquivo(conversa_id, anexo, legenda, quando,
                                  resposta_a, mencoes), 3600) or (
            False, "O Telegram não respondeu. O arquivo não foi agendado.")

    async def _agendar_arquivo(self, conversa_id, anexo, legenda, quando,
                               resposta_a, mencoes):
        try:
            ent = await self._entidade(conversa_id)
            texto_legenda, entidades = await self._com_mencoes(legenda,
                                                               mencoes)
            await self.cliente.send_file(
                ent, anexo.caminho, caption=texto_legenda or None,
                schedule=quando.astimezone(),
                reply_to=self._resposta_em(conversa_id, resposta_a),
                force_document=anexo.tipo == m.DOCUMENTO,
                **_extras_do_anexo(anexo, entidades))
        except Exception as e:
            log.warning("agendar %s falhou: %s", anexo.tipo, type(e).__name__)
            return False, _motivo(e)
        log.info("%s agendado (%d bytes)", anexo.tipo, anexo.tamanho)
        return True, ""

    def agendadas(self, conversa_id):
        resposta = self._sincrono(self._agendadas(conversa_id), 30)
        if resposta is None:
            raise RuntimeError("O Telegram não respondeu.")
        return resposta

    async def _agendadas(self, conversa_id):
        from telethon.tl import functions
        ent = await self._entidade(conversa_id)
        r = await self.cliente(functions.messages.GetScheduledHistoryRequest(
            peer=ent, hash=0))
        itens = []
        for msg in getattr(r, "messages", None) or []:
            data = getattr(msg, "date", None)
            if data is None:
                continue
            texto = getattr(msg, "message", "") or ""
            if getattr(msg, "media", None) is not None:
                from aurora_social.nucleo import agendamento as ag
                texto = ag.com_midia(_rotulo_da_midia(msg), texto)
            itens.append({"id": int(msg.id), "texto": texto,
                          "quando": data.astimezone().replace(tzinfo=None)})
        itens.sort(key=lambda x: (x["quando"], x["id"]))
        log.info("mensagens agendadas da conversa: %d", len(itens))
        return itens

    def cancelar_agendadas(self, conversa_id, ids):
        return self._sincrono(self._cancelar_agendadas(conversa_id, ids),
                              30) or (False, "O Telegram não respondeu.")

    async def _cancelar_agendadas(self, conversa_id, ids):
        from telethon.tl import functions
        try:
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.DeleteScheduledMessagesRequest(
                peer=ent,
                id=[int(i) for i in ids]))
        except Exception as e:
            log.warning("cancelar agendada falhou: %s", type(e).__name__)
            return False, _motivo(e)
        return True, ""

    def mudar_horario_agendada(self, conversa_id, id_, quando):
        return self._sincrono(
            self._mudar_horario_agendada(conversa_id, id_, quando), 30) or (
            False, "O Telegram não respondeu.")

    async def _mudar_horario_agendada(self, conversa_id, id_, quando):
        from telethon.tl import functions
        try:
            ent = await self._entidade(conversa_id)
            await self.cliente(functions.messages.EditMessageRequest(
                peer=ent, id=int(id_),
                schedule_date=quando.astimezone()))
        except Exception as e:
            log.warning("mudar o horário da agendada falhou: %s",
                        type(e).__name__)
            return False, _motivo(e)
        return True, ""

    async def _com_mencoes(self, texto, mencoes):
        """(texto, entidades): quem tem @usuario vira '@usuario' no texto; os
        demais viram mencao por entidade, que o Telegram mostra como o nome."""
        if not mencoes:
            return texto, None
        from telethon.tl import types
        entidades = []

        def trocar(men):
            return men.get("usuario") or "@" + men.get("nome", "")
        novo, posicoes = nucleo_mencoes.aplicar(texto, mencoes, trocar)
        for i, f, men in posicoes:
            if men.get("usuario"):
                continue
            try:
                usuario = await self.cliente.get_input_entity(int(men["id"]))
            except Exception:
                log.info("não consegui mencionar alguém sem @usuario")
                continue
            comeco = len(novo[:i].encode("utf-16-le")) // 2
            tamanho = len(novo[i:f].encode("utf-16-le")) // 2
            entidades.append(types.InputMessageEntityMentionName(
                comeco, tamanho, usuario))
        return novo, entidades or None

    async def _enviar(self, conversa_id, texto, resposta_a, mencoes=None):
        inicio = time.perf_counter()
        try:
            ent = await self._entidade(conversa_id)
            enviar, entidades = await self._com_mencoes(texto, mencoes)
            enviada = await self.cliente.send_message(
                ent, enviar, reply_to=self._resposta_em(
                    conversa_id, resposta_a),
                link_preview=previa_links.LIGADAS["enviar"],
                **({"formatting_entities": entidades} if entidades else {}))
        except Exception as e:
            log.warning("envio falhou: %s", type(e).__name__)
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto, _motivo(e)))
            return
        log.info("texto enviado em %.2fs", time.perf_counter() - inicio)
        await self._registrar_enviada(enviada, conversa_id)

    def enviar_arquivo(self, conversa_id, anexo, legenda="", resposta_a="",
                       mencoes=None, encaminhada=False):
        self._agendar(self._enviar_arquivo(conversa_id, anexo, legenda,
                                           resposta_a, mencoes))

    async def _enviar_arquivo(self, conversa_id, anexo, legenda,
                              resposta_a="", mencoes=None):
        from telethon.tl import types
        inicio = time.perf_counter()
        try:
            ent = await self._entidade(conversa_id)
            texto_legenda, entidades = await self._com_mencoes(legenda,
                                                               mencoes)
            extra = _extras_do_anexo(anexo, entidades)
            ultimo = [-1]

            def andamento(feito, total):
                pct = int(feito * 100 / total) if total else 0
                if pct != ultimo[0] and pct < 100:
                    ultimo[0] = pct
                    self.barramento.publicar(ev.ProgressoEnvio(
                        self.conta.id, conversa_id, pct))
            enviada = await self.cliente.send_file(
                ent, anexo.caminho, caption=texto_legenda or None,
                reply_to=self._resposta_em(conversa_id, resposta_a),
                force_document=anexo.tipo == m.DOCUMENTO,
                progress_callback=andamento, **extra)
            self.barramento.publicar(ev.ProgressoEnvio(
                self.conta.id, conversa_id, 100))
        except Exception as e:
            log.warning("envio de %s falhou: %s (%s)", anexo.tipo,
                        type(e).__name__, str(e)[:200])
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, legenda, _motivo(e),
                devolver_texto=False, tipo=anexo.tipo,
                nome_arquivo=anexo.nome))
            return
        log.info("%s enviado em %.2fs (%d bytes)", anexo.tipo,
                 time.perf_counter() - inicio, anexo.tamanho)
        await self._registrar_enviada(
            enviada, conversa_id,
            arquivo=(anexo.caminho, anexo.temporario))

    async def _registrar_enviada(self, enviada, conversa_id, arquivo=None):
        msg = converter(enviada, self.conta.id, conversa_id)
        if arquivo is not None and msg is not None:
            try:
                destino = armazem.guardar_enviada(msg, *arquivo)
                self.banco.registrar_midia(
                    msg.conta_id, msg.conversa_id, msg.id, msg.tipo,
                    destino, os.path.getsize(destino), time.time())
            except OSError:
                log.warning("não consegui guardar a cópia da mídia enviada",
                            exc_info=True)
        conv = self._conversas.get(conversa_id)
        if conv is None:
            # primeira mensagem de uma conversa nova (ex.: aberta por uma
            # mencao): passa a existir de verdade
            try:
                nome = nome_de(await self.cliente.get_entity(
                    self._chat_id(conversa_id)))
            except Exception:
                nome = ""
            conv = m.Conversa(self.conta.id, conversa_id, nome or "Sem nome",
                              self.servico, "privada", data=msg.data)
            self._conversas[conversa_id] = conv
            self.banco.salvar_conversas([conv])
        else:
            conv.data = msg.data
            self.banco.atualizar_conversa(self.conta.id, conversa_id,
                                          data=msg.data)
        self.banco.salvar_mensagens([msg])
        self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                 enviada_daqui=True))

    def marcar_como_lida(self, conversa_id):
        self._agendar(self._marcar_lida(conversa_id))

    def precisa_de_leitura(self, conversa_id):
        """No Telegram quem manda e o servidor: a contagem daqui pode estar
        defasada (canal, mensagem que chegou por outro caminho). Abrir a
        conversa sempre confirma a leitura; e um pedido barato."""
        return not conversa_id.startswith(PREFIXO_STATUS)

    async def _marcar_lida(self, conversa_id):
        if conversa_id.startswith(PREFIXO_STATUS):
            await self._ver_historias(conversa_id)
            return
        if conversa_id in getattr(self, "_topo_dos_comentarios", {}):
            return              # comentarios: nao ha o que marcar como lido
        ent = await self._entidade(conversa_id)
        topico = separar_topico(conversa_id)[1]
        conv = self._conversas.get(conversa_id)
        log.info("pedido de leitura ao Telegram: %s, %d não lidas aqui",
                 conv.tipo if conv is not None else "conversa desconhecida",
                 conv.nao_lidas if conv is not None else 0)
        if topico:
            # grupo com topicos: le-se um topico por vez
            await self._ler_topicos(ent, conversa_id, [topico])
        elif self._e_grupo_com_topicos(conversa_id):
            # o grupo inteiro (Marcar como lida na lista): cada topico com
            # pendencia, senao o celular continua com os topicos nao lidos
            await self._ler_topicos(ent, conversa_id, None)
            if self._pendencias.pop(conversa_id, (0, 0, False))[2]:
                from telethon.tl import functions, types as T
                await self.cliente(functions.messages.MarkDialogUnreadRequest(
                    peer=T.InputDialogPeer(ent), unread=False))
        else:
            mencoes, reacoes, marcada = self._pendencias.pop(
                conversa_id, (0, 0, False))
            # max_id=0 ("tudo") nem sempre pega em canal; os aplicativos
            # oficiais mandam o numero da ultima mensagem do servidor
            topo = await self._ultima_do_servidor(ent)
            await self.cliente.send_read_acknowledge(
                ent, max_id=topo, clear_mentions=True, clear_reactions=True)
            if marcada:
                # o ponto azul de "marcada como nao lida" so some com isto
                from telethon.tl import functions, types as T
                await self.cliente(functions.messages.MarkDialogUnreadRequest(
                    peer=T.InputDialogPeer(ent), unread=False))
            log.info("leitura confirmada ao Telegram (até a mensagem %d; "
                     "menções %d, reações %d, marcada como não lida: %s)",
                     topo, mencoes, reacoes, "sim" if marcada else "não")
            await self._conferir_leitura(ent)
        conv = self._conversas.get(conversa_id)
        if conv is not None:
            conv.nao_lidas = 0
        self.banco.atualizar_conversa(self.conta.id, conversa_id, nao_lidas=0)

    def _e_grupo_com_topicos(self, conversa_id):
        prefixo = conversa_id + SEPARADOR_TOPICO
        return any(c.startswith(prefixo) for c in list(self._conversas))

    async def _topicos_do_servidor(self, ent, topicos):
        """Topicos (ForumTopic) do servidor: os pedidos ou, com None, os
        primeiros 100 do grupo."""
        from telethon.tl import functions
        if topicos is None:
            r = await self.cliente(functions.messages.GetForumTopicsRequest(
                peer=ent, offset_date=None, offset_id=0, offset_topic=0,
                limit=100))
        else:
            r = await self.cliente(functions.messages.GetForumTopicsByIDRequest(
                peer=ent, topics=list(topicos)))
        return [t for t in getattr(r, "topics", []) if hasattr(t, "title")]

    async def _ler_topicos(self, ent, conversa_id, topicos):
        """Le topicos de um grupo com topicos ate a ultima mensagem de cada
        um no servidor, com mencoes e reacoes. topicos=None: todos os que
        tem algo pendente."""
        from telethon.tl import functions
        chat = separar_topico(conversa_id)[0]
        try:
            achados = await self._topicos_do_servidor(ent, topicos)
        except Exception as e:
            log.info("tópicos para a leitura: %s", type(e).__name__)
            achados = []
        if topicos is not None and not achados:
            # sem resposta do servidor: vale a ultima guardada aqui
            ultima = [x.id for x in self.banco.mensagens(
                self.conta.id, conversa_id, 1) if x.id.isdigit()]
            if ultima:
                await self.cliente(functions.messages.ReadDiscussionRequest(
                    peer=ent, msg_id=topicos[0],
                    read_max_id=int(ultima[-1])))
            log.info("leitura de tópico sem dados do servidor (última "
                     "guardada: %s)", ultima[-1] if ultima else "nenhuma")
            return
        lidos = 0
        for t in achados:
            pendente = (t.unread_count or t.unread_mentions_count or
                        t.unread_reactions_count)
            if topicos is None and not pendente:
                continue
            await self.cliente(functions.messages.ReadDiscussionRequest(
                peer=ent, msg_id=t.id, read_max_id=t.top_message))
            if t.unread_mentions_count:
                await self.cliente(functions.messages.ReadMentionsRequest(
                    peer=ent, top_msg_id=t.id))
            if t.unread_reactions_count:
                await self.cliente(functions.messages.ReadReactionsRequest(
                    peer=ent, top_msg_id=t.id))
            lidos += 1
            cid = id_do_topico(chat, t.id)
            conv = self._conversas.get(cid)
            if conv is not None:
                conv.nao_lidas = 0
            self.banco.atualizar_conversa(self.conta.id, cid, nao_lidas=0)
        log.info("leitura de tópicos confirmada ao Telegram (%d de %d)",
                 lidos, len(achados))
        await self._conferir_topicos(ent, chat, [t.id for t in achados if
                                                 topicos is not None or
                                                 t.unread_count])
        await self._conferir_grupo_de_topicos(ent)

    async def _conferir_topicos(self, ent, chat, ids):
        """Pergunta ao servidor como ficaram os topicos lidos. O Geral (1)
        que nao pegou com a leitura de topico e lido como o grupo: e o que
        ele e por baixo."""
        if not ids:
            return
        try:
            depois = await self._topicos_do_servidor(ent, ids)
        except Exception as e:
            log.info("conferência dos tópicos: %s", type(e).__name__)
            return
        for t in depois:
            if not t.unread_count:
                log.info("tópico %d lido no servidor (lido até %d, última %d)",
                         t.id, t.read_inbox_max_id, t.top_message)
                continue
            log.warning("tópico %d ainda com %d não lidas no servidor (lido "
                        "até %d, última %d)", t.id, t.unread_count,
                        t.read_inbox_max_id, t.top_message)
            if t.id == TOPICO_GERAL:
                try:
                    await self.cliente.send_read_acknowledge(
                        ent, max_id=t.top_message)
                    log.info("tópico Geral lido como o grupo")
                except Exception as e:
                    log.info("leitura do Geral como o grupo: %s",
                             type(e).__name__)

    async def _conferir_grupo_de_topicos(self, ent):
        """Com todos os topicos lidos, le tambem o grupo inteiro ate a ultima
        mensagem, mesmo que o servidor ja conte zero: ler um topico so gera o
        aviso de "topico lido", e aplicativos que mostram o grupo como uma
        conversa so (sem topicos, ou de terceiros) so entendem o de "grupo
        lido", que vem desta leitura."""
        from telethon.tl import functions, types as T
        try:
            r = await self.cliente(functions.messages.GetPeerDialogsRequest(
                peers=[T.InputDialogPeer(ent)]))
            d = r.dialogs[0]
            topicos = await self._topicos_do_servidor(ent, None)
        except Exception as e:
            log.info("conferência do grupo com tópicos: %s", type(e).__name__)
            return
        pendentes = [t.id for t in topicos if t.unread_count]
        log.info("grupo com tópicos no servidor: %d não lidas no grupo, lido "
                 "até %d, última %d, marcado como não lido: %s, mostrado como "
                 "mensagens: %s; tópicos com não lidas: %s",
                 d.unread_count, d.read_inbox_max_id, d.top_message,
                 "sim" if d.unread_mark else "não",
                 "sim" if getattr(d, "view_forum_as_messages", False)
                 else "não", ", ".join(map(str, pendentes)) or "nenhum")
        if pendentes:
            return          # ler o grupo esconderia o que ainda nao foi lido
        try:
            await self.cliente.send_read_acknowledge(ent, max_id=d.top_message)
            r = await self.cliente(functions.messages.GetPeerDialogsRequest(
                peers=[T.InputDialogPeer(ent)]))
            log.info("grupo com tópicos lido como um todo: agora %d não "
                     "lidas", r.dialogs[0].unread_count)
        except Exception as e:
            log.info("leitura do grupo com tópicos como um todo: %s",
                     type(e).__name__)

    async def _ultima_do_servidor(self, ent):
        """Numero da mensagem mais nova da conversa no servidor (0 se nao
        der para saber: ai vale o "tudo" do Telegram)."""
        try:
            msgs = await self.cliente.get_messages(ent, limit=1)
        except Exception as e:
            log.info("última mensagem para a leitura: %s", type(e).__name__)
            return 0
        return max((getattr(x, "id", 0) or 0 for x in msgs or []), default=0)

    async def _conferir_leitura(self, ent):
        """Pergunta ao servidor como ficou a conversa depois de ler, so para
        o log: se ainda ha nao lidas, a leitura nao pegou."""
        try:
            from telethon.tl import functions, types as T
            r = await self.cliente(functions.messages.GetPeerDialogsRequest(
                peers=[T.InputDialogPeer(ent)]))
            d = r.dialogs[0]
        except Exception as e:
            log.info("conferência da leitura: %s", type(e).__name__)
            return
        nivel = log.info if not d.unread_count else log.warning
        nivel("servidor depois da leitura: %d não lidas, lida até %d, "
              "última %d, menções %d, marcada como não lida: %s",
              d.unread_count, d.read_inbox_max_id, d.top_message,
              d.unread_mentions_count, "sim" if d.unread_mark else "não")

    # ------------------------------------------------- chamadas de voz
    @property
    def suporta_chamadas(self):
        return self._chamadas is not None and self._chamadas.pronta

    async def _iniciar_chamadas(self):
        from aurora_social.provedores.chamadas_telegram import (ChamadasTelegram,
                                                           disponivel)
        if not disponivel():
            log.info("py-tgcalls não instalado: sem chamadas de voz")
            return
        chamadas = ChamadasTelegram(self.cliente, self.conta.id,
                                    self.barramento, self._nome_da_conversa)
        chamadas.destino_video = self._destino_video
        if await chamadas.iniciar():
            self._chamadas = chamadas

    # ------------------------------ chat de voz e lives (experimental)
    def _notar_chat_de_voz(self, cid, entidade):
        """O Telegram marca `call_active` nos grupos e canais com chat de
        voz ou live em andamento (recurso experimental: so a lista usa)."""
        if getattr(entidade, "call_active", False):
            self._vozes_novas = getattr(self, "_vozes_novas", {})
            self._vozes_novas[cid] = bool(getattr(entidade, "broadcast",
                                                  False))

    def _publicar_chats_de_voz(self):
        for cid, ao_vivo in getattr(self, "_vozes_novas", {}).items():
            self.barramento.publicar(ev.ChatDeVozAtivo(
                self.conta.id, cid, True, ao_vivo))
        self._vozes_novas = {}

    @property
    def suporta_chat_de_voz(self):
        g = self._chamadas.grupo if self._chamadas is not None else None
        return g is not None and g.disponivel

    def _comando_de_chat_de_voz(self, nome_metodo, conversa_id, *args):
        chat = self._chat(conversa_id)
        if not self.suporta_chat_de_voz or chat is None or chat >= 0:
            self._avisar("O chat de voz não está disponível nesta conversa.")
            return
        self._agendar(getattr(self._chamadas.grupo, nome_metodo)(
            chat, *args))

    def entrar_chat_de_voz(self, conversa_id, microfone="", saida="",
                           criar=False):
        """`criar`: se ainda nao ha chat de voz, INICIA um (avisa os
        membros; a janela sempre pergunta antes)."""
        self._comando_de_chat_de_voz("entrar", conversa_id, microfone, saida,
                                     bool(criar))

    def camera_chat_de_voz(self, ligar, nome=""):
        if self.suporta_chat_de_voz:
            g = self._chamadas.grupo
            self._agendar(g.ligar_camera(nome) if ligar
                          else g.desligar_camera())

    def tela_chat_de_voz(self, acao, nome="", com_som=True):
        """acao: "ligar", "trocar" ou "parar"."""
        if not self.suporta_chat_de_voz:
            return
        g = self._chamadas.grupo
        if acao == "parar":
            self._agendar(g.parar_tela())
        elif acao == "trocar":
            self._agendar(g.trocar_tela(nome))
        else:
            self._agendar(g.compartilhar_tela(nome, bool(com_som)))

    def som_pc_chat_de_voz(self, ligar, saida=""):
        if self.suporta_chat_de_voz:
            g = self._chamadas.grupo
            self._agendar(g.compartilhar_som(saida) if ligar
                          else g.parar_som())

    def sair_chat_de_voz(self):
        if self.suporta_chat_de_voz:
            self._agendar(self._chamadas.grupo.sair())

    def silenciar_chat_de_voz(self, mudo):
        if self.suporta_chat_de_voz:
            self._agendar(self._chamadas.grupo.silenciar(bool(mudo)))

    def levantar_mao_chat_de_voz(self, sim):
        if self.suporta_chat_de_voz:
            self._agendar(self._chamadas.grupo.levantar_mao(bool(sim)))

    def trocar_dispositivos_chat_de_voz(self, microfone="", saida=""):
        if self.suporta_chat_de_voz:
            self._agendar(self._chamadas.grupo.trocar_dispositivos(
                microfone, saida))

    async def _nome_da_conversa(self, chat_id):
        conv = self._conversas.get(str(chat_id))
        if conv is not None and conv.nome:
            return conv.nome
        try:
            return nome_de(await self.cliente.get_entity(chat_id))
        except Exception:
            return ""

    def _chat(self, conversa_id):
        try:
            return int(conversa_id)
        except (TypeError, ValueError):
            return None

    def _comando_de_chamada(self, nome_metodo, conversa_id, *args):
        chat = self._chat(conversa_id)
        if not self.suporta_chamadas or chat is None or chat < 0:
            self._avisar("Chamadas de voz não estão disponíveis nesta "
                         "conversa.")
            return
        self._agendar(getattr(self._chamadas, nome_metodo)(chat, *args))

    def ligar(self, conversa_id, microfone="", saida="", video=False,
              camera=None):
        if video or camera is not None:
            self._comando_de_chamada("ligar", conversa_id, microfone, saida,
                                     video, camera)
        else:
            self._comando_de_chamada("ligar", conversa_id, microfone, saida)

    def atender_chamada(self, conversa_id, microfone="", saida="",
                        camera=None):
        if camera is not None:
            self._comando_de_chamada("atender", conversa_id, microfone,
                                     saida, camera)
        else:
            self._comando_de_chamada("atender", conversa_id, microfone,
                                     saida)

    @property
    def suporta_video(self):
        return self._chamadas is not None and self._chamadas.suporta_video

    def cameras(self):
        return self._chamadas.cameras() if self._chamadas is not None else []

    def ligar_camera(self, conversa_id, nome=""):
        self._comando_de_chamada("ligar_camera", conversa_id, nome)

    def desligar_camera(self, conversa_id):
        self._comando_de_chamada("desligar_camera", conversa_id)

    @property
    def suporta_som_pc(self):
        return self._chamadas is not None and self._chamadas.suporta_som_pc

    def telas(self):
        return self._chamadas.telas() if self._chamadas is not None else []

    def saidas_do_computador(self):
        return (self._chamadas.saidas_do_computador()
                if self._chamadas is not None else [])

    def compartilhar_tela(self, conversa_id, nome="", com_som=True):
        self._comando_de_chamada("compartilhar_tela", conversa_id, nome,
                                 com_som)

    def parar_tela(self, conversa_id):
        self._comando_de_chamada("parar_tela", conversa_id)

    def trocar_tela(self, conversa_id, nome):
        self._comando_de_chamada("trocar_tela", conversa_id, nome)

    def compartilhar_som(self, conversa_id, saida=""):
        self._comando_de_chamada("compartilhar_som", conversa_id, saida)

    def parar_som(self, conversa_id):
        self._comando_de_chamada("parar_som", conversa_id)

    def definir_destino_video(self, destino):
        self._destino_video = destino
        if self._chamadas is not None:
            self._chamadas.destino_video = destino

    def encerrar_chamada(self, conversa_id):
        self._comando_de_chamada("encerrar", conversa_id)

    def recusar_chamada_em_espera(self, conversa_id):
        self._comando_de_chamada("recusar_espera", conversa_id)

    def aceitar_chamada_em_espera(self, conversa_id, microfone="", saida="",
                                  camera=None):
        self._comando_de_chamada("aceitar_espera", conversa_id, microfone,
                                 saida, camera)

    def silenciar_chamada(self, conversa_id, silenciar):
        self._comando_de_chamada("silenciar", conversa_id, silenciar)

    def trocar_dispositivos(self, conversa_id, microfone="", saida=""):
        self._comando_de_chamada("trocar_dispositivos", conversa_id,
                                 microfone, saida)

    def dispositivos_de_audio(self):
        if self._chamadas is None:
            return [], []
        return self._chamadas.dispositivos()

    # ----------------------------------------------------- eventos do servico
    async def _ao_editada(self, evento):
        """Mensagem que outra pessoa ou um robo editou: robos trocam o texto
        e os botoes do menu assim. O mesmo aviso vem quando so mudam as reacoes
        ou as visualizacoes: nesse caso nao ha o que atualizar."""
        try:
            msg = evento.message
            if getattr(msg, "out", False):
                return
            cid = str(evento.chat_id)
            if cid in self._foruns:
                cid = id_do_topico(cid, topico_da_mensagem(msg))
            x = self.banco.mensagem(self.conta.id, cid, str(msg.id))
            nova = converter(msg, self.conta.id, cid) if x is not None \
                else None
            if nova is None:
                return
            antes, depois = m.extras_de(x), m.extras_de(nova)
            campos = {c: depois[c] for c in ("links", "botoes", "acoes")}
            if (x.texto, x.tipo, x.nome_arquivo, x.tamanho) == (
                    nova.texto, nova.tipo, nova.nome_arquivo, nova.tamanho) and \
                    all(antes[c] == v for c, v in campos.items()):
                return
            # a localizacao em tempo real se move editando: nao e edicao
            viva = bool(acoes_de_localizacao(msg))
            if x.texto != nova.texto and not viva:
                campos["editada"] = True
            x.texto = nova.texto
            if (x.tipo, x.nome_arquivo, x.tamanho) != (
                    nova.tipo, nova.nome_arquivo, nova.tamanho):
                # outra midia: o arquivo baixado da anterior nao vale mais
                x.tipo, x.nome_arquivo = nova.tipo, nova.nome_arquivo
                x.tamanho, x.segundos = nova.tamanho, nova.segundos
                self.banco.esquecer_midia(self.conta.id, cid, x.id)
                campos["editada"] = True
            m.atualizar_extras(x, **campos)
            self.banco.salvar_mensagens([x])
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, cid, x, "localizacao" if viva else "editada"))
        except Exception:
            log.exception("erro ao tratar mensagem editada")

    async def _ao_receber(self, evento):
        try:
            msg = evento.message
            cid = str(evento.chat_id)
            conv = self._conversas.get(cid)
            if conv is not None and conv.id in self._foruns:
                conv = await self._conversa_do_topico(
                    cid, conv.nome, topico_da_mensagem(msg))
                cid = conv.id
            if conv is None:
                chat = await evento.get_chat()
                self._entidades[cid] = await evento.get_input_chat()
                conv = m.Conversa(
                    conta_id=self.conta.id, id=cid,
                    nome=nome_de(chat) or "Sem nome", servico=self.servico,
                    tipo="grupo" if evento.is_group else (
                        "canal" if evento.is_channel else "privada"),
                    somente_leitura=somente_leitura_do_telegram(chat))
                self._conversas[cid] = conv
                if getattr(chat, "forum", False):
                    self._foruns.add(cid)
                    conv = await self._conversa_do_topico(
                        cid, conv.nome, topico_da_mensagem(msg))
                    cid = conv.id
            if not getattr(msg, "out", False) and msg.sender is None:
                await evento.get_sender()
            acao = getattr(msg, "action", None)
            if type(acao).__name__ == "MessageActionSetMessagesTTL":
                self._temporaria_mudou(conv, int(acao.period or 0),
                                       bool(getattr(msg, "out", False)))
                return
            nova = converter(msg, self.conta.id, cid, conv.lidas_ate,
                             conv.nome)
            if nova is None:
                return
            await self._resolver_mencoes([nova])
            prazo = prazo_da_mensagem(msg)
            if conv.temporaria_s != prazo:
                conv.temporaria_s = prazo
            conv.data = nova.data
            if not nova.minha:
                conv.contar_nova(conv.tipo == "grupo" and
                                 m.extras_de(nova)["citou_voce"])
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([nova])
            self.barramento.publicar(ev.MensagemNova(nova, conv))
        except Exception:
            log.exception("erro ao tratar mensagem recebida")

    # ------------------------------------------------------------ presenca
    def observar_presenca(self, conversa_id):
        """Le o status atual da pessoa; as mudancas e o "digitando" chegam
        pelos avisos do Telegram, que valem para todas as conversas."""
        if conversa_id.startswith(PREFIXO_STATUS):
            return
        self._observada = conversa_id
        self._agendar(self._ler_status(conversa_id))
        self._agendar(self._vigiar_online_do_grupo(conversa_id))

    def parar_presenca(self, conversa_id):
        if self._observada == conversa_id:
            self._observada = None

    def _presenca_do_status(self, conversa_id, estado):
        """O ev.Presenca que o status do usuario do Telegram diz (None se o
        usuario esconde o status ou nao o tem)."""
        from telethon.tl import types as tipos
        if isinstance(estado, tipos.UserStatusOnline):
            return ev.Presenca(self.conta.id, conversa_id, "online")
        if isinstance(estado, tipos.UserStatusOffline):
            return ev.Presenca(self.conta.id, conversa_id, "offline",
                               quando=estado.was_online.timestamp())
        if isinstance(estado, tipos.UserStatusRecently):
            return ev.Presenca(self.conta.id, conversa_id, "offline",
                               aprox="recentemente")
        if isinstance(estado, tipos.UserStatusLastWeek):
            return ev.Presenca(self.conta.id, conversa_id, "offline",
                               aprox="na última semana")
        if isinstance(estado, tipos.UserStatusLastMonth):
            return ev.Presenca(self.conta.id, conversa_id, "offline",
                               aprox="no último mês")
        return None

    async def _ler_status(self, conversa_id):
        try:
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
        except Exception:
            return
        p = self._presenca_do_status(conversa_id,
                                     getattr(ent, "status", None))
        if p is not None:
            self.barramento.publicar(p)

    INTERVALO_ONLINE_DO_GRUPO_S = 30

    async def _vigiar_online_do_grupo(self, conversa_id):
        """Grupo aberto: pergunta ao Telegram quantos membros estao online, ao
        abrir e a cada 30 s enquanto ele seguir aberto. Conversa que nao e
        grupo (ou que o Telegram nao informa) encerra sem avisar nada."""
        from telethon.tl import functions, types as tipos
        try:
            ent = await self.cliente.get_entity(self._chat_id(conversa_id))
        except Exception:
            return
        if not (isinstance(ent, tipos.Chat) or (
                isinstance(ent, tipos.Channel) and ent.megagroup)):
            return
        ultimo = None
        while self._observada == conversa_id:
            try:
                r = await self.cliente(functions.messages.GetOnlinesRequest(
                    await self._entidade(conversa_id)))
                n = int(r.onlines)
                if n != ultimo:
                    ultimo = n
                    self.barramento.publicar(
                        ev.OnlineDoGrupo(self.conta.id, conversa_id, n))
            except Exception as e:
                log.info("não consegui ler quantos estão online: %r", e)
                return
            await asyncio.sleep(self.INTERVALO_ONLINE_DO_GRUPO_S)

    # ---- contatos online
    PRESENCA_DE_CONTATOS = True
    LOTE_DE_PRESENCA = 100
    PAUSA_ENTRE_LOTES_S = 0.5

    def contatos_salvos_ids(self):
        return {i for i, _, _ in self.contatos_da_conta()}

    def verificar_presenca(self, ids):
        """O Telegram devolve o status de ate 100 usuarios por pedido, sem
        assinar um a um: cada lote vira ev.Presenca e o andamento, ev.
        ProgressoPresenca."""
        self.cancelar_verificacao()
        ids = [i for i in dict.fromkeys(ids) if i.isdigit()]
        parar = threading.Event()
        self._cancelar_varredura = parar
        self._varridas |= set(ids)
        if not ids or self._agendar(
                self._verificar_presenca(ids, parar)) is None:
            self.barramento.publicar(ev.ProgressoPresenca(
                self.conta.id, 0, 0, True))

    def cancelar_verificacao(self):
        self._cancelar_varredura.set()

    async def _verificar_presenca(self, ids, parar):
        from telethon.tl import functions
        total, feitas, achadas = len(ids), 0, 0
        try:
            for ini in range(0, total, self.LOTE_DE_PRESENCA):
                if parar.is_set():
                    break
                lote = ids[ini:ini + self.LOTE_DE_PRESENCA]
                entradas = []
                for cid in lote:
                    try:
                        entradas.append(
                            await self.cliente.get_input_entity(int(cid)))
                    except Exception:
                        pass
                usuarios = []
                if entradas:
                    try:
                        usuarios = await self.cliente(
                            functions.users.GetUsersRequest(entradas))
                    except Exception as e:
                        log.warning("não consegui ler o status de um lote: "
                                    "%r", e)
                for u in usuarios:
                    if getattr(u, "bot", False) or getattr(u, "is_self",
                                                           False):
                        continue
                    p = self._presenca_do_status(
                        str(u.id), getattr(u, "status", None))
                    if p is not None:
                        achadas += 1
                        self.barramento.publicar(p)
                feitas += len(lote)
                self.barramento.publicar(ev.ProgressoPresenca(
                    self.conta.id, feitas, total))
                await asyncio.sleep(self.PAUSA_ENTRE_LOTES_S)
        finally:
            log.info("verificação de presença: %d pessoas, %d com status "
                     "visível", feitas, achadas)
            self.barramento.publicar(ev.ProgressoPresenca(
                self.conta.id, feitas, total, True))

    async def _ao_usuario(self, evento):
        """Online, visto por ultimo e "digitando" de quem a conversa
        observada e (ou de quem digita no grupo observado)."""
        try:
            observada = self._observada
            em_grupo = getattr(evento, "chat_id", None)
            cid = str(em_grupo) if em_grupo else str(evento.user_id)
            if cid != observada:
                # pessoa dos contatos online: so conectou ou desconectou
                if not em_grupo and cid in self._varridas:
                    if evento.online:
                        self.barramento.publicar(ev.Presenca(
                            self.conta.id, cid, "online"))
                    elif evento.last_seen or evento.recently or \
                            evento.within_weeks or evento.within_months:
                        self.barramento.publicar(ev.Presenca(
                            self.conta.id, cid, "offline"))
                return
            quem = ""
            if em_grupo:
                try:
                    quem = nome_de(await self.cliente.get_entity(
                        evento.user_id))
                except Exception:
                    quem = ""
            if evento.typing:
                estado = "digitando"
            elif evento.recording:
                estado = "gravando"
            elif evento.uploading:
                estado = "enviando"
            elif evento.cancel:
                estado = "parou"
            elif em_grupo:
                return
            elif evento.online:
                estado = "online"
            elif evento.last_seen:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "offline",
                    quando=evento.last_seen.timestamp()))
                return
            elif evento.recently:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "offline", aprox="recentemente"))
                return
            elif evento.within_weeks:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "offline",
                    aprox="na última semana"))
                return
            elif evento.within_months:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "offline", aprox="no último mês"))
                return
            else:
                return
            self.barramento.publicar(ev.Presenca(
                self.conta.id, cid, estado, quem=quem))
        except Exception:
            log.exception("erro ao tratar a presença")

    async def _ao_acao_no_chat(self, evento):
        """Mudanca no grupo ou canal: quem entrou ou saiu (esses avisos nao
        chegam como mensagem nova) e a troca de nome."""
        try:
            msg = getattr(evento, "action_message", None)
            if msg is not None and aviso_de_membros(msg):
                await self._aviso_de_membros_ao_vivo(evento, msg)
                return
            novo = getattr(evento, "new_title", None)
            if not novo:
                return
            cid = str(evento.chat_id)
            conv = self._conversas.get(cid)
            if conv is None or conv.nome == novo:
                return
            conv.nome = novo
            log.info("grupo ou canal renomeado")
            self.banco.salvar_conversas([conv])
            self.barramento.publicar(ev.ConversasAtualizadas(
                self.conta.id, sorted(self._conversas.values(),
                                      key=lambda c: -c.data)))
        except Exception:
            log.exception("erro ao tratar mudança no chat")

    async def _aviso_de_membros_ao_vivo(self, evento, msg):
        cid = str(evento.chat_id)
        conv = self._conversas.get(cid)
        if conv is None:
            return
        if conv.id in self._foruns:
            conv = await self._conversa_do_topico(cid, conv.nome,
                                                  topico_da_mensagem(msg))
        if msg.sender is None:
            await msg.get_sender()
        nova = converter(msg, self.conta.id, conv.id)
        conv.data = nova.data
        conv.contar_nova(False)
        self.banco.salvar_conversas([conv])
        self.banco.salvar_mensagens([nova])
        self.barramento.publicar(ev.MensagemNova(nova, conv))

    async def _ao_mensagens_apagadas(self, evento):
        """Mensagens apagadas em outro aparelho (ou por quem as enviou).
        Minha, conta a opcao `manter_apagadas_no_celular`; de outra pessoa,
        conta `manter_apagadas` (mesma regra do WhatsApp)."""
        chat = getattr(evento, "chat_id", None)
        conversa = str(chat) if chat else None
        for x in self.banco.mensagens_por_id(
                self.conta.id, evento.deleted_ids, conversa):
            if m.MANTER["do_celular" if x.minha else "apagadas"]:
                # opcao de manter: fica guardada, so marcada
                m.atualizar_extras(x, apagada_pelo_autor=True)
                self.banco.salvar_mensagens([x])
                self.barramento.publicar(ev.MensagemAtualizada(
                    self.conta.id, x.conversa_id, x, "apagada"))
                continue
            self.barramento.publicar(ev.MensagemApagadaNoCelular(
                self.conta.id, x.conversa_id, x.id))

    # Diferente do WhatsApp: o Telegram guarda o historico no servidor, entao
    # limpar/apagar na conta vale para todos os aparelhos ligados a ela (nao
    # so "o celular"), na hora, sem precisar do celular aberto.
    APAGA_NA_CONTA = True

    # O Telegram deixa, pelo mesmo pedido, apagar tambem para quem mais esta
    # na conversa: sempre em privado; em grupo/canal, so com direitos de
    # administrador (o servico recusa sem eles).
    APAGA_PARA_TODOS = True

    def apagar_conversa(self, conversa_id, ultima=None, para_todos=False):
        self._agendar(self._apagar_historico(
            conversa_id, just_clear=False, para_todos=para_todos))
        return True

    def limpar_conversa(self, conversa_id, ultima=None, para_todos=False):
        self._agendar(self._apagar_historico(
            conversa_id, just_clear=True, para_todos=para_todos))
        return True

    async def _apagar_historico(self, conversa_id, just_clear,
                                para_todos=False):
        """`just_clear` True limpa as mensagens e mantem o dialogo; False tira
        o dialogo da lista (sem sair do grupo/canal: so para quando a acao e
        apagar a conversa, nao sair). `revoke` (para_todos) tira o historico
        tambem de quem mais esta na conversa; a pessoa so pede isso de forma
        explicita. Se o Telegram recusar com para_todos (falta de direitos no
        grupo/canal), tenta de novo so na conta, para a parte daqui nao ficar
        pela metade."""
        from telethon.tl.functions.messages import DeleteHistoryRequest
        ent = await self._entidade(conversa_id)
        try:
            await self.cliente(DeleteHistoryRequest(
                ent, max_id=0, just_clear=just_clear, revoke=para_todos))
        except Exception:
            log.exception("apagar/limpar na conta do Telegram "
                          "(para_todos=%s)", para_todos)
            if para_todos:
                try:
                    await self.cliente(DeleteHistoryRequest(
                        ent, max_id=0, just_clear=just_clear, revoke=False))
                except Exception:
                    log.exception("apagar/limpar na conta do Telegram "
                                  "(repescagem só na conta)")

    def apagar_mensagem(self, mensagem, para_todos=False):
        """Apaga a mensagem no Telegram (para todos, ou so para mim onde o
        Telegram deixa)."""
        try:
            ident = int(mensagem.id)
        except ValueError:
            return False
        self._agendar(self._apagar_mensagem(mensagem, ident, para_todos))
        return True

    async def _apagar_mensagem(self, mensagem, ident, para_todos):
        ent = await self._entidade(mensagem.conversa_id)
        await self.cliente.delete_messages(ent, [ident], revoke=para_todos)

    def apagar_lote(self, mensagens, para_todos=False):
        """Um pedido por conversa com todos os ids (o Telethon os manda de
        100 em 100), em vez de um por mensagem. Num canal em que a conta nao
        administra, o Telegram recusa: a mensagem sai so daqui."""
        por_conversa = {}
        recusadas = 0
        for x in mensagens:
            try:
                ident = int(x.id)
            except ValueError:
                recusadas += 1
                continue
            por_conversa.setdefault(
                (x.conversa_id, bool(para_todos and x.minha)), []).append(
                    ident)
        for (conversa, revogar), ids in por_conversa.items():
            self._agendar(self._apagar_lote(conversa, ids, revogar))
        return sum(len(v) for v in por_conversa.values()), 0, recusadas

    async def _apagar_lote(self, conversa, ids, revogar):
        try:
            ent = await self._entidade(conversa)
            await self.cliente.delete_messages(ent, ids, revoke=revogar)
            log.info("apagadas na conta: %d mensagens de uma conversa",
                     len(ids))
        except Exception as e:
            log.warning("o Telegram não apagou %d mensagens: %s", len(ids),
                        e.__class__.__name__)

    async def _ao_conteudo_lido(self, upd):
        """Voz ou audio tocado em outro aparelho: passa a constar ouvido."""
        from telethon import utils
        from telethon.tl import types as T
        ids = list(getattr(upd, "messages", []) or [])
        conversa = None
        if isinstance(upd, T.UpdateChannelReadMessagesContents):
            conversa = str(utils.get_peer_id(T.PeerChannel(upd.channel_id)))
        for x in self.banco.mensagens_por_id(self.conta.id, ids, conversa):
            if x.minha or x.tipo not in (m.VOZ, m.AUDIO) or \
                    m.extras_de(x)["ouvida"]:
                continue
            m.atualizar_extras(x, ouvida=True)
            self.banco.salvar_mensagens([x])
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, x.conversa_id, x, "ouvida"))

    def marcar_ouvida(self, mensagem):
        """A pessoa tocou esta voz ou audio recebido: avisa o Telegram."""
        if not mensagem.minha:
            self._agendar(self._enviar_ouvida(mensagem))

    async def _enviar_ouvida(self, x):
        from telethon.tl import functions, types as T
        try:
            ident = int(x.id)
        except ValueError:
            return
        ent = await self._entidade(x.conversa_id)
        if isinstance(ent, T.InputPeerChannel):
            await self.cliente(functions.channels.ReadMessageContentsRequest(
                channel=ent, id=[ident]))
        else:
            await self.cliente(functions.messages.ReadMessageContentsRequest(
                id=[ident]))

    async def _ao_ler(self, evento):
        try:
            if evento.max_id is None:
                return
            cid = str(evento.chat_id)
            ate = int(evento.max_id)
            conv = self._conversas.get(cid)
            if conv is not None:
                conv.lidas_ate = max(conv.lidas_ate, ate)
                self.banco.salvar_conversas([conv])
            self.banco.marcar_lidas_pelo_outro(self.conta.id, cid, ate, m.LIDA)
            self.barramento.publicar(
                ev.LeituraConfirmada(self.conta.id, cid, ate))
        except Exception:
            log.exception("erro ao tratar confirmacao de leitura")


# o Telegram nao aceita mensagem de texto maior que isto
LIMITE_DE_TEXTO_AO_BOT = 4000


def _extras_do_anexo(anexo, entidades=None):
    """Os argumentos de `send_file` que dependem do tipo do anexo (voz,
    audio e video levam atributos) e as entidades da legenda."""
    from telethon.tl import types
    extra = {"formatting_entities": entidades} if entidades else {}
    if anexo.tipo == m.VOZ:
        extra.update(voice_note=True, attributes=[
            types.DocumentAttributeAudio(duration=anexo.segundos,
                                         voice=True)])
    elif anexo.tipo == m.AUDIO:
        extra.update(attributes=[types.DocumentAttributeAudio(
            duration=anexo.segundos, title=anexo.nome)])
    elif anexo.tipo == m.VIDEO:
        extra.update(attributes=[types.DocumentAttributeVideo(
            duration=anexo.segundos, w=anexo.largura,
            h=anexo.altura, supports_streaming=True)])
    return extra


def _rotulo_da_midia(msg):
    """"foto", "vídeo", "mensagem de voz"... da mensagem agendada."""
    for atributo, rotulo in (("photo", "foto"), ("voice", "mensagem de voz"),
                             ("video_note", "vídeo redondo"),
                             ("video", "vídeo"), ("audio", "áudio"),
                             ("sticker", "figurinha"),
                             ("document", "documento")):
        if getattr(msg, atributo, None):
            return rotulo
    return "mídia"


# tipos de conteudo que um grupo pode proibir (codigo do Telegram -> nome)
_CONTEUDO_PROIBIDO = (
    ("SEND_VOICES", "mensagens de voz"), ("SEND_ROUNDVIDEOS", "vídeos redondos"),
    ("SEND_AUDIOS", "áudios"), ("SEND_PHOTOS", "fotos"),
    ("SEND_VIDEOS", "vídeos"), ("SEND_DOCS", "documentos"),
    ("SEND_STICKERS", "figurinhas"), ("SEND_GIFS", "GIFs"),
    ("SEND_POLL", "enquetes"), ("SEND_INLINE", "resultados de robôs"),
    ("SEND_PLAIN", "mensagens de texto"), ("SEND_MEDIA", "mídias"),
    ("SEND_GAME", "jogos"),
)


def _tempo_de_espera(seg):
    """"1 hora", "5 minutos e 10 segundos"... para o aviso do modo lento."""
    seg = int(seg)
    h, resto = divmod(seg, 3600)
    mi, s = divmod(resto, 60)
    partes = []
    if h:
        partes.append("%d hora%s" % (h, "" if h == 1 else "s"))
    if mi:
        partes.append("%d minuto%s" % (mi, "" if mi == 1 else "s"))
    if s and not h:
        partes.append("%d segundo%s" % (s, "" if s == 1 else "s"))
    return " e ".join(partes) if partes else "alguns segundos"


def _motivo(erro):
    nome = type(erro).__name__
    texto = str(erro).upper()
    if nome == "SlowModeWaitError":
        seg = getattr(erro, "seconds", 0) or 0
        return ("este grupo está em modo lento: só dá para enviar uma "
                "mensagem a cada intervalo definido pelos administradores%s"
                % (". Você poderá enviar de novo daqui a %s"
                   % _tempo_de_espera(seg) if seg else ""))
    if "Flood" in nome:
        return "o Telegram pediu para esperar antes de enviar de novo"
    for codigo, conteudo in _CONTEUDO_PROIBIDO:
        if "CHAT_" + codigo + "_FORBIDDEN" in texto:
            return ("os administradores deste grupo não permitem enviar %s. "
                    "Envie outro tipo de conteúdo ou peça a um administrador "
                    "que libere" % conteudo)
    if "USER_BANNED_IN_CHANNEL" in texto:
        return ("você está impedido de enviar mensagens (o Telegram "
                "restringiu sua conta neste grupo ou canal)")
    if "CHAT_ADMIN_REQUIRED" in texto or "CHAT_WRITE_FORBIDDEN" in texto:
        return ("só administradores podem enviar mensagens aqui, ou você "
                "não tem permissão para escrever nesta conversa")
    if "Write" in nome or "Forbidden" in nome or "Admin" in nome:
        return ("o Telegram não permite que você envie isto nesta conversa "
                "(permissão negada)")
    if isinstance(erro, (ConnectionError, OSError)):
        return "sem conexão"
    from telethon import errors
    if isinstance(erro, errors.ServerError) or (
            isinstance(erro, ValueError) and "unsuccessful" in str(erro)):
        return ("o Telegram está com falha nos servidores dele agora. Tente "
                "de novo daqui a pouco")
    return "erro do Telegram (%s)" % nome
