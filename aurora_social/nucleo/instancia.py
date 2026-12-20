# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Uma segunda abertura do programa avisa a primeira, que pode estar
escondida na bandeja, para mostrar a janela. No Windows o aviso e um evento
nomeado (por usuario); no Linux e um socket UNIX de datagramas no diretorio
de tempo de execucao do usuario (XDG_RUNTIME_DIR). Se esse diretorio nao
existir ou nao der para gravar, usa uma pasta privada (0700) em TMPDIR ou
/tmp; se nenhum servir, nada acontece."""
import ctypes
import logging
import os
import re
import stat
import sys

SINCRONIZAR = 0x00100000
EVENT_MODIFY_STATE = 0x0002
ESPERA_OK = 0

_SINAL = b"1"
_NOME_SOCKET = "aurora-social-mostrar"
_LIMITE_CAMINHO = 100

log = logging.getLogger("aurora_social.instancia")


def _nome(sufixo=""):
    return "Aurora Social-mostrar-%s%s" % (os.environ.get("USERNAME", ""), sufixo)


def _usuario():
    for nome in ("USER", "LOGNAME", "USERNAME"):
        valor = os.environ.get(nome)
        if valor:
            return valor
    try:
        import getpass
        return getpass.getuser()
    except Exception:
        return ""


def _id_usuario():
    """Parte do nome do socket que identifica o usuario. Sanitizada porque
    USER/LOGNAME podem vir de fora e nao podem conter barras no nome."""
    bruto = _usuario()
    seguro = re.sub(r"[^A-Za-z0-9_.-]", "_", bruto).strip("._")[:32]
    if seguro:
        return seguro
    try:
        return "uid-%d" % os.getuid()          # sem env: id real e estavel
    except (AttributeError, OSError):
        return "sem-usuario"


def _dir_utilizavel(diretorio):
    """XDG_RUNTIME_DIR pode estar definido e ainda assim nao existir ou nao
    permitir gravar (sessao antiga, HOME em rede, container sem runtime)."""
    if not diretorio:
        return False
    try:
        return (os.path.isdir(diretorio) and
                os.access(diretorio, os.W_OK | os.X_OK))
    except OSError:
        return False


def _dir_privado(base):
    """Pasta 0700 por usuario dentro de /tmp (ou TMPDIR): um diretorio
    mundialmente gravavel nao pode deixar outro usuario criar o socket no
    nosso lugar. None se nao der para garantir isso."""
    caminho = os.path.join(base, "aurora-social-%s" % _id_usuario())
    try:
        os.makedirs(caminho, mode=0o700, exist_ok=True)
        if os.path.islink(caminho):
            return None
        modo = os.stat(caminho).st_mode
        if modo & (stat.S_IWGRP | stat.S_IWOTH):
            return None
    except OSError:
        return None
    return caminho if _dir_utilizavel(caminho) else None


def _diretorios_socket():
    """Diretorios candidatos, em ordem de preferencia, sem repetir o mesmo."""
    vistos = set()
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if _dir_utilizavel(xdg):
        vistos.add(os.path.abspath(xdg))
        yield xdg
    for base in (os.environ.get("TMPDIR"), "/tmp"):
        try:
            chave = os.path.abspath(base)
        except (TypeError, ValueError):
            continue
        if chave in vistos or not _dir_utilizavel(base):
            continue
        privado = _dir_privado(base)
        yield privado or base
        vistos.add(chave)


def _montar_caminho(diretorio, sufixo=""):
    nome = "%s-%s%s" % (_NOME_SOCKET, _id_usuario(), sufixo)
    caminho = os.path.join(diretorio, nome + ".sock")
    if len(caminho.encode("utf-8", "replace")) > _LIMITE_CAMINHO:
        import hashlib
        curto = hashlib.sha256(
            caminho.encode("utf-8", "replace")).hexdigest()[:24]
        caminho = os.path.join(diretorio, "%s-%s.sock" % (_NOME_SOCKET, curto))
    return caminho


def _caminhos_socket(sufixo=""):
    """Todos os caminhos possiveis: quem cria e quem avisa percorre a MESMA
    ordem, entao uma queda no XDG nao deixa a segunda abertura sem falar com
    a primeira nem exige reiniciar o programa."""
    for diretorio in _diretorios_socket():
        yield _montar_caminho(diretorio, sufixo)


def _caminho_socket(sufixo="", diretorio=None):
    """Primeiro caminho utilizavel; None se nenhum diretorio servir."""
    if diretorio is not None:
        return _montar_caminho(diretorio, sufixo)
    return next(iter(_caminhos_socket(sufixo)), None)


class _SinalUnix:
    """Ponto de escuta do aviso no Linux: um socket de datagramas, sem
    precisar de accept (o aviso e curto e nao espera resposta)."""

    def __init__(self, caminho):
        import socket
        self.caminho = caminho
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        # Só remove sobra de uma vez que caiu se o caminho for mesmo um
        # socket: nunca apagar um arquivo alheio que apareceu com o mesmo
        # nome (o diretório é privado, mas a defensiva custa pouco).
        try:
            if stat.S_ISSOCK(os.stat(caminho).st_mode):
                os.unlink(caminho)
        except OSError:
            pass
        try:
            self.sock.bind(caminho)
        except OSError:
            self.sock.close()
            raise
        self.sock.settimeout(0.5)

    def esperar(self, milissegundos):
        self.sock.settimeout(max(0, milissegundos) / 1000.0)
        try:
            self.sock.recv(16)
            return True
        except OSError:
            return False

    def fechar(self):
        try:
            self.sock.close()
        finally:
            try:
                os.unlink(self.caminho)
            except OSError:
                pass


def _k32():
    k = ctypes.windll.kernel32
    k.CreateEventW.restype = ctypes.c_void_p
    k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                               ctypes.c_wchar_p]
    k.OpenEventW.restype = ctypes.c_void_p
    k.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int,
                             ctypes.c_wchar_p]
    k.SetEvent.argtypes = [ctypes.c_void_p]
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def criar_sinal(sufixo=""):
    """O sinal que a primeira abertura espera (None se nao der para criar).
    Tenta cada diretorio candidato: um XDG_RUNTIME_DIR velho ou sem permissao
    nao pode impedir a sinalizacao."""
    if sys.platform != "win32":
        for caminho in _caminhos_socket(sufixo):
            try:
                return _SinalUnix(caminho)
            except (OSError, AttributeError) as e:
                log.debug("socket %s indisponível: %s", caminho, e)
        return None
    return _k32().CreateEventW(None, 0, 0, _nome(sufixo)) or None


def esperar(sinal, milissegundos=500):
    """True se alguem acionou o sinal nesse tempo."""
    if not sinal:
        return False
    if isinstance(sinal, _SinalUnix):
        return sinal.esperar(milissegundos)
    return _k32().WaitForSingleObject(sinal, milissegundos) == ESPERA_OK


def acionar(sufixo=""):
    """Avisa a abertura que ja esta rodando; False se nao houver nenhuma."""
    if sys.platform != "win32":
        import socket
        for caminho in _caminhos_socket(sufixo):
            s = None
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                s.settimeout(1.0)
                s.sendto(_SINAL, caminho)
                return True
            except (OSError, AttributeError) as e:
                log.debug("aviso por %s falhou: %s", caminho, e)
            finally:
                if s is not None:
                    s.close()
        return False
    k = _k32()
    h = k.OpenEventW(SINCRONIZAR | EVENT_MODIFY_STATE, 0, _nome(sufixo))
    if not h:
        return False
    try:
        return bool(k.SetEvent(h))
    finally:
        k.CloseHandle(h)


def fechar(sinal):
    if not sinal:
        return
    if isinstance(sinal, _SinalUnix):
        sinal.fechar()
    else:
        _k32().CloseHandle(sinal)
