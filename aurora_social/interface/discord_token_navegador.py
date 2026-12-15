# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O token do Discord salvo nos navegadores da propria maquina.

O Discord web guarda o token no localStorage do discord.com; em Windows
esse storage mora nos arquivos leveldb do perfil (Chrome, Edge, Brave,
Vivaldi, Opera) ou no webappsstore.sqlite do Firefox, em texto. Este
modulo so LE esses arquivos — nada e escrito — e devolve o que achar,
com o rotulo de onde veio. O objetivo: conectar a conta do proprio
usuario sem captcha e sem colar nada a mao.
"""
import base64
import os
import re
import shutil
import tempfile

_PADRAO = re.compile(
    r"[MNO][A-Za-z0-9_-]{23}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,40}")


def _token_valido(tok: str) -> bool:
    """O primeiro trecho do token e o base64 do id do usuario (a string
    decimal dele em ASCII); decifra e confere se sao digitos — mata os
    falsos positivos de outras apps."""
    try:
        bruto = base64.b64decode(tok.split(".")[0] + "==")
        return (bruto.decode("ascii", "strict").isdigit()
                and 14 <= len(bruto) <= 20)
    except Exception:
        return False


def _pastas_chromium():
    """[(rotulo, pasta leveldb)] dos perfis dos navegadores Chromium."""
    local = os.environ.get("LOCALAPPDATA", "")
    for rotulo, raiz in (
            ("Chrome", os.path.join(local, "Google", "Chrome", "User Data")),
            ("Edge",
             os.path.join(local, "Microsoft", "Edge", "User Data")),
            ("Brave", os.path.join(local, "BraveSoftware", "Brave-Browser",
                                   "User Data")),
            ("Vivaldi", os.path.join(local, "Vivaldi", "User Data")),
            ("Opera", os.path.join(local, "Opera Software")),
    ):
        if not os.path.isdir(raiz):
            continue
        if rotulo == "Opera":
            perfis = [os.path.join(raiz, "Opera Stable")]
        else:
            perfis = [os.path.join(raiz, nome) for nome in os.listdir(raiz)
                      if os.path.isdir(os.path.join(
                          raiz, nome, "Local Storage", "leveldb"))]
        for perfil in perfis:
            yield ("%s (%s)" % (rotulo, os.path.basename(perfil)),
                   os.path.join(perfil, "Local Storage", "leveldb"))


def _pastas_firefox():
    """[(rotulo, webappsstore.sqlite)] dos perfis do Firefox."""
    roaming = os.environ.get("APPDATA", "")
    raiz = os.path.join(roaming, "Mozilla", "Firefox", "Profiles")
    if not os.path.isdir(raiz):
        return
    for nome in sorted(os.listdir(raiz)):
        caminho = os.path.join(raiz, nome, "webappsstore.sqlite")
        if os.path.isfile(caminho):
            yield ("Firefox (%s)" % nome, caminho)


def _pastas_discord_app():
    """O app oficial do Discord no Windows (historicamente guarda o
    token no mesmo leveldb; nas versoes novas vem cifrado — tenta igual)."""
    roaming = os.environ.get("APPDATA", "")
    pasta = os.path.join(roaming, "discord", "Local Storage", "leveldb")
    if os.path.isdir(pasta):
        yield ("Discord (app)", pasta)


def _tokens_de_arquivo(caminho):
    """Os tokens validos num arquivo binario, sem escrever nada."""
    try:
        with open(caminho, "rb") as arq:
            dados = arq.read()
    except OSError:
        return
    for tok in _PADRAO.findall(dados.decode("latin-1")):
        if _token_valido(tok):
            yield tok


def achar_tokens():
    """[(rotulo, token)] dos tokens de discord.com achados nos navegadores
    locais; perfis diferentes podem ter a mesma conta (dedupe por token)."""
    achados = {}
    for rotulo, pasta in _pastas_chromium():
        if not os.path.isdir(pasta):
            continue
        try:
            nomes = sorted(os.listdir(pasta))
        except OSError:
            continue
        for nome in nomes:
            if not nome.endswith((".ldb", ".log")):
                continue
            for tok in _tokens_de_arquivo(os.path.join(pasta, nome)):
                if tok not in achados:
                    achados[tok] = rotulo
    for rotulo, caminho in _pastas_discord_app():
        for tok in _tokens_de_arquivo(caminho):
            if tok not in achados:
                achados[tok] = rotulo
    for rotulo, caminho in _pastas_firefox():
        copia = os.path.join(tempfile.gettempdir(),
                             "aurora_webapps_%d.sqlite" % os.getpid())
        try:
            shutil.copyfile(caminho, copia)
            fonte = copia
        except OSError:
            fonte = caminho      # leitura direta se o copy falhou
        try:
            for tok in _tokens_de_arquivo(fonte):
                if tok not in achados:
                    achados[tok] = rotulo
        finally:
            try:
                os.unlink(copia)
            except OSError:
                pass
    return [(rotulo, tok) for tok, rotulo in achados.items()]
