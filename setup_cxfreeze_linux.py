"""cx_Freeze: gera a pasta do programa Linux (`aurora-social` + `lib/`).

Uso:
    python setup_cx.py build_exe --build-exe dist-linux-build/aurora-social

O `ferramentas/empacotar/empacotar-linux.sh` consome essa pasta (precisa do
executável `aurora-social` e das dependências ao lado) e monta o `.deb`.

Equivalente ao `ferramentas/empacotar/Aurora Social Linux.spec` do PyInstaller:
mesmos pacotes coletados, mesmos dados (ajuda, sons, imagens, binários dos
provedores) e o worker do Prism compilado junto.

Armadilhas já custaram release quebrado aqui:
1. Os `*_pb2` do neonize fazem `from waAdv import ...` (import absoluto). No
   fonte funciona porque `neonize/proto` entra no sys.path; no congelado não.
   Sem esses pacotes no topo de `lib/`, a conexão do WhatsApp cai.
2. O cx_Freeze perde o bit de execução ao copiar arquivos: o `prism_worker`
   e o launcher precisam de `chmod +x` depois do build.
"""
from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

from cx_Freeze import Executable, setup

RAIZ = Path(__file__).resolve().parent
# o venv do build (o mesmo Python que roda este script)
VENV = Path(sys.prefix) / "lib" / ("python%d.%d" % sys.version_info[:2]) / "site-packages"


def _incluir(caminho: Path, destino: str) -> tuple[str, str]:
    return (str(caminho), destino)


_include_files = [
    _incluir(RAIZ / "aurora_social" / "ajuda", "aurora_social/ajuda"),
    _incluir(RAIZ / "aurora_social" / "sons", "aurora_social/sons"),
    _incluir(RAIZ / "aurora_social" / "imagens", "aurora_social/imagens"),
    _incluir(RAIZ / "aurora_social" / "provedores" / "bin",
             "aurora_social/provedores/bin"),
]

# Mesmos pacotes coletados pelo spec do PyInstaller. Os que não existem no
# Linux (winrt/comtypes) são ignorados pelo cx_Freeze.
_pacotes = [
    "aurora_social", "neonize", "magic", "pyzipper", "emoji", "av",
    "truststore", "pytgcalls", "discord", "livekit", "sounddevice",
    "soundcard", "telethon", "wx", "aiohttp", "cv2",
]

setup(
    name="aurora-social",
    version=__import__("aurora_social").VERSAO,
    options={"build_exe": {
        "include_files": _include_files,
        "packages": _pacotes,
        "include_msvcr": False,
        # o mesmo pacote de módulos do programa, sem os testes
        "excludes": ["tkinter", "matplotlib", "pandas"],
    }},
    executables=[
        Executable("ferramentas/empacotar/iniciar.py",
                   target_name="aurora-social"),
        Executable("aurora_social/provedores/bin/prism_worker.py",
                   target_name="prism_worker"),
    ],
)


def _saida() -> Path:
    """A pasta do build (o argumento de --build-exe, ou o padrão)."""
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--build-exe" and i + 1 < len(argv):
            return Path(argv[i + 1])
    for a in argv:
        if a.startswith("--build-exe="):
            return Path(a.split("=", 1)[1])
    return Path("build/exe")


def _pos_build() -> None:
    saida = _saida()
    lib = saida / "lib"
    if not lib.is_dir():
        return
    # protobufs do neonize no topo de lib/ (ver armadilha 1)
    proto = VENV / "neonize" / "proto"
    if proto.is_dir():
        for nome in os.listdir(proto):
            origem = proto / nome
            destino = lib / nome
            if origem.is_dir() and not destino.exists():
                shutil.copytree(origem, destino)
    # bit de execução (ver armadilha 2)
    for alvo in (lib / "aurora_social" / "provedores" / "bin" / "prism_worker",
                 saida / "aurora-social"):
        if alvo.is_file():
            alvo.chmod(alvo.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP
                       | stat.S_IXOTH)


import atexit

atexit.register(_pos_build)
