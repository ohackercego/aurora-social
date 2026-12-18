# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""A classificacao dos arquivos do pacote por modulo (arvore sintetica)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                "ferramentas"))
import modulos_do_pacote as mp  # noqa: E402

ARQUIVOS = [
    "Aurora Social.exe",
    "_internal/python313.dll",
    "_internal/wx/_core.pyd",
    "_internal/aurora_social/janela.pyc",
    "_internal/aurora_social/provedores/whatsapp.pyc",
    "_internal/aurora_social/provedores/telegram.pyc",
    "_internal/aurora_social/provedores/chamadas_whatsapp.pyc",
    "_internal/aurora_social/provedores/chamadas_telegram.pyc",
    "_internal/aurora_social/provedores/chat_de_voz_telegram.pyc",
    "_internal/aurora_social/provedores/signal.pyc",
    "_internal/aurora_social/provedores/discord.pyc",
    "_internal/aurora_social/provedores/teams.pyc",
    "_internal/aurora_social/provedores/meet.pyc",
    "_internal/discord/discord.py",
    "_internal/discord/gateway.py",
    "_internal/aurora_social/provedores/bin/presage-bridge.exe",
    "_internal/neonize/lib.dll",
    "_internal/livekit/rtc.pyd",
    "_internal/telethon/client.pyc",
    "_internal/pytgcalls/x.pyc",
    "_internal/ntgcalls/n.pyd",
    "_internal/cv2/cv2.pyd",
    "_internal/opencv_python-4.10.dist-info/METADATA",
    "_internal/av/audio.pyd",
]


@pytest.fixture
def pasta(tmp_path):
    for a in ARQUIVOS:
        c = tmp_path / a
        c.parent.mkdir(parents=True, exist_ok=True)
        c.write_bytes(b"x" * 10)
    return str(tmp_path)


def test_cada_arquivo_vai_para_o_modulo_certo(pasta):
    r = mp.classificar(pasta)
    assert "_internal/neonize/lib.dll" in r["whatsapp"]
    assert "_internal/aurora_social/provedores/whatsapp.pyc" in r["whatsapp"]
    assert r["chamadas_whatsapp"] == [
        "_internal/aurora_social/provedores/chamadas_whatsapp.pyc",
        "_internal/livekit/rtc.pyd"]
    assert "_internal/telethon/client.pyc" in r["telegram"]
    assert "_internal/ntgcalls/n.pyd" in r["chamadas_telegram"]
    assert "_internal/aurora_social/provedores/chat_de_voz_telegram.pyc" in \
        r["chamadas_telegram"]
    assert "_internal/opencv_python-4.10.dist-info/METADATA" in \
        r["imagem_video"]


def test_nucleo_fica_fora_dos_modulos(pasta):
    usados = {a for v in mp.classificar(pasta).values() for a in v}
    for nucleo in ("Aurora Social.exe", "_internal/python313.dll",
                   "_internal/wx/_core.pyd", "_internal/av/audio.pyd",
                   "_internal/aurora_social/janela.pyc"):
        assert nucleo not in usados


def test_manifesto_traz_tamanho_e_dependencia(pasta):
    caminho = mp.gravar_manifesto(pasta)
    dados = json.load(open(caminho, encoding="utf-8"))["modulos"]
    por = {m["codigo"]: m for m in dados}
    assert por["chamadas_telegram"]["depende"] == ["telegram"]
    assert por["imagem_video"]["aviso"]
    assert por["chamadas_whatsapp"]["bytes"] == 20


def test_modulo_vazio_aborta(pasta):
    os.remove(os.path.join(pasta, "_internal/cv2/cv2.pyd"))
    os.remove(os.path.join(
        pasta, "_internal/opencv_python-4.10.dist-info/METADATA"))
    with pytest.raises(SystemExit):
        mp.gravar_manifesto(pasta)
