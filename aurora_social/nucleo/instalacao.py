# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Instalar o Aurora Social a partir de uma copia portatil e criar copias portateis
a partir de uma instalacao (como o NVDA). Sem wxPython.

Tres modos, so no executavel (PyInstaller):
  instalado  a pasta do programa e %LOCALAPPDATA%\\Programs\\Aurora Social, sem
             precisar de administrador; os dados ficam em %APPDATA%\\Aurora Social;
  portatil   qualquer outra pasta. Se existir a pasta `dados` ao lado do
             executavel, os dados ficam nela (leva tudo num pendrive); sem
             ela, ficam em %APPDATA%\\Aurora Social como sempre;
  desenvolvimento  rodando pelo Python: nada disso se aplica.

Instalar copia a pasta do programa, cria os atalhos e a entrada em
"Aplicativos instalados" (HKCU), que chama `Aurora Social.exe --desinstalar`.
"""
import contextlib
import getpass
import logging
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from aurora_social import NOME, VERSAO, config
from aurora_social.nucleo import modulos
from aurora_social.nucleo import pacote_de_modulos as pm
from aurora_social.nucleo import plataforma

log = logging.getLogger("aurora_social.instalacao")

EXE = plataforma.EXE
PASTA_DADOS_PORTATIL = "dados"
# O nome do app ANTES do rebrand: a pasta em %APPDATA% e o banco que o
# migrador de dados antigos procura no disco. Nao e o nome de agora, e sim o
# que existe nos computadores de quem ja usava o programa.
NOME_DO_APP_ANTIGO = "TeleZapp"
CHAVE_DESINSTALAR = (r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
                     r"\Aurora Social")
# O que nao vai quando os dados sao levados de um lugar para outro
NAO_LEVAR = {"logs", "temp", "restauracao", "antes-da-restauracao",
             "antes-da-instalacao", "webview", "logs-exportados"}   # o cifrado so vale neste PC


class ErroInstalacao(Exception):
    """O texto e dito a pessoa."""


# ------------------------------------------------------------------- modo
def pasta_do_programa():
    """A pasta do executavel; None se rodando pelo Python."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return None


def pasta_de_instalacao_padrao():
    if plataforma.LINUX:
        return plataforma.PASTA_DO_SISTEMA
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Programs", NOME)


def _igual(a, b):
    return os.path.normcase(os.path.abspath(a)) == \
        os.path.normcase(os.path.abspath(b))


def modo(programa=None):
    if plataforma.LINUX and plataforma.esta_instalado_no_sistema():
        return "instalado"
    programa = programa or pasta_do_programa()
    if not programa:
        return "desenvolvimento"
    if os.path.isfile(os.path.join(programa, "instalado.txt")):
        return "instalado"
    return "portatil"


def dados_portateis(programa=None):
    """A pasta `dados` ao lado do executavel, se existir (senao None)."""
    programa = programa or pasta_do_programa()
    if not programa:
        return None
    p = os.path.join(programa, PASTA_DADOS_PORTATIL)
    return p if os.path.isdir(p) else None


def _xdg_caminho(variavel, padrao):
    """Pasta XDG: variavel de ambiente, senao `~/.local/share/<padrao>`.

    `variavel` e o nome da variavel XDG (ex.: XDG_DATA_HOME). Tambem aceita
    um valor entre aspas vindo de `~/.config/user-dirs.dirs`, que e onde o
    GNOME/KDE guarda a pasta da area de trabalho quando ela nao e `~/Desktop`.
    """
    valor = os.environ.get(variavel, "").strip().strip('"')
    base = valor or os.path.join(os.path.expanduser("~"), ".local", "share")
    base = os.path.abspath(os.path.expandvars(os.path.expanduser(base)))
    return os.path.join(base, padrao)


def _xdg_diretorio_usuario(variavel, padrao):
    """XDG_DATA_HOME / XDG_DESKTOP_DIR, com user-dirs.dirs como fallback."""
    valor = os.environ.get(variavel, "").strip().strip('"')
    if valor:
        return os.path.abspath(os.path.expandvars(os.path.expanduser(valor)))
    arquivo = os.path.join(os.path.expanduser("~"), ".config",
                           "user-dirs.dirs")
    try:
        with open(arquivo, encoding="utf-8") as f:
            for linha in f:
                if linha.strip().startswith(variavel + "="):
                    valor = linha.split("=", 1)[1].strip().strip('"')
                    return os.path.abspath(os.path.expandvars(
                        os.path.expanduser(valor)))
    except OSError:
        pass
    return os.path.join(os.path.expanduser("~"), padrao)


