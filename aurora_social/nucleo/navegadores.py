# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Os navegadores instalados, para escolher por onde abrir um link.

Windows: o registro (a mesma lista de Aplicativos padrao do Windows),
HKLM e HKCU, SOFTWARE\\Clients\\StartMenuInternet.
Linux: os .desktop com MimeType de http/html em XDG_DATA_HOME/XDG_DATA_DIRS,
com o navegador padrao consultado por xdg-settings/xdg-mime.
"""
import logging
import os
import shlex
import shutil
import subprocess

from aurora_social.nucleo import plataforma

log = logging.getLogger(__name__)

CHAVE = r"SOFTWARE\Clients\StartMenuInternet"
MIMES_DE_NAVEGADOR = ("x-scheme-handler/http", "x-scheme-handler/https",
                      "text/html")
BROWSERS = ("firefox", "google-chrome", "chromium", "chromium-browser",
            "brave-browser", "epiphany")


def _exe_do_comando(comando):
    """Caminho do programa dentro de um comando do registro, com ou sem
    aspas e com ou sem argumentos."""
    comando = (comando or "").strip()
    if comando.startswith('"'):
        fim = comando.find('"', 1)
        return comando[1:fim] if fim > 0 else comando[1:]
    pos = comando.lower().find(".exe")
    return comando[:pos + 4] if pos >= 0 else comando


def _diretorios_aplicacoes():
    """Diretorios XDG de arquivos .desktop, do usuario para o sistema."""
    casa = os.environ.get("XDG_DATA_HOME", "").strip().strip('"') or \
        os.path.join(os.path.expanduser("~"), ".local", "share")
    dirs = [os.path.abspath(os.path.expandvars(os.path.expanduser(casa)))]
    sistemas = os.environ.get("XDG_DATA_DIRS", "").strip() or \
        "/usr/local/share:/usr/share"
    dirs += [os.path.abspath(os.path.expandvars(os.path.expanduser(d)))
             for d in sistemas.split(os.pathsep) if d.strip()]
    vistos = set()
    for d in dirs:
        p = os.path.join(d, "applications")
        if os.path.isdir(p) and p not in vistos:
            vistos.add(p)
            yield p


def _campos_desktop(caminho):
    """Campos da secao [Desktop Entry] de um arquivo .desktop."""
    campos = {}
    secao = ""
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            for linha in f:
                linha = linha.strip()
                if not linha or linha.startswith("#"):
                    continue
                if linha.startswith("["):
                    secao = linha
                    continue
                if secao != "[Desktop Entry]":
                    continue
                chave, sep, valor = linha.partition("=")
                chave = chave.strip()
                if sep and "[" not in chave and chave not in campos:
                    campos[chave] = valor.strip()
    except OSError:
        pass
    return campos


def _exe_do_desktop(exec_linha):
    """O executavel de um campo Exec= (sem %u/%F e sem Env=)."""
    try:
        args = shlex.split(exec_linha)
    except ValueError:
        return ""
    args = [a for a in args if not a.startswith("%") and "=" not in a]
    if not args:
        return ""
    exe = args[0]
    if os.path.isabs(exe):
        return exe if os.path.isfile(exe) else ""
    return shutil.which(exe) or ""


def _navegador_padrao():
    """O id do .desktop padrao, ou '' se xdg nao responder."""
    for cmd in (["xdg-settings", "get", "default-web-browser"],
                ["xdg-mime", "query", "default", "x-scheme-handler/http"]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and (r.stdout or "").strip():
            valor = (r.stdout or "").strip()
            return valor if valor.endswith(".desktop") else valor + ".desktop"
    return ""


def _listar_linux():
    """[(nome, exe)] dos navegadores com .desktop, padrao primeiro."""
    padrao = _navegador_padrao()
    achados = {}
    for diretorio in _diretorios_aplicacoes():
        try:
            arquivos = sorted(os.listdir(diretorio))
        except OSError:
            continue
        for nome_arquivo in arquivos:
            if not nome_arquivo.endswith(".desktop"):
                continue
            campos = _campos_desktop(os.path.join(diretorio, nome_arquivo))
            mime = campos.get("MimeType", "")
            if not any(m in mime for m in MIMES_DE_NAVEGADOR):
                continue
            exe = _exe_do_desktop(campos.get("Exec", ""))
            if not exe:
                continue
            nome = campos.get("Name") or os.path.splitext(nome_arquivo)[0]
            eh_padrao = nome_arquivo == padrao
            chave = os.path.normcase(exe)
            if chave not in achados or eh_padrao:
                achados[chave] = (nome, exe, eh_padrao)
    if not achados:
        # Sem xdg, ao menos os navegadores conhecidos no PATH
        for exe in BROWSERS:
            caminho = shutil.which(exe)
            if caminho:
                achados.setdefault(os.path.normcase(caminho),
                                   (exe.title(), caminho, False))
        if achados:
            log.info("lista de navegadores veio do PATH (sem .desktop/xdg)")
    return [(n, e) for n, e, _p in sorted(
        achados.values(), key=lambda x: (not x[2], x[0].lower()))]


def listar():
    """[(nome, caminho do programa)], sem repetir, em ordem alfabetica."""
    if plataforma.LINUX:
        return _listar_linux()
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []
    achados = {}
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            base = winreg.OpenKey(raiz, CHAVE)
        except OSError:
            continue
        with base:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(base, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(base, sub) as k:
                        nome = winreg.QueryValueEx(k, "")[0] or sub
                    with winreg.OpenKey(
                            base, sub + r"\shell\open\command") as k:
                        comando = winreg.QueryValueEx(k, "")[0]
                except OSError:
                    continue
                exe = _exe_do_comando(comando)
                if exe and os.path.isfile(exe):
                    achados.setdefault(os.path.normcase(exe), (nome, exe))
    return sorted(achados.values(), key=lambda x: x[0].lower())


def abrir(exe, url):
    """Abre o endereco no navegador `exe`. True se o programa foi iniciado."""
    try:
        subprocess.Popen([exe, url], close_fds=True)
        return True
    except Exception:
        log.exception("não consegui abrir o link em %s", exe)
        return False
