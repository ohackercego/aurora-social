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
import sys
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


def _raizes_do_sistema():
    """(local, roaming, home) do sistema atual. No Windows vem de
    LOCALAPPDATA/APPDATA; no Linux e macOS vem do diretorio pessoal
    (~/.config, ~/Library/Application Support, ~/.mozilla...)."""
    home = os.path.expanduser("~")
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", "")
        roaming = os.environ.get("APPDATA", "")
    elif sys.platform == "darwin":
        local = os.path.join(home, "Library", "Application Support")
        roaming = local
    else:
        local = os.environ.get("XDG_CONFIG_HOME", os.path.join(home, ".config"))
        roaming = local
    return local, roaming, home


def _pastas_chromium():
    """[(rotulo, pasta leveldb)] dos perfis dos navegadores Chromium, nos
    caminhos padrao de cada sistema."""
    local, _roaming, home = _raizes_do_sistema()
    if os.name == "nt":
        alvos = (
            ("Chrome", os.path.join(local, "Google", "Chrome", "User Data")),
            ("Edge", os.path.join(local, "Microsoft", "Edge", "User Data")),
            ("Brave", os.path.join(local, "BraveSoftware", "Brave-Browser",
                                   "User Data")),
            ("Vivaldi", os.path.join(local, "Vivaldi", "User Data")),
            ("Opera", os.path.join(local, "Opera Software")),
        )
    elif sys.platform == "darwin":
        app = os.path.join(home, "Library", "Application Support")
        alvos = (
            ("Chrome", os.path.join(app, "Google", "Chrome")),
            ("Edge", os.path.join(app, "Microsoft Edge")),
            ("Brave", os.path.join(app, "BraveSoftware", "Brave-Browser")),
            ("Vivaldi", os.path.join(app, "Vivaldi")),
            ("Opera", os.path.join(app, "com.operasoftware.Opera")),
        )
    else:
        alvos = (
            ("Chrome", os.path.join(local, "google-chrome")),
            ("Chromium", os.path.join(local, "chromium")),
            ("Edge", os.path.join(local, "microsoft-edge")),
            ("Brave", os.path.join(local, "BraveSoftware", "Brave-Browser")),
            ("Vivaldi", os.path.join(local, "vivaldi")),
            ("Opera", os.path.join(local, "opera")),
        )
    for rotulo, raiz in alvos:
        if not os.path.isdir(raiz):
            continue
        if rotulo == "Opera":
            perfis = [os.path.join(raiz, nome) for nome in
                      ("Opera Stable", "Default")
                      if os.path.isdir(os.path.join(
                          raiz, nome, "Local Storage", "leveldb"))]
        else:
            perfis = [os.path.join(raiz, nome) for nome in os.listdir(raiz)
                      if os.path.isdir(os.path.join(
                          raiz, nome, "Local Storage", "leveldb"))]
        for perfil in perfis:
            yield ("%s (%s)" % (rotulo, os.path.basename(perfil)),
                   os.path.join(perfil, "Local Storage", "leveldb"))


def _pastas_firefox():
    """[(rotulo, webappsstore.sqlite)] dos perfis do Firefox, no Windows,
    Linux (inclusive o pacote do snap e o Flatpak) e macOS."""
    _local, roaming, home = _raizes_do_sistema()
    bases = []
    if os.name == "nt":
        bases.append(os.path.join(roaming, "Mozilla", "Firefox", "Profiles"))
    elif sys.platform == "darwin":
        bases.append(os.path.join(home, "Library", "Application Support",
                                  "Firefox", "Profiles"))
    else:
        bases += [
            os.path.join(home, ".mozilla", "firefox"),
            os.path.join(home, "snap", "firefox", "common", ".mozilla",
                         "firefox"),
        ]
    vistos = set()
    for raiz in bases:
        if not os.path.isdir(raiz):
            continue
        for nome in sorted(os.listdir(raiz)):
            caminho = os.path.join(raiz, nome, "webappsstore.sqlite")
            if os.path.isfile(caminho) and caminho not in vistos:
                vistos.add(caminho)
                yield ("Firefox (%s)" % nome, caminho)


def _pastas_discord_app():
    """O app oficial do Discord nos tres sistemas (historicamente guarda o
    token no mesmo leveldb; nas versoes novas vem cifrado — tenta igual)."""
    local, roaming, home = _raizes_do_sistema()
    if os.name == "nt":
        candidatos = [os.path.join(roaming, "discord")]
    elif sys.platform == "darwin":
        candidatos = [os.path.join(home, "Library", "Application Support",
                                   "discord")]
    else:
        candidatos = [os.path.join(local, "discord"),
                      os.path.join(home, ".var", "app",
                                   "com.discordapp.Discord", "config",
                                   "discord")]
    for pasta in candidatos:
        leveldb = os.path.join(pasta, "Local Storage", "leveldb")
        if os.path.isdir(leveldb):
            yield ("Discord (app)", leveldb)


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