def dados_do_computador():
    """Onde a versao instalada guarda os dados.

    Windows: %APPDATA%\\Aurora Social. Linux: $XDG_DATA_HOME/aurora-social
    (ou ~/.local/share/aurora-social). Respeita AURORA_SOCIAL_DADOS e, para
    nao perder dados de quem ja usava a versao anterior no Linux, a pasta
    legada ~/Aurora Social quando ela existe e a nova ainda nao.
    """
    sobre = os.environ.get("AURORA_SOCIAL_DADOS")
    if sobre:
        return sobre
    if plataforma.LINUX:
        novo = _xdg_caminho("XDG_DATA_HOME", "aurora-social")
        legado = os.path.join(os.environ.get("APPDATA") or
                              os.path.expanduser("~"), NOME)
        if not os.path.exists(novo) and os.path.isdir(legado):
            log.info("dados no caminho legado %s (XDG: %s)", legado, novo)
            return legado
        return novo
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, NOME)


# ------------------------------------------------------------------ copiar
def faixa(progresso, inicio, fim):
    """Um `progresso(pct, texto)` que leva o avanco de 0 a 100 de uma etapa
    para a faixa [inicio, fim] do avanco total."""
    if progresso is None:
        return None

    def mapeado(pct, texto=""):
        total = None if pct is None else inicio + pct * (fim - inicio) / 100
        progresso(total, texto)
    return mapeado


def _copiar_programa(origem, destino, passo=None, excluir=()):
    """Copia a pasta do programa, sem a pasta `dados`, a marca de instalado,
    a lista de modulos e os arquivos em `excluir` (caminhos relativos com
    `/`, dos modulos que a pessoa nao quis). `passo(feito, total)`: bytes ja
    copiados."""
    ignorados = (PASTA_DADOS_PORTATIL, "instalado.txt",
                 pm.LISTA, pm.APAGAR_DADOS)
    arquivos, total = [], 0
    for raiz, pastas, nomes in os.walk(origem):
        if _igual(raiz, origem):
            pastas[:] = [p for p in pastas if p not in ignorados]
            nomes = [n for n in nomes if n not in ignorados]
        rel = os.path.relpath(raiz, origem)
        alvo = destino if rel == "." else os.path.join(destino, rel)
        arquivos.append((alvo, None))
        for n in nomes:
            if excluir and (n if rel == "." else
                            rel.replace(os.sep, "/") + "/" + n) in excluir:
                continue
            de = os.path.join(raiz, n)
            tam = os.path.getsize(de)
            arquivos.append((os.path.join(alvo, n), de))
            total += tam
    feito = 0
    for alvo, de in arquivos:
        if de is None:
            os.makedirs(alvo, exist_ok=True)
            continue
        shutil.copy2(de, alvo)
        feito += os.path.getsize(de)
        if passo:
            passo(feito, max(total, 1))


def _copiar_dados(origem, destino, progresso=None):
    """Copia os dados de um lugar para o outro (bancos pelo mecanismo do
    SQLite, que e seguro com o app aberto) e acerta os caminhos das
    midias no banco novo."""
    from aurora_social.nucleo import backup as bk
    os.makedirs(destino, exist_ok=True)
    lista = []
    for raiz, pastas, arquivos in os.walk(origem):
        rel = os.path.relpath(raiz, origem)
        if rel == ".":
            pastas[:] = [p for p in pastas if p not in NAO_LEVAR]
        alvo = destino if rel == "." else os.path.join(destino, rel)
        lista.append((alvo, None, None))
        for nome in arquivos:
            if not nome.endswith(("-wal", "-shm", ".tmp", ".lock")):
                lista.append((alvo, os.path.join(raiz, nome), nome))
    n = sum(1 for _, de, _n in lista if de)
    feitos = 0
    for alvo, de, nome in lista:
        os.makedirs(alvo, exist_ok=True)
        if de is None:
            continue
        try:
            bk._copia_consistente(de, os.path.join(alvo, nome))
        except OSError:
            log.warning("não copiei %s", nome)
        feitos += 1
        if progresso:
            progresso(feitos, max(n, 1))
    bk._acertar_caminhos_das_midias(
        os.path.join(destino, "aurora_social.db"),
        os.path.join(origem, "midias"), os.path.join(destino, "midias"))
    base = os.path.join(destino, "contas")
    if os.path.isdir(base):
        for conta_id in os.listdir(base):
            bk._acertar_caminhos_das_midias(
                os.path.join(base, conta_id, "conversas.db"),
                os.path.join(origem, "contas", conta_id, "midias"),
                os.path.join(base, conta_id, "midias"))


