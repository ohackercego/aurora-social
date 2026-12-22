# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Dispositivos de som: a saida (onde tocam os audios e a chamada) e o
microfone (onde se grava a voz e se fala na chamada) que a pessoa escolheu.

Vazio quer dizer "o padrao do Windows". A lista vem do sounddevice, na API de
som padrao do Windows (a mesma das chamadas do WhatsApp), sem repetir. O
Windows corta os nomes dessa API em 31 letras, entao um nome vale tambem como
inicio do nome completo que outras bibliotecas (a soundcard, o NTgCalls)
mostram."""
import logging
import threading

log = logging.getLogger("aurora_social.dispositivos")

PADRAO = ""                  # "o padrao do Windows"
_IGNORADOS = ("Mapeador de som",)     # o mapeador e o proprio padrao

_trava = threading.Lock()
_escolha = {"microfone": PADRAO, "saida": PADRAO, "notificacao": PADRAO}


def definir(microfone=PADRAO, saida=PADRAO, notificacao=None):
    """Guarda a escolha para quem abre o som depois (reprodutor, gravador).
    `notificacao` e a saida dos sons de aviso do Aurora Social; None deixa como
    esta."""
    with _trava:
        _escolha["microfone"] = microfone or PADRAO
        _escolha["saida"] = saida or PADRAO
        if notificacao is not None:
            _escolha["notificacao"] = notificacao or PADRAO


def notificacao():
    """A saida dos sons de aviso (vazio = o padrao do Windows)."""
    with _trava:
        return _escolha["notificacao"]


def microfone():
    with _trava:
        return _escolha["microfone"]


def saida():
    with _trava:
        return _escolha["saida"]


def _tokens(nome):
    import re as _re
    return [x.lower() for x in _re.findall(r"[A-Za-z0-9]+", nome or "")
            if len(x) > 1]


def parecem_o_mesmo(escolhido, completo):
    """True se `escolhido` (que pode estar cortado) e `completo` sao o mesmo
    dispositivo.

    Alem do prefixo (Windows/Audio), casa por token: o nome guardado
    do Windows ('Fuxi-H3: USB Audio (hw:2,0)') e o da NTgCalls Linux
    ('Fuxi-H3 Mono'/'Fuxi-H3 Estereeo analogico') sao o MESMO hardware
    so com tokens em comum -- sem isso a chamada caia no padrao errado
    (mic interno) e saia muda dos dois lados.
    """
    if not escolhido or not completo:
        return False
    if completo == escolhido or completo.startswith(escolhido) or \
            escolhido.startswith(completo):
        return True
    tec = set(_tokens(escolhido))
    tcc = set(_tokens(completo))
    if not tec or not tcc:
        return False
    # so considera token de marca/modelo forte (nao genericos)
    fortes = {"fuxi", "ryzen", "hdmi", "alc257", "usb"}
    comum = (tec & tcc) & fortes
    return bool(comum)


def listar():
    """([microfones], [saidas]) do Windows, sem repetir nem listar o
    mapeador."""
    mics, saidas = [], []
    try:
        import sounddevice as sd
        api = sd.query_hostapis(sd.default.hostapi)
        for i in api["devices"]:
            d = sd.query_devices(i)
            nome = d["name"]
            if nome.startswith(_IGNORADOS):
                continue
            if d["max_input_channels"] > 0 and nome not in mics:
                mics.append(nome)
            if d["max_output_channels"] > 0 and nome not in saidas:
                saidas.append(nome)
    except Exception:
        log.exception("erro ao listar dispositivos de som")
    return mics, saidas


def indice(nome, entrada):
    """O numero do dispositivo no sounddevice, ou None (= o padrao)."""
    if not nome:
        return None
    try:
        import sounddevice as sd
        api = sd.query_hostapis(sd.default.hostapi)
        for i in api["devices"]:
            d = sd.query_devices(i)
            canais = d["max_input_channels" if entrada
                       else "max_output_channels"]
            if canais > 0 and parecem_o_mesmo(nome, d["name"]):
                return i
    except Exception:
        log.exception("erro ao achar o dispositivo de som")
    return None


def _normalizar_escolha(nome, entrada):
    """Nome guardado de dispositivo que nao existe mais nesta maquina
    (ex.: saida HDMI de um monitor desligado, gravada no Windows) volta
    para o PADRAO do Linux (Default Sink/Source do PipeWire) em vez de
    resolver para um device errado. Nome vazio fica vazio."""
    if not nome:
        return nome
    try:
        import sounddevice as sd
        for d in sd.query_devices():
            if parecem_o_mesmo(nome, d["name"]):
                return nome
        log.info("dispositivo guardado %r nao existe aqui; usando o "
                 "padrao do sistema", nome)
        return PADRAO
    except Exception:
        return nome


def _indice_padrao_linux(entrada):
    """Indice do device "Default Sink"/"Default Source" da hostapi
    PulseAudio, ou None se nao houver.

    No Linux a hostapi padrao do PortAudio costuma ser ALSA
    (``sd.default.device=[0,0]``): ``device=None`` entao vai para o
    device ALSA cru (segunda placa, ex. mic interno), nao para o sink/
    source padrao do PipeWire. Forcar o device PulseAudio faz "Padrao"
    seguir o padrao do sistema (fone USB incluso).
    """
    try:
        import sounddevice as sd
        alvo = "Default Source" if entrada else "Default Sink"
        for i, h in enumerate(sd.query_hostapis()):
            if "pulse" not in h["name"].lower():
                continue
            for j in h["devices"]:
                d = sd.query_devices(j)
                canais = d["max_input_channels" if entrada
                           else "max_output_channels"]
                if canais > 0 and d["name"] == alvo:
                    return j
            padrao = h["default_input_device" if entrada
                       else "default_output_device"]
            if padrao is not None and padrao >= 0:
                return padrao
    except Exception:
        log.debug("sem device padrao PulseAudio", exc_info=True)
    return None


def _indice_padrao(entrada):
    import os
    if os.name != "nt":
        idx = _indice_padrao_linux(entrada)
        if idx is not None:
            return idx
    return None


def resolver_indice(nome, entrada):
    """O numero do device com esse nome guardado, ou o PADRAO do sistema.

    Usado pelas chamadas (Telegram/WhatsApp): o nome guardado no
    Windows ('Fuxi-H3: USB Audio (hw:2,0)') nao existe no Linux com
    esse texto; sem normalizar, o device caia no primeiro da lista
    (mic errado) e a chamada saia muda dos dois lados.
    """
    return indice(_normalizar_escolha(nome, entrada), entrada) or _indice_padrao(entrada)


def indice_do_microfone():
    return resolver_indice(microfone(), True)


def indice_da_saida():
    return resolver_indice(saida(), False)


def indice_da_notificacao():
    return indice(_normalizar_escolha(notificacao(), False), False) or _indice_padrao(False)


def opcoes(nomes, atual):
    """(itens, posicao): "Padrão do Windows" primeiro e depois os nomes, com a
    posicao do escolhido (0 se for o padrao ou se sumiu da lista). Para a
    janela; pura."""
    itens = ["Padrão do Windows"] + list(nomes)
    for n, nome in enumerate(nomes, 1):
        if parecem_o_mesmo(atual, nome):
            return itens, n
    return itens, 0


def nome_escolhido(itens, posicao):
    """O nome a guardar para a posicao escolhida na lista de `opcoes`."""
    return PADRAO if posicao <= 0 or posicao >= len(itens) else itens[posicao]
