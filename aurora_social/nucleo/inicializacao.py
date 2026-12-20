# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Abrir o Aurora Social ao entrar no Windows: um valor na chave Run do usuario
(HKCU), sem precisar de administrador. O programa aberto assim recebe
--segundo-plano e, se a opcao de continuar em segundo plano estiver ligada,
fica na bandeja em vez de abrir a janela."""
import logging
import os
import shlex
import subprocess
import sys

from aurora_social import NOME
from aurora_social.nucleo import instalacao
from aurora_social.nucleo import plataforma

log = logging.getLogger("aurora_social.inicializacao")

CHAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALOR = "Aurora Social"
ARGUMENTO = "--segundo-plano"
ARQUIVO_DESKTOP = NOME + ".desktop"


def _caminho_autostart():
    """~/.config/autostart/Aurora Social.desktop (XDG_CONFIG_HOME quando
    definido)."""
    base = os.environ.get("XDG_CONFIG_HOME", "").strip().strip('"')
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".config")
    base = os.path.abspath(os.path.expandvars(os.path.expanduser(base)))
    return os.path.join(base, "autostart", ARQUIVO_DESKTOP)


def _argumentos_autostart():
    """Como abrir o app ao entrar no Linux (instalado ou codigo-fonte)."""
    programa = instalacao.pasta_do_programa()
    if programa:
        return [os.path.join(programa, instalacao.EXE), ARGUMENTO]
    return [sys.executable, "-m", "aurora_social", ARGUMENTO]


def comando():
    """A linha que o Windows executa ao entrar na conta."""
    programa = instalacao.pasta_do_programa()
    if programa:
        exe = os.path.join(programa, instalacao.EXE)
        return subprocess.list2cmdline([exe, ARGUMENTO])
    # pelo codigo-fonte: o iniciar-aurora_social.bat cuida do ambiente, e o
    # Windows abre o login fora da pasta do projeto
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    bat = os.path.join(raiz, "iniciar-aurora_social.bat")
    return 'cmd.exe /c "cd /d "%s" && "%s" %s"' % (raiz, bat, ARGUMENTO)


def _winreg():
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


def ativado(chave=CHAVE):
    """True se ha uma entrada do Aurora Social na inicializacao."""
    if plataforma.LINUX:
        return os.path.isfile(_caminho_autostart())
    reg = _winreg()
    if reg is None:
        return False
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, chave) as k:
            reg.QueryValueEx(k, VALOR)
            return True
    except OSError:
        return False


def definir(ligado, chave=CHAVE, linha=None):
    """Liga ou desliga. Devolve False se o sistema recusou."""
    if plataforma.LINUX:
        caminho = _caminho_autostart()
        if not ligado:
            try:
                os.remove(caminho)
            except FileNotFoundError:
                pass
            except OSError as e:
                log.warning("não consegui tirar %s: %s", caminho, e)
                return False
            return True
        args = shlex.split(linha) if linha else _argumentos_autostart()
        try:
            instalacao.escrever_desktop(
                caminho, NOME, args,
                "Abrir o Aurora Social em segundo plano ao entrar na conta.",
                adicionais=("X-GNOME-Autostart-enabled=true",))
        except OSError as e:
            log.warning("não consegui criar %s: %s", caminho, e)
            return False
        return True
    reg = _winreg()
    if reg is None:
        return False
    try:
        if ligado:
            with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, chave, 0,
                                 reg.KEY_SET_VALUE) as k:
                reg.SetValueEx(k, VALOR, 0, reg.REG_SZ, linha or comando())
        else:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, chave, 0,
                                 reg.KEY_SET_VALUE) as k:
                    reg.DeleteValue(k, VALOR)
            except FileNotFoundError:
                pass
        return True
    except OSError:
        return False


def linha_atual(chave=CHAVE):
    if plataforma.LINUX:
        try:
            with open(_caminho_autostart(), encoding="utf-8") as f:
                for linha in f:
                    if linha.startswith("Exec="):
                        return linha.split("=", 1)[1].strip()
        except OSError:
            pass
        return ""
    reg = _winreg()
    if reg is None:
        return ""
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, chave) as k:
            return reg.QueryValueEx(k, VALOR)[0]
    except OSError:
        return ""