def _guardar_pasta(caminho, sufixo):
    """Tira uma pasta do caminho (renomeando) para dar lugar a outra."""
    novo = "%s.%s" % (caminho, sufixo)
    n = 1
    while os.path.exists(novo):
        n += 1
        novo = "%s.%s%d" % (caminho, sufixo, n)
    os.rename(caminho, novo)
    return novo


# ------------------------------------------------------------------ atalhos
def escrever_desktop(caminho, nome, argumentos, comentario="", icone=NOME,
                     categorias="", tipos_mime="", diretorio="",
                     adicionais=()):
    """Escreve um arquivo .desktop (Freedesktop) no caminho dado.

    `argumentos` e a lista do campo Exec; o chamador inclui `%u`/`%F` quando
    o programa recebe arquivos ou links. Aspas e caracteres especiais sao
    escapados com `shlex.join`, para caminhos com espacos ou acentos.
    """
    os.makedirs(os.path.dirname(os.path.abspath(caminho)), exist_ok=True)
    linhas = ["[Desktop Entry]", "Type=Application",
              "Name=%s" % nome, "Exec=%s" % shlex.join(
                  [str(a) for a in argumentos])]
    if comentario:
        linhas.append("Comment=%s" % comentario)
    if icone:
        linhas.append("Icon=%s" % icone)
    linhas.append("Terminal=false")
    if diretorio:
        linhas.append("Path=%s" % diretorio)
    if categorias:
        linhas.append("Categories=%s" % categorias)
    if tipos_mime:
        linhas.append("MimeType=%s" % tipos_mime)
    linhas += [str(x) for x in adicionais]
    with open(caminho, "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    try:
        os.chmod(caminho, 0o755)      # atalho da area de trabalho executavel
    except OSError:
        pass
    log.info("atalho .desktop escrito em %s", caminho)


def _atalho(caminho_lnk, alvo, pasta_de_trabalho):
    """Cria um atalho: .lnk no Windows, .desktop no Linux (sem PowerShell)."""
    if plataforma.LINUX or caminho_lnk.endswith(".desktop"):
        escrever_desktop(caminho_lnk, NOME, [alvo],
                         "Mensagens do WhatsApp e do Telegram, feito para "
                         "leitores de tela.",
                         categorias="InstantMessaging;Chat;Network;",
                         diretorio=pasta_de_trabalho)
        return
    os.makedirs(os.path.dirname(caminho_lnk), exist_ok=True)
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
              "$env:TZ_LNK);$s.TargetPath=$env:TZ_ALVO;"
              "$s.WorkingDirectory=$env:TZ_PASTA;$s.Save()")
    env = dict(os.environ, TZ_LNK=caminho_lnk, TZ_ALVO=alvo,
               TZ_PASTA=pasta_de_trabalho)
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env=env, capture_output=True, timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not os.path.isfile(caminho_lnk):
        raise ErroInstalacao("Não consegui criar o atalho %s." %
                             os.path.basename(caminho_lnk))


FOLDERID_DESKTOP = "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"
FOLDERID_PROGRAMS = "{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}"


