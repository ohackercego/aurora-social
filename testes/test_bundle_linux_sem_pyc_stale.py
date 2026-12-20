# SPDX-License-Identifier: GPL-3.0-or-later
"""Regressão: o bundle Linux não pode conter .pyc stale do Windows.

O build do Linux usa `collect_all("aurora_social")` no spec do PyInstaller.
Se houver `__pycache__` no checkout, o collect empacota o .pyc em vez do
.py corrente. Já aconteceu com `hello_janela.py`: o .pyc de 18/12 não tinha
a guarda `sys.platform == "win32"` e o Aurora 19.1 falhava ao abrir no
Linux com `ImportError: cannot import name 'WINFUNCTYPE' from 'ctypes'`.
"""
from pathlib import Path
import subprocess
import sys

RAIZ = Path(__file__).resolve().parents[1]


def test_workflow_limpa_bytecode_antes_do_pyinstaller():
    fluxo = (RAIZ / ".github/workflows/build-release-linux.yml").read_text("utf-8")
    assert "PyInstaller (Linux)" in fluxo
    assert "find . -type d -name __pycache__" in fluxo
    assert "find . -type f -name '*.pyc' -delete" in fluxo
    # a limpeza vem ANTES do comando de build
    assert fluxo.find("__pycache__") < fluxo.find("python -m PyInstaller")


def test_hello_janela_tem_guarda_de_plataforma():
    fonte = (RAIZ / "aurora_social/nucleo/hello_janela.py").read_text("utf-8")
    assert 'sys.platform == "win32"' in fonte
    assert "WINFUNCTYPE" in fonte
