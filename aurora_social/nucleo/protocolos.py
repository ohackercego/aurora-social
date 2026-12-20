# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O Aurora Social como uma das opções para abrir links tg:// e whatsapp://.

So em HKCU, sem administrador. Declara as "capacidades" do programa, que o
fazem aparecer em Aplicativos padrao e na pergunta do Windows. O dono atual do
protocolo nao e trocado: a chave `tg` ou `whatsapp` so e criada se nao existir,
e quem escolhe qual programa abre e a pessoa.
"""
import logging
import os
import shlex
import subprocess
import sys

from aurora_social import NOME
from aurora_social.nucleo import instalacao
from aurora_social.nucleo import plataforma

log = logging.getLogger("aurora_social.protocolos")

ARGUMENTO = "--link"
PROTOCOLOS = {"tg": "Telegram", "whatsapp": "WhatsApp"}
MIMES = {"tg": "x-scheme-handler/tg", "whatsapp": "x-scheme-handler/whatsapp"}
CHAVE_APP = r"Software\Aurora Social"
CHAVE_CAPACIDADES = CHAVE_APP + r"\Capabilities"
CHAVE_REGISTRADOS = r"Software\RegisteredApplications"
CLASSES = r"Software\Classes"
ARQUIVO_DESKTOP = NOME + ".desktop"


def comando():
    """A linha que o Windows executa, com %1 no lugar do link."""
    programa = instalacao.pasta_do_programa()
    if programa:
        return '"%s" %s "%%1"' % (os.path.join(programa, instalacao.EXE),
                                  ARGUMENTO)
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    python = os.path.join(raiz, "venv", "Scripts", "pythonw.exe")
    return '"%s" "%s" %s "%%1"' % (
        python, os.path.join(raiz, "abrir-link.pyw"), ARGUMENTO)


def _caminho_desktop():
    """O .desktop deste app em $XDG_DATA_HOME/applications."""
    base = os.environ.get("XDG_DATA_HOME", "").strip().strip('"')
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    base = os.path.abspath(os.path.expandvars(os.path.expanduser(base)))
    return os.path.join(base, "applications", ARQUIVO_DESKTOP)


def _argumentos_exec():
    """Argumentos do campo Exec do .desktop (instalado ou codigo-fonte)."""
    programa = instalacao.pasta_do_programa()
    if programa:
        return [os.path.join(programa, instalacao.EXE), ARGUMENTO]
    raiz = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    ligador = os.path.join(raiz, "abrir-link.pyw")
    if not os.path.isfile(ligador):
        ligador = os.path.join(raiz, "abrir-link.py")
    return [sys.executable, ligador, ARGUMENTO]


def _mime_dono(mime):
    """O .desktop que hoje abre `mime`, ou '' se nao ha dono / xdg-mime."""
    try:
        r = subprocess.run(["xdg-mime", "query", "default", mime],
                           capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (r.stdout or "").strip() if r.returncode == 0 else ""


def registrar_linux(linha=None):
    """Registra os protocolos no Linux: escreve o .desktop com MimeType e so
    troca o programa padrao quando ainda nao ha um (respeita a escolha da
    pessoa, como no Windows)."""
    args = shlex.split(linha) if linha else _argumentos_exec()
    if args and args[-1] in ("%1", "%u"):
        args = args[:-1]
    caminho = _caminho_desktop()
    try:
        instalacao.escrever_desktop(
            caminho, NOME, args + ["%u"],
            "Mensagens do WhatsApp e do Telegram, feito para leitores de tela.",
            categorias="InstantMessaging;Chat;Network;",
            tipos_mime=";".join(MIMES.values()) + ";",
            adicionais=("StartupNotify=true",))
    except OSError:
        log.warning("não consegui escrever %s", caminho)
        return False
    try:
        subprocess.run(["update-desktop-database", os.path.dirname(caminho)],
                       capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass     # utilidades ausentes: o .desktop ja esta no lugar
    for mime in MIMES.values():
        dono = _mime_dono(mime)
        if dono and dono != ARQUIVO_DESKTOP:
            log.info("%s continua com %s; não troquei", mime, dono)
            continue
        try:
            r = subprocess.run(["xdg-mime", "default", ARQUIVO_DESKTOP, mime],
                               capture_output=True, text=True, timeout=15)
            if r.returncode != 0:
                log.warning("xdg-mime recusou %s: %s", mime, r.stderr[-200:])
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("xdg-mime indisponível para %s: %s", mime, e)
    return True


def remover_linux():
    """Tira o .desktop e as entradas que fizemos em mimeapps.list."""
    caminho = _caminho_desktop()
    try:
        os.remove(caminho)
    except FileNotFoundError:
        pass
    except OSError as e:
        log.warning("não consegui apagar %s: %s", caminho, e)
        return False
    listas = [os.path.join(os.path.expanduser("~"), ".config",
                           "mimeapps.list"),
              os.path.join(os.path.expanduser("~"), ".local", "share",
                           "applications", "mimeapps.list")]
    for arquivo in listas:
        try:
            with open(arquivo, encoding="utf-8") as f:
                linhas = f.readlines()
            novas = []
            for linha in linhas:
                chave, sep, valor = linha.partition("=")
                if sep and chave.strip() in MIMES.values() and \
                        ARQUIVO_DESKTOP in valor:
                    continue
                novas.append(linha)
            if novas != linhas:
                with open(arquivo, "w", encoding="utf-8") as f:
                    f.writelines(novas)
        except OSError:
            pass
    log.info("associação de protocolos removida (Linux)")
    return True


def _winreg():
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


def _gravar(reg, chave, valores):
    with reg.CreateKeyEx(reg.HKEY_CURRENT_USER, chave, 0,
                         reg.KEY_SET_VALUE) as k:
        for nome, valor in valores.items():
            reg.SetValueEx(k, nome, 0, reg.REG_SZ, valor)


def _existe(reg, protocolo):
    """Ja ha quem abra este protocolo (na maquina ou neste usuario)?"""
    try:
        reg.OpenKey(reg.HKEY_CLASSES_ROOT, protocolo).Close()
        return True
    except OSError:
        return False


def _classe(protocolo):
    return "Aurora Social.Url." + protocolo


def _gravar_abertura(reg, chave, descricao, linha, icone):
    _gravar(reg, chave, {"": descricao})
    _gravar(reg, chave + r"\DefaultIcon", {"": icone})
    _gravar(reg, chave + r"\shell\open\command", {"": linha})


def registrar(linha=None, base=CHAVE_APP, reg=None):
    """Declara o Aurora Social como opção. False se o Windows recusou. `base` e so
    para testes (as demais chaves ficam embaixo dela)."""
    if plataforma.LINUX:
        return registrar_linux(linha)
    reg = reg or _winreg()
    if reg is None:
        return False
    linha = linha or comando()
    teste = base != CHAVE_APP
    classes = base + r"\Classes" if teste else CLASSES
    capacidades = base + r"\Capabilities"
    registrados = base + r"\Registrados" if teste else CHAVE_REGISTRADOS
    icone = linha.split('"')[1] + ",0"
    try:
        _gravar(reg, capacidades, {
            "ApplicationName": NOME,
            "ApplicationDescription": "Mensagens do WhatsApp e do Telegram, "
            "feito para leitores de tela."})
        _gravar(reg, capacidades + r"\URLAssociations", {
            p: _classe(p) for p in PROTOCOLOS})
        for protocolo, servico in PROTOCOLOS.items():
            _gravar_abertura(reg, classes + "\\" + _classe(protocolo),
                             "Link do %s no %s" % (servico, NOME), linha, icone)
            if not _existe(reg, protocolo):
                chave = classes + "\\" + protocolo
                _gravar_abertura(reg, chave, "URL:%s" % servico, linha, icone)
                _gravar(reg, chave, {"URL Protocol": ""})
        _gravar(reg, registrados, {NOME: capacidades})
        return True
    except OSError:
        return False


def _apagar_arvore(reg, chave):
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, chave, 0,
                         reg.KEY_READ) as k:
            filhas = []
            i = 0
            while True:
                try:
                    filhas.append(reg.EnumKey(k, i))
                    i += 1
                except OSError:
                    break
        for filha in filhas:
            _apagar_arvore(reg, chave + "\\" + filha)
        reg.DeleteKey(reg.HKEY_CURRENT_USER, chave)
    except FileNotFoundError:
        pass


def _e_nosso(reg, chave):
    """A chave `tg` ou `whatsapp` deste usuario abre o Aurora Social?"""
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER,
                         chave + r"\shell\open\command") as k:
            return ARGUMENTO in reg.QueryValueEx(k, "")[0]
    except OSError:
        return False


def remover(base=CHAVE_APP, reg=None):
    """Tira tudo o que `registrar` criou; nao mexe no que e de outro programa."""
    if plataforma.LINUX:
        return remover_linux()
    reg = reg or _winreg()
    if reg is None:
        return False
    teste = base != CHAVE_APP
    classes = base + r"\Classes" if teste else CLASSES
    registrados = base + r"\Registrados" if teste else CHAVE_REGISTRADOS
    try:
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, registrados, 0,
                             reg.KEY_SET_VALUE) as k:
                reg.DeleteValue(k, NOME)
        except FileNotFoundError:
            pass
        for protocolo in PROTOCOLOS:
            _apagar_arvore(reg, classes + "\\" + _classe(protocolo))
            if _e_nosso(reg, classes + "\\" + protocolo):
                _apagar_arvore(reg, classes + "\\" + protocolo)
        _apagar_arvore(reg, base)
        return True
    except OSError:
        return False