def _pasta_conhecida(guid):
    """Pasta especial do Windows (a area de trabalho pode estar no OneDrive
    ou em outro lugar, entao nao da para montar o caminho na mao). None se o
    Windows nao responder."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD),
                        ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]
        import uuid
        u = uuid.UUID(guid)
        g = GUID(u.time_low, u.time_mid, u.time_hi_version,
                 (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        saida = ctypes.c_wchar_p()
        r = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(g), 0, None, ctypes.byref(saida))
        if r != 0 or not saida.value:
            return None
        caminho = saida.value
        ctypes.windll.ole32.CoTaskMemFree(saida)
        return caminho
    except Exception:
        log.warning("não consegui perguntar ao Windows a pasta %s", guid)
        return None


def _caminhos_dos_atalhos():
    """(atalho do menu, atalho da area de trabalho).

    Windows: .lnk em Start Menu/Programs e na area de trabalho (que pode
    estar no OneDrive). Linux: .desktop em $XDG_DATA_HOME/applications e na
    pasta XDG_DESKTOP_DIR (user-dirs.dirs quando a variavel nao existe).
    """
    if plataforma.LINUX:
        # XDG_DATA_HOME e a raiz XDG (padrao ~/.local/share), nao uma subpasta
        base_xdg = os.environ.get("XDG_DATA_HOME", "").strip().strip('"')
        if not base_xdg:
            base_xdg = os.path.join(os.path.expanduser("~"), ".local", "share")
        aplicacoes = os.path.join(os.path.abspath(os.path.expandvars(
            os.path.expanduser(base_xdg))), "applications")
        area = _xdg_diretorio_usuario("XDG_DESKTOP_DIR", "Desktop")
        return (os.path.join(aplicacoes, NOME + ".desktop"),
                os.path.join(area, NOME + ".desktop"))
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    programas = _pasta_conhecida(FOLDERID_PROGRAMS) or os.path.join(
        appdata, "Microsoft", "Windows", "Start Menu", "Programs")
    area = _pasta_conhecida(FOLDERID_DESKTOP) or os.path.join(
        os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Desktop")
    return (os.path.join(programas, NOME + ".lnk"),
            os.path.join(area, NOME + ".lnk"))


def _registrar(destino):
    # No Linux o pacote .deb ja registra o programa no dpkg; nao ha registro
    # HKCU de "Aplicativos instalados" e winreg nao existe.
    if plataforma.LINUX:
        log.info("instalação Linux: pacote registrado pelo dpkg, sem HKCU")
        return
    import winreg
    exe = os.path.join(destino, EXE)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, CHAVE_DESINSTALAR, 0,
                            winreg.KEY_SET_VALUE) as k:
        for nome, valor in (
                ("DisplayName", NOME),
                ("DisplayVersion", VERSAO),
                ("Publisher", "Juan Mathews Rebello Santos"),
                ("InstallLocation", destino),
                ("DisplayIcon", exe),
                ("UninstallString", '"%s" --desinstalar' % exe)):
            winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)


def renovar_registro(programa=None):
    """Instalado: poe em dia no "Aplicativos instalados" do Windows a versao
    (e a pasta) do programa que esta rodando. O instalador grava o registro uma
    vez; a atualizacao pela janela so troca os arquivos, e o desinstalador
    seguia mostrando a versao de quando se instalou. True se mudou algo."""
    if plataforma.LINUX:
        # A versao vem do pacote .deb (dpkg -s), nao do registro do Windows.
        log.info("registro do desinstalador e mantido pelo dpkg no Linux")
        return False
    if sys.platform != "win32" or modo(programa) != "instalado":
        return False
    import winreg
    programa = programa or pasta_do_programa()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_DESINSTALAR, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as k:
            atual = winreg.QueryValueEx(k, "DisplayVersion")[0]
            local = winreg.QueryValueEx(k, "InstallLocation")[0]
            if atual == VERSAO and _igual(local, programa):
                return False
            exe = os.path.join(programa, EXE)
            for nome, valor in (("DisplayVersion", VERSAO),
                                ("InstallLocation", programa),
                                ("DisplayIcon", exe),
                                ("UninstallString",
                                 '"%s" --desinstalar' % exe)):
                winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)
    except OSError:
        return False        # nao ha registro (portatil) ou nao deu para gravar
    log.info("registro do desinstalador posto em dia: versão %s", VERSAO)
    return True


def _desregistrar():
    if plataforma.LINUX:
        # dpkg e a fonte da verdade no Linux: nada a apagar no HKCU.
        log.info("desinstalação Linux: registro dpkg removido pelo apt")
        return
    import winreg
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CHAVE_DESINSTALAR)
    except FileNotFoundError:
        pass


# ------------------------------------------------- pacote do instalador
@contextlib.contextmanager
def extrair_pacote(arquivo_zip, progresso=None):
    """Para o instalador de um arquivo so: extrai o zip do programa numa
    pasta de trabalho, entrega a pasta Aurora Social de dentro e a apaga depois.
    `progresso(pct, texto)`: o avanco da extracao, de 0 a 100."""
    from aurora_social.nucleo import atualizador
    base = os.path.join(os.environ.get("LOCALAPPDATA") or
                        os.path.expanduser("~"), "Aurora Social-instalador")
    pasta = os.path.join(base, str(os.getpid()))
    try:
        try:
            yield atualizador.extrair(arquivo_zip, pasta, (
                lambda f, t: progresso(f * 100 / max(t, 1),
                                       "Extraindo o programa"))
                if progresso else None)
        except atualizador.ErroAtualizacao as e:
            raise ErroInstalacao(str(e))
    finally:
        shutil.rmtree(pasta, ignore_errors=True)
        try:
            os.rmdir(base)
        except OSError:
            pass


def modulos_da_instalacao(pasta):
    """Os modulos instalados em `pasta`, se ali ja ha uma instalacao do
    Aurora Social; None se nao ha (instalacao nova)."""
    if not os.path.isfile(os.path.join(pasta, "instalado.txt")):
        return None
    return pm.instalados_em(pasta)


def _escolha_de_modulos(programa, modulos_marcados):
    """(excluir, lista a gravar ou None) para a escolha da pessoa. Sem
    manifesto no pacote (copia antiga ou pelo codigo), tudo vai."""
    manifesto = pm.ler_manifesto(programa)
    if modulos_marcados is None or not manifesto:
        return set(), None
    marcados = pm.normalizar(modulos_marcados)
    excluir = pm.arquivos_a_pular(manifesto, marcados)
    todos = [c for c in modulos.codigos() if c in manifesto]
    return excluir, (None if set(marcados) >= set(todos) else marcados)


def _gravar_escolha(pasta, lista):
    """Grava a lista de modulos so se a pessoa tirou algum (com tudo, a
    lista ficaria velha quando uma versao nova trouxesse um modulo)."""
    if lista is not None:
        pm.gravar_lista(pasta, lista)


# ----------------------------------------------------------------- instalar
def instalar_deb(arquivo=None, versao=None, progresso=None):
    """Instala o .deb do Aurora Social no Linux via apt (ou dpkg -x como fallback)."""
    versao = versao or VERSAO
    arquivo = arquivo or plataforma.nome_deb(versao)
    if progresso:
        progresso(0, "Baixando o pacote Linux")
    if not os.path.isfile(arquivo):
        import urllib.request
        urllib.request.urlretrieve(plataforma.url_deb(versao), arquivo)
    cmd = plataforma.elevacao(["apt", "install", "-y", arquivo])
    # pkexec/sudo sem terminal (o instalador roda dentro do app): sem
    # elevacao grafica o apt falha com "requires root privileges" cru.
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        detalhe = (r.stderr or r.stdout or "").strip()
        if "root privileges" in detalhe or "permission denied" in detalhe.lower() or "autenticacao" in detalhe.lower() or "authentication" in detalhe.lower():
            detalhe = ("Precisa de permissao de administrador para instalar. "
                       "Feche o Aurora e rode no terminal: "
                       "sudo apt install -y %s " % arquivo + detalhe)
        raise ErroInstalacao("Não consegui instalar o .deb: %s" % detalhe[-600:])
    return "/usr/bin/aurora-social"


def desinstalar_deb(apagar_dados=False):
    """Remove o pacote .deb com apt (elevacao). No Linux os dados ficam na
    pasta XDG e nao sao apagados pelo pacote; so os remove se pedido."""
    cmd = plataforma.elevacao(["apt", "remove", "-y", plataforma.NOME_PACOTE])
    log.info("removendo pacote Linux: %s", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise ErroInstalacao("Não consegui remover o pacote %s: %s" % (
            plataforma.NOME_PACOTE, r.stderr[-400:]))
    if apagar_dados:
        dados = dados_do_computador()
        shutil.rmtree(dados, ignore_errors=True)
        log.info("dados removidos: %s", dados)
    return True


def instalar(programa, destino=None, atalho_menu=True, atalho_area=False,
             levar_dados_de=None, fazer_atalho=_atalho,
             registrar=_registrar, progresso=None, modulos_marcados=None,
             apagar_dados_de=()):
    """Instala a copia que esta em `programa` em `destino` (padrao:
    %LOCALAPPDATA%\\Programs\\Aurora Social). `levar_dados_de`: pasta de dados
    portatil cujo conteudo vai para %APPDATA%\\Aurora Social (o que ja havia la
    fica em `antes-da-instalacao`). `modulos_marcados`: os modulos que a
    pessoa quer (None = todos); os que estavam instalados e nao foram
    marcados saem, porque a pasta inteira e trocada. `apagar_dados_de`: dos
    modulos removidos, os que tem os dados apagados (o programa cumpre ao
    abrir). Devolve o caminho do executavel novo."""
    destino = os.path.abspath(destino or pasta_de_instalacao_padrao())
    if not os.path.isfile(os.path.join(programa, EXE)):
        raise ErroInstalacao("Não achei o %s em %s." % (EXE, programa))
    if _igual(programa, destino):
        raise ErroInstalacao("Esta cópia já está nessa pasta.")
    if _igual(programa, os.path.dirname(destino)) or \
            os.path.normcase(destino).startswith(
                os.path.normcase(os.path.abspath(programa)) + os.sep):
        raise ErroInstalacao("Escolha uma pasta fora da pasta do programa.")
    nova = destino + ".nova"
    antiga = None
    try:
        if os.path.exists(nova):
            shutil.rmtree(nova)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        levando = bool(levar_dados_de)
        etapa = faixa(progresso, 0, 60 if levando else 90)
        if progresso:
            progresso(0, "Copiando o programa")
        excluir, lista = _escolha_de_modulos(programa, modulos_marcados)
        _copiar_programa(programa, nova, (lambda f, t: etapa(
            f * 100 / t, "Copiando o programa")) if etapa else None, excluir)
        _gravar_escolha(nova, lista)
        if apagar_dados_de:
            pm.pedir_apagar_dados(nova, apagar_dados_de)
        with open(os.path.join(nova, "instalado.txt"), "w",
                  encoding="utf-8") as f:
            f.write("Esta pasta é uma instalação do Aurora Social %s.\n" % VERSAO)
        if os.path.exists(destino):
            try:
                antiga = _guardar_pasta(destino, "antiga")
            except OSError:
                raise ErroInstalacao(
                    "Não consegui trocar a instalação que já existe em %s. "
                    "Feche o Aurora Social instalado e tente de novo." % destino)
        os.rename(nova, destino)
    except BaseException:
        shutil.rmtree(nova, ignore_errors=True)
        if antiga and not os.path.exists(destino):
            os.rename(antiga, destino)
            antiga = None
        raise
    if antiga:
        shutil.rmtree(antiga, ignore_errors=True)
    exe = os.path.join(destino, EXE)
    if levar_dados_de:
        if progresso:
            progresso(60, "Levando os dados")
        alvo = dados_do_computador()
        if os.path.isdir(alvo):
            guardada = _guardar_pasta(alvo, "antes-da-instalacao-%s" %
                                      time.strftime("%Y%m%d-%H%M%S"))
            log.info("dados anteriores guardados em %s", guardada)
        etapa_dados = faixa(progresso, 60, 95)
        _copiar_dados(levar_dados_de, alvo, (lambda f, t: etapa_dados(
            f * 100 / t, "Levando os dados")) if etapa_dados else None)
    if progresso:
        progresso(95, "Criando os atalhos")
    menu, area = _caminhos_dos_atalhos()
    avisos = []
    for quer, lnk in ((atalho_menu, menu), (atalho_area, area)):
        if quer:
            try:
                fazer_atalho(lnk, exe, destino)
            except Exception as e:
                log.warning("atalho %s: %s", lnk, e)
                avisos.append(str(e))
    try:
        registrar(destino)
    except Exception as e:
        log.warning("registro de desinstalação: %s", e)
        avisos.append("Não consegui criar a entrada em Aplicativos "
                      "instalados.")
    if progresso:
        progresso(100, "Instalado")
    return exe, avisos


# ------------------------------------------------------------ criar portatil
def criar_portatil(programa, pasta_destino, levar_dados_de=None,
                   progresso=None, modulos_marcados=None):
    """Cria `pasta_destino\\Aurora Social` com o programa e a pasta `dados` (vazia
    ou com os dados de `levar_dados_de`). Devolve o caminho da pasta."""
    if not os.path.isfile(os.path.join(programa, EXE)):
        raise ErroInstalacao("Não achei o %s em %s." % (EXE, programa))
    alvo = os.path.join(os.path.abspath(pasta_destino), NOME)
    if os.path.exists(alvo) and os.listdir(alvo):
        raise ErroInstalacao(
            "A pasta %s já existe e não está vazia. Escolha outro lugar ou "
            "apague essa pasta." % alvo)
    if os.path.normcase(alvo).startswith(
            os.path.normcase(os.path.abspath(programa)) + os.sep):
        raise ErroInstalacao("Escolha um lugar fora da pasta do programa.")
    try:
        if os.path.isdir(alvo):
            os.rmdir(alvo)
        etapa = faixa(progresso, 0, 50 if levar_dados_de else 100)
        if progresso:
            progresso(0, "Copiando o programa")
        excluir, lista = _escolha_de_modulos(programa, modulos_marcados)
        _copiar_programa(programa, alvo, (lambda f, t: etapa(
            f * 100 / t, "Copiando o programa")) if etapa else None, excluir)
        _gravar_escolha(alvo, lista)
        dados = os.path.join(alvo, PASTA_DADOS_PORTATIL)
        os.makedirs(dados)
        if levar_dados_de:
            etapa_dados = faixa(progresso, 50, 100)
            if progresso:
                progresso(50, "Copiando os dados")
            _copiar_dados(levar_dados_de, dados, (
                lambda f, t: etapa_dados(f * 100 / t, "Copiando os dados"))
                if etapa_dados else None)
    except BaseException:
        shutil.rmtree(alvo, ignore_errors=True)
        raise
    return alvo


# --------------------------------------------------------------- desinstalar
def _tirar_da_inicializacao(programa):
    """A entrada de abrir ao entrar no Windows, se for desta instalacao (a de
    uma copia portatil fica)."""
    try:
        from aurora_social.nucleo import inicializacao
        if os.path.normcase(programa) in os.path.normcase(
                inicializacao.linha_atual()):
            inicializacao.definir(False)
    except Exception:
        log.warning("não consegui tirar o %s da inicialização", NOME)


def _apagar_depois_linux(pastas, arquivos):
    """Equivalente Linux do cmd de limpeza: um script `sh` que espera o
    programa fechar e remove pastas/arquivos com `rm`. Tudo escapado por
    `shlex.quote` (nomes com espaco ou aspas nao viram comandos)."""
    linhas = ["#!/bin/sh",
              "# limpeza diferida gerada pelo Aurora Social",
              "i=0", "while [ \"$i\" -lt 60 ]; do", "  resta=0"]
    for p in pastas:
        linhas.append("  [ -e %s ] && resta=1" % shlex.quote(str(p)))
    linhas += ["  [ \"$resta\" -eq 0 ] && break", "  sleep 2",
               "  i=$((i+1))", "done"]
    for a in arquivos:
        linhas.append("rm -f -- %s 2>/dev/null || :" % shlex.quote(str(a)))
    for p in pastas:
        linhas.append("rm -rf -- %s 2>/dev/null || :" % shlex.quote(str(p)))
    script = os.path.join(tempfile.gettempdir(),
                          "aurora-social-apagar-%d.sh" % os.getpid())
    with open(script, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(linhas) + "\n")
    try:
        os.chmod(script, 0o755)
    except OSError:
        pass
    # start_new_session: o script sobrevive ao processo que o chamou
    subprocess.Popen(["sh", script], cwd=os.path.expanduser("~"),
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log.info("limpeza diferida iniciada: %s", script)
    return script


def _apagar_depois(pastas, arquivos):
    """Um processo separado apaga o que este nao conseguiu: a pasta do
    programa (o executavel esta em uso) e, se pedido, a de dados (o banco e
    o log estao abertos). Tenta por 2 minutos, ate o programa terminar de
    fechar. Roda fora dessas pastas: a pasta atual de um processo nao pode
    ser apagada, e a do programa e a pasta atual de quem abriu pelo atalho."""
    # No Linux o arquivo em uso pode ser apagado (unlink) mesmo com o
    # processo aberto, mas esperamos um pouco para a pasta inteira sair.
    # Um script `sh` separado, fora das pastas, faz a limpeza em segundo plano.
    if plataforma.LINUX:
        _apagar_depois_linux(pastas, arquivos)
        return
    comandos = ['del /f /q "%s" 2>nul' % a for a in arquivos]
    comandos += ['rmdir /s /q "%s" 2>nul' % p for p in pastas]
    # no cmd, o `if` engole o resto da linha: cada um vai entre parenteses
    falta = " & ".join('(if exist "%s" set f=1)' % p for p in pastas)
    # `timeout` volta na hora sem console; `ping` espera de verdade
    linha = ('for /l %%i in (1,1,60) do (ping -n 3 127.0.0.1 >nul & %s & '
             'set "f=" & %s & (if not defined f exit))' % (
                 " & ".join(comandos), falta))
    fora = os.environ.get("SystemRoot") or os.path.expanduser("~")
    subprocess.Popen(
        'cmd /v:off /c "%s"' % linha, cwd=fora,
        # sem DETACHED_PROCESS: com ele o laco `for` do cmd nao roda
        creationflags=(
            getattr(subprocess, "CREATE_NO_WINDOW", 0) |
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)))


def desinstalar(programa=None, apagar_dados=False, dados=None):
    """Tira os atalhos, o registro, a abertura com o Windows e, se pedido,
    os dados. O que estiver em uso (a pasta do programa, os dados do
    programa aberto) e apagado por um processo separado logo depois que este
    terminar: quem chama precisa fechar o programa de verdade em seguida."""
    programa = programa or pasta_do_programa()
    if not programa or modo(programa) != "instalado":
        raise ErroInstalacao("Isto não é uma instalação do %s." % NOME)
    sobras = []
    for lnk in _caminhos_dos_atalhos():
        try:
            os.remove(lnk)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("não consegui apagar o atalho %s: %s", lnk, e)
            sobras.append(lnk)
    try:
        _desregistrar()
    except Exception:
        log.warning("não consegui tirar a entrada de Aplicativos instalados")
    from aurora_social.nucleo import protocolos
    if not protocolos.remover():
        log.warning("não consegui tirar o registro dos links")
    _tirar_da_inicializacao(programa)
    pastas = [programa]
    # o resto do que o programa cria fora das duas pastas: sobras de uma
    # atualizacao ao lado da pasta do programa, as fotos de grupo no %temp% e
    # a pasta de trabalho do instalador de um arquivo so
    from aurora_social.nucleo import atualizador, grupo
    for p in (atualizador.pasta_de_espera(programa),
              atualizador.pasta_antiga(programa),
              programa.rstrip("\\/") + ".nova",
              grupo.pasta_antiga_das_fotos(),
              os.path.join(os.environ.get("LOCALAPPDATA") or
                           os.path.expanduser("~"), "Aurora Social-instalador")):
        shutil.rmtree(p, ignore_errors=True)
        if os.path.exists(p):
            pastas.append(p)
    try:
        os.remove(atualizador.marca_de_falha(programa))
    except FileNotFoundError:
        pass
    except OSError:
        sobras.append(atualizador.marca_de_falha(programa))
    if apagar_dados:
        dados = dados or dados_do_computador()
        shutil.rmtree(dados, ignore_errors=True)
        if os.path.exists(dados):
            pastas.append(dados)
    log.info("desinstalado (dados %s); a pasta do programa sai quando ele "
             "fechar", "apagados" if apagar_dados else "mantidos")
    _apagar_depois(pastas, sobras)


def migrar_dados_legado():
    r"""A versao Aurora Social guarda os dados em %APPDATA%\Aurora Social; a
    instalacao antiga (nome anterior, TeleZapp) usava %APPDATA%\TeleZapp. Se houver
    dados antigos e a pasta nova ainda nao existir, move a pasta inteira,
    renomeia o banco principal e atualiza os ids internos gravados. Se a pasta
    nova existe mas ainda nao tem uso de verdade (nenhum banco nem
    configuracao), traz o conteudo item a item. Chamada no inicio da
    abertura, antes de o registro criar a pasta nova. Devolve (fez, motivo)
    para a abertura avisar quando a pasta antiga estiver presa em uso."""
    import shutil
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    antigo = os.path.join(base, NOME_DO_APP_ANTIGO)
    novo = os.path.join(base, NOME)
    if not os.path.isdir(antigo):
        return False, ""
    sem_uso = not any(os.path.exists(os.path.join(
        novo, n)) for n in ("aurora_social.db", "telezapp.db", "config.json"))
    if os.path.isdir(novo) and not sem_uso:
        return False, ""          # ja tem dados de verdade: nao mexe
    try:
        if not os.path.isdir(novo):
            os.rename(antigo, novo)
        else:
            for item in os.listdir(antigo):
                origem = os.path.join(antigo, item)
                destino = os.path.join(novo, item)
                if os.path.exists(destino):
                    continue
                shutil.move(origem, destino)
            shutil.rmtree(antigo, ignore_errors=True)
    except OSError as e:
        return False, ("a pasta do %s anterior esta em uso ou travada "
                       "(%s); feche o programa anterior e abra o %s de "
                       "novo para trazer seus dados" % ("Aurora Social", e, NOME))
    db_antigo = os.path.join(novo, "telezapp.db")
    db_novo = os.path.join(novo, "aurora_social.db")
    if os.path.isfile(db_antigo) and not os.path.exists(db_novo):
        try:
            os.rename(db_antigo, db_novo)
        except OSError:
            pass
    for raiz, _, arquivos in os.walk(novo):
        for nome in arquivos:
            if not nome.endswith((".json", ".txt", ".ini")):
                continue
            caminho = os.path.join(raiz, nome)
            try:
                with open(caminho, encoding="utf-8") as f:
                    t = f.read()
                t2 = t.replace("telezapp", "aurora_social").replace(
                    "TeleZapp", "Aurora Social")
                if t2 != t:
                    with open(caminho, "w", encoding="utf-8") as f:
                        f.write(t2)
            except (OSError, UnicodeDecodeError):
                pass
    return True, ""
