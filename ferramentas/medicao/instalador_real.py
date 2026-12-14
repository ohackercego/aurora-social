# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Instala o zip REAL por modulos, numa pasta temporaria, e confere.

Sem atalhos nem registro do Windows (as funcoes que os fazem sao trocadas por
nada); tudo em build-pyinstaller\\inst, apagado no fim. Rode pela area oculta:

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\instalador_real.py

Passos: (1) instala so o Telegram; (2) instala tudo por cima; (3) reinstala
sem o Telegram pedindo para apagar os dados dele, com uma conta de Telegram e
uma de WhatsApp no AURORA_SOCIAL_DADOS isolado, e abre o programa para ver o
pedido ser cumprido.
"""
import json
import os
import shutil
import subprocess
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
BASE = os.path.join(RAIZ, "build-pyinstaller", "inst")
ZIP = os.path.join(RAIZ, "lancamento", "Aurora Social.zip")
DADOS = os.path.join(BASE, "dados")
os.environ["AURORA_SOCIAL_DADOS"] = DADOS
# a trava de instancia unica e o aviso "mostre a janela" usam o USERNAME: com
# outro nome, o teste nunca fala com um Aurora Social aberto de verdade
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


def instalar(programa, destino, marcados, apagar=()):
    return ins.instalar(programa, destino, fazer_atalho=lambda *a, **k: None,
                        registrar=lambda *a, **k: None,
                        modulos_marcados=marcados, apagar_dados_de=apagar)


def abrir(destino, segundos=20):
    p = subprocess.Popen([os.path.join(destino, "Aurora Social.exe")],
                         env=dict(os.environ, AURORA_SOCIAL_DADOS=DADOS),
                         cwd=destino)
    for _ in range(segundos):
        time.sleep(1)
        if p.poll() is not None:
            break
    vivo = p.poll() is None
    if vivo:
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return vivo


def log_do_app():
    linhas = []
    for raiz, _, arqs in os.walk(DADOS):
        for a in arqs:
            if a.lower().endswith(".log") and a != "falha-nativa.log":
                with open(os.path.join(raiz, a), encoding="utf-8",
                          errors="replace") as f:
                    linhas += f.read().splitlines()
    return linhas


def main():
    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(DADOS)
    programa = os.path.join(BASE, "pacote")
    programa = atualizador.extrair(ZIP, programa)   # a pasta Aurora Social de dentro
    man = pm.ler_manifesto(programa)
    print("manifesto:", {c: len(m["arquivos"]) for c, m in man.items()})
    exemplo = {c: m["arquivos"][0] for c, m in man.items()}
    destino = os.path.join(BASE, "instalado", "Aurora Social")

    print("1) instalar so o Telegram")
    instalar(programa, destino, ["telegram"])
    conferir(pm.ler_lista(destino) == ["telegram"], "lista = telegram")
    conferir(existe(destino, exemplo["telegram"]), "arquivo do Telegram veio")
    for c in ("whatsapp", "chamadas_whatsapp", "imagem_video",
              "chamadas_telegram"):
        conferir(not existe(destino, exemplo[c]), "sem arquivo de " + c)
    conferir(os.path.isfile(os.path.join(destino, "instalado.txt")),
             "instalado.txt gravado")
    conferir(ins.modulos_da_instalacao(destino) == ["telegram"],
             "modulos_da_instalacao = telegram")

    print("2) instalar tudo por cima")
    instalar(programa, destino, None)
    conferir(pm.ler_lista(destino) is None, "sem lista (tudo)")
    conferir(all(existe(destino, a) for a in exemplo.values()),
             "arquivos de todos os modulos")

    print("3) reinstalar sem o Telegram, apagando os dados dele")
    from aurora_social import config
    cfg = config.Config()
    for i, serv in (("tg1", "telegram"), ("wa1", "whatsapp")):
        cfg.salvar_conta({"id": i, "servico": serv, "nome": i})
    conferir(len(config.Config().contas()) == 2, "duas contas criadas")
    instalar(programa, destino, ["whatsapp", "chamadas_whatsapp",
                                 "imagem_video"], apagar=["telegram"])
    conferir(os.path.isfile(os.path.join(destino, pm.APAGAR_DADOS)),
             "pedido de apagar gravado")
    conferir(not existe(destino, exemplo["telegram"]), "Telegram saiu")
    conferir(existe(destino, exemplo["imagem_video"]), "OpenCV ficou")
    vivo = abrir(destino)
    conferir(vivo, "programa aberto (vivo apos 20 s)")
    contas = [c["id"] for c in config.Config().contas()]
    conferir(contas == ["wa1"], "so a conta do WhatsApp ficou: %s" % contas)
    conferir(not os.path.exists(os.path.join(destino, pm.APAGAR_DADOS)),
             "pedido removido depois de cumprido")
    print("--- log completo ---")
    for l in log_do_app()[-40:]:
        print("   " + l[:230])
    for l in ():
        if any(k in l for k in ("módulos instalados", "dados dos módulos",
                                "ERRO", "Traceback")):
            print("   " + l[:200])
    shutil.rmtree(BASE, ignore_errors=True)
    print("FALHAS:" if falhas else "TUDO OK", json.dumps(falhas,
          ensure_ascii=False) if falhas else "")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
