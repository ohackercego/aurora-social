"""Plataforma do Aurora Social: um só lugar para as diferenças Windows/Linux."""
import os
import platform
import shutil
import subprocess
import sys

WIN = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")

EXE = "Aurora Social.exe" if WIN else "aurora-social"
PASTA_DO_SISTEMA = "C:\\Program Files\\Aurora Social" if WIN else "/usr/lib/aurora-social"
LANCADOR = None if WIN else "/usr/bin/aurora-social"
NOME_PACOTE = "aurora-social"


def arquitetura_deb():
    m = platform.machine().lower()
    if m in ("x86_64", "amd64"):
        return "amd64"
    if m in ("aarch64", "arm64"):
        return "arm64"
    return m  # verificar: o workflow só publica amd64 hoje


def nome_deb(versao):
    return "aurora-social_%s_%s.deb" % (versao, arquitetura_deb())


def url_deb(versao):
    return ("https://github.com/ohackercego/aurora-social/releases/download/"
            "%s/%s" % (versao, nome_deb(versao)))


def esta_instalado_no_sistema():
    if WIN or shutil.which("dpkg") is None:
        return False
    r = subprocess.run(["dpkg", "-s", NOME_PACOTE], capture_output=True)
    return r.returncode == 0


def elevacao(comando, grafica=True):
    """Envolve um comando que precisa de root no Linux.

    Com interface gráfica disponível, prefere `pkexec` (pede a senha em
    janela; no WSLg/X11 funciona porque há DISPLAY+bus). Sem display, um
    `sudo` isolado sem terminal trava esperando senha — nesse caso devolve
    o comando cru e quem chama mostra o erro claro. `grafica=False` força o
    caminho sem janela (ex.: quando já roda dentro de um script).
    """
    if WIN:
        return list(comando)
    tem_display = bool(os.environ.get("DISPLAY") or
                       os.environ.get("WAYLAND_DISPLAY"))
    tem_bus = bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS")) or \
        os.path.exists("/run/user/%d/bus" % os.getuid())
    if grafica and tem_display and tem_bus and shutil.which("pkexec"):
        return ["pkexec"] + list(comando)
    if shutil.which("sudo"):
        return ["sudo", "-A"] + list(comando) if \
            os.environ.get("SUDO_ASKPASS") else ["sudo"] + list(comando)
    return list(comando)  # verificar: sem elevação disponível
