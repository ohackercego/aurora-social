# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Abre o programa EMPACOTADO com combinacoes de modulos e confere o log.

Rode pela area de trabalho oculta (nenhuma janela na tela de quem usa):

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\congelado.py

Para cada combinacao: extrai lancamento\\Aurora Social.zip numa pasta de
build-pyinstaller\\congelado, apaga os arquivos dos modulos fora da
combinacao (como o instalador faz), grava modulos-instalados.txt e abre o
Aurora Social.exe com AURORA_SOCIAL_DADOS apontando para uma pasta vazia, nunca a
real. Espera alguns segundos, le o log (modulos instalados, erros) e
encerra o processo.
"""
import os
import shutil
import subprocess
import sys
import time
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
from aurora_social.nucleo import pacote_de_modulos as pm  # noqa: E402

ZIP = os.path.join(RAIZ, "lancamento", "Aurora Social.zip")
BASE = os.path.join(RAIZ, "build-pyinstaller", "congelado")
ESPERA = int(os.environ.get("CONGELADO_ESPERA", "25"))

COMBINACOES = {
    "tudo": ["whatsapp", "chamadas_whatsapp", "telegram",
             "chamadas_telegram", "imagem_video"],
    "so_telegram": ["telegram"],
    "so_whatsapp": ["whatsapp"],
    "sem_chamadas": ["whatsapp", "telegram", "imagem_video"],
    "sem_imagem_video": ["whatsapp", "chamadas_whatsapp", "telegram",
                         "chamadas_telegram"],
    "so_nucleo": [],
}


def preparar(nome, marcados):
    pasta = os.path.join(BASE, nome, "programa")
    dados = os.path.join(BASE, nome, "dados")
    shutil.rmtree(os.path.join(BASE, nome), ignore_errors=True)
    os.makedirs(dados)
    with zipfile.ZipFile(ZIP) as z:
        z.extractall(os.path.join(BASE, nome, "zip"))
    origem = os.path.join(BASE, nome, "zip", "Aurora Social")
    os.rename(origem, pasta)
    tirados = pm.podar(pasta, marcados)
    if nome != "tudo":
        pm.gravar_lista(pasta, marcados)
    return pasta, dados, tirados


def rodar(nome, marcados):
    pasta, dados, tirados = preparar(nome, marcados)
    env = dict(os.environ, AURORA_SOCIAL_DADOS=dados, USERNAME="teste-modulos")
    exe = os.path.join(pasta, "Aurora Social.exe")
    t0 = time.time()
    p = subprocess.Popen([exe], env=env, cwd=pasta)
    vivo = True
    for _ in range(ESPERA):
        time.sleep(1)
        if p.poll() is not None:
            vivo = False
            break
    if vivo:
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("== %s: %d arquivos tirados; %s apos %.0f s" % (
        nome, tirados, "VIVO" if vivo else "SAIU (codigo %s)" % p.returncode,
        time.time() - t0))
    for raiz, _, arqs in os.walk(dados):
        for a in arqs:
            if a.lower().endswith(".log") and a != "falha-nativa.log":
                with open(os.path.join(raiz, a), encoding="utf-8",
                          errors="replace") as f:
                    for linha in f:
                        if any(k in linha for k in (
                                "módulos instalados", "ERRO", "Traceback",
                                "abertura:", "WARNING", "falha")):
                            print("   " + linha.rstrip()[:220])


def main():
    quais = sys.argv[1:] or list(COMBINACOES)
    for nome in quais:
        rodar(nome, COMBINACOES[nome])
    shutil.rmtree(BASE, ignore_errors=True)


if __name__ == "__main__":
    main()
