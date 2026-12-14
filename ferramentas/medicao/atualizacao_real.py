# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Atualizacao por modulo com o zip REAL, numa pasta temporaria.

Instala so o Telegram, extrai o zip como atualizacao (`programa=` a copia
instalada) e confere que a pasta nova vem podada pela lista; depois monta o
script de troca e confere que ele preserva a lista. Rode pela area oculta:

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\atualizacao_real.py
"""
import os
import shutil
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
BASE = os.path.join(RAIZ, "build-pyinstaller", "atualiza")
ZIP = os.path.join(RAIZ, "lancamento", "Aurora Social.zip")
os.environ["AURORA_SOCIAL_DADOS"] = os.path.join(BASE, "dados")
os.environ["USERNAME"] = "teste-modulos"

from aurora_social.nucleo import atualizador, instalacao as ins  # noqa: E402
from aurora_social.nucleo import pacote_de_modulos as pm  # noqa: E402

falhas = []


def conferir(ok, texto):
    print(("  ok   " if ok else "  FALHOU ") + texto)
    if not ok:
        falhas.append(texto)


def existe(pasta, rel):
    return os.path.exists(os.path.join(pasta, *rel.split("/")))


def main():
    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(BASE)
    pacote = atualizador.extrair(ZIP, os.path.join(BASE, "pacote"))
    man = pm.ler_manifesto(pacote)
    ex = {c: m["arquivos"][0] for c, m in man.items()}
    destino = os.path.join(BASE, "instalado", "Aurora Social")
    ins.instalar(pacote, destino, fazer_atalho=lambda *a, **k: None,
                 registrar=lambda *a, **k: None, modulos_marcados=["telegram"])
    conferir(pm.ler_lista(destino) == ["telegram"], "instalado so telegram")

    nova = atualizador.extrair(ZIP, os.path.join(BASE, "atualizacao"),
                               programa=destino)
    conferir(existe(nova, ex["telegram"]), "atualizacao traz o Telegram")
    for c in ("whatsapp", "chamadas_whatsapp", "chamadas_telegram",
              "imagem_video"):
        conferir(not existe(nova, ex[c]), "atualizacao sem " + c)
    conferir(existe(nova, "Aurora Social.exe"), "atualizacao traz o Aurora Social.exe")

    # copia completa (sem lista): a atualizacao vem inteira
    inteira = os.path.join(BASE, "inteira")
    ins.instalar(pacote, inteira, fazer_atalho=lambda *a, **k: None,
                 registrar=lambda *a, **k: None, modulos_marcados=None)
    nova2 = atualizador.extrair(ZIP, os.path.join(BASE, "atualizacao2"),
                                programa=inteira)
    conferir(all(existe(nova2, a) for a in ex.values()),
             "sem lista, a atualizacao vem inteira")

    script = atualizador.montar_script(destino, nova)
    conferir("modulos-instalados.txt" in script,
             "o script de troca preserva a lista")
    conferir("modulos-apagar-dados.txt" in script,
             "o script de troca preserva o pedido de apagar dados")
    shutil.rmtree(BASE, ignore_errors=True)
    print("FALHAS: %s" % falhas if falhas else "TUDO OK")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
