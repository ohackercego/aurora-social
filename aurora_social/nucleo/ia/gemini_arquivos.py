# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""API de arquivos do Gemini: para o que passa do limite do pedido comum
(20 MB com tudo embutido), o arquivo sobe antes, em partes e direto do disco
(sem ler tudo para a memoria), e o pedido so cita o endereco dele. Depois de
usado, o arquivo e apagado la (senao ficaria 48 horas no Google).

Protocolo "resumable" de generativelanguage.googleapis.com. A rede entra pelo
parametro `http`, para testar sem internet:
    http(metodo, url, cabecalhos, corpo) -> (codigo, cabecalhos, bytes)
com os nomes dos cabecalhos da resposta em minusculas."""
import json
import logging
import os
import time
import urllib.error
import urllib.request

from aurora_social import VERSAO
from aurora_social.nucleo.ia.provedores import ErroIA

log = logging.getLogger(__name__)

BASE = "https://generativelanguage.googleapis.com"
PARTE = 16 * 1024 * 1024          # o servidor pede multiplo de 8 MiB
ESPERA_MAX_S = 300                # video grande leva um tempo para ficar pronto
INTERVALO_S = 2.0
TEMPO_PARTE = 300


def http_padrao(metodo, url, cabecalhos, corpo):
    cabecalhos = dict(cabecalhos)
    cabecalhos.setdefault("User-Agent", "Aurora Social/" + VERSAO)
    req = urllib.request.Request(url, data=corpo, headers=cabecalhos,
                                 method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_PARTE) as r:
            return (r.status, {k.lower(): v for k, v in r.headers.items()},
                    r.read(1024 * 1024))
    except urllib.error.HTTPError as e:
        try:
            detalhe = e.read(2048)
        except Exception:
            detalhe = b""
        return e.code, {k.lower(): v for k, v in e.headers.items()}, detalhe
    except TimeoutError:
        raise ErroIA("tempo", "O envio do arquivo ao Gemini demorou demais.")
    except (urllib.error.URLError, OSError):
        raise ErroIA("rede", "Não consegui falar com o provedor. Veja a "
                             "conexão com a internet.")


def _falhou(codigo, corpo):
    # as mesmas respostas de erro da API comum (chave, saldo, tamanho...)
    from aurora_social.nucleo.ia import servico
    return servico._erro_http(codigo, corpo.decode("utf-8", "replace"))


def _json(corpo):
    try:
        return json.loads(corpo.decode("utf-8"))
    except ValueError:
        raise ErroIA("resposta", "A resposta do provedor não é válida.")


def subir(caminho, mime, chave, http=http_padrao, dormir=time.sleep):
    """Envia o arquivo e espera ele ficar pronto. Devolve (nome, uri), onde
    `nome` ("files/abc") serve para apagar depois."""
    tamanho = os.path.getsize(caminho)
    cab = {"x-goog-api-key": chave}
    codigo, resp, corpo = http(
        "POST", BASE + "/upload/v1beta/files",
        dict(cab, **{"X-Goog-Upload-Protocol": "resumable",
                     "X-Goog-Upload-Command": "start",
                     "X-Goog-Upload-Header-Content-Length": str(tamanho),
                     "X-Goog-Upload-Header-Content-Type": mime,
                     "Content-Type": "application/json"}),
        json.dumps({"file": {"display_name": "aurora_social"}}).encode("utf-8"))
    if codigo != 200 or not resp.get("x-goog-upload-url"):
        raise _falhou(codigo, corpo)
    destino = resp["x-goog-upload-url"]
    arquivo = {}
    with open(caminho, "rb") as f:
        posicao = 0
        while True:
            parte = f.read(PARTE)
            posicao_depois = posicao + len(parte)
            ultima = posicao_depois >= tamanho
            codigo, _, corpo = http(
                "POST", destino,
                {"Content-Length": str(len(parte)),
                 "X-Goog-Upload-Offset": str(posicao),
                 "X-Goog-Upload-Command": "upload, finalize" if ultima
                 else "upload"}, parte)
            if codigo != 200:
                raise _falhou(codigo, corpo)
            posicao = posicao_depois
            if ultima:
                arquivo = _json(corpo).get("file") or {}
                break
    nome = arquivo.get("name", "")
    if not nome:
        raise ErroIA("resposta", "O Gemini não confirmou o arquivo enviado.")
    # video e audio passam por um processamento antes de poder ser usados
    espera = 0.0
    while arquivo.get("state", "ACTIVE") == "PROCESSING":
        if espera >= ESPERA_MAX_S:
            apagar(nome, chave, http)
            raise ErroIA("tempo", "O Gemini demorou demais para preparar o "
                                  "arquivo.")
        dormir(INTERVALO_S)
        espera += INTERVALO_S
        codigo, _, corpo = http("GET", "%s/v1beta/%s" % (BASE, nome), cab,
                                None)
        if codigo != 200:
            raise _falhou(codigo, corpo)
        arquivo = _json(corpo)
    if arquivo.get("state", "ACTIVE") != "ACTIVE" or not arquivo.get("uri"):
        apagar(nome, chave, http)
        raise ErroIA("pedido", "O Gemini não conseguiu preparar este arquivo.")
    return nome, arquivo["uri"]


def apagar(nome, chave, http=http_padrao):
    """Apaga o arquivo no Gemini; falha aqui nao atrapalha (ele some sozinho
    em 48 horas)."""
    try:
        http("DELETE", "%s/v1beta/%s" % (BASE, nome),
             {"x-goog-api-key": chave}, None)
    except Exception:
        log.info("nao consegui apagar %s no Gemini", nome)
