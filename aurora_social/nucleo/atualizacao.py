# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Consulta as Releases do GitHub para saber se ha versao nova. Nao baixa nem
instala o programa. Sem dependencia de wxPython."""
import html
import json
import logging
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

from aurora_social import SITE, VERSAO, versao_valida

log = logging.getLogger("aurora_social.atualizacao")

REPO = "ohackercego/aurora-social"
URL_LANCAMENTOS = "https://api.github.com/repos/%s/releases?per_page=15" % REPO
URL_PAGINA = SITE + "/releases"
URL_ULTIMA = SITE + "/releases/latest"
# arquivo publico de cada Release: o GitHub soma os downloads, o que da uma
# ideia de quantas copias estao em uso; nada identifica quem baixou
URL_DO_DIA = SITE + "/releases/latest/download/consulta.txt"


_contexto = None


class ErroAtualizacao(Exception):
    """A consulta nao deu certo; o texto e dito a pessoa."""


def contexto_ssl():
    """Valida o certificado pelo proprio Windows, como o navegador: a
    validacao do Python so ve as raizes ja guardadas no sistema, e o Windows
    pode buscar uma raiz so quando ela e pedida. Sem a biblioteca, None (a
    validacao padrao do Python)."""
    global _contexto
    if _contexto is None:
        try:
            import truststore
            _contexto = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except Exception as e:
            log.warning("truststore indisponível: %s", type(e).__name__)
            return None
    return _contexto


def abrir_url(pedido, tempo):
    return urllib.request.urlopen(pedido, timeout=tempo,
                                  context=contexto_ssl())


@dataclass
class Lancamento:
    versao: str
    notas: str
    pagina: str
    pre: bool = False
    nome_zip: str = ""
    url_zip: str = ""
    url_hash: str = ""
    tamanho: int = 0
    # [(versao, texto das novidades)] de cada versao publicada depois da que
    # esta em uso, ate esta, da mais nova para a mais velha
    historico: list = field(default_factory=list)
    # arquivos.json da Release (o que cada arquivo do programa tem e onde esta
    # a copia); vazio nas Releases sem a atualizacao so do que mudou
    url_arquivos: str = ""
    # .deb da Release para Linux (no fim para nao mudar a ordem posicional)
    url_deb: str = ""


def como_tupla(versao):
    """(ano, mes, dia, digito) de uma versao valida, senao None."""
    if not versao_valida(versao):
        return None
    return tuple(int(x) for x in versao.split("."))


def _arquivos(r, versao):
    """(nome, url do zip, url do hash, tamanho) dos arquivos da Release, se
    ela tem o zip e o .sha256 que o publicar.py monta."""
    achados = {}
    for a in r.get("assets") or []:
        if isinstance(a, dict):
            achados[str(a.get("name"))] = a
    # nome fixo; as primeiras Releases traziam a versao no nome
    for nome in ("Aurora.Social.zip", "Aurora.Social-%s.zip" % versao):
        zip_, hash_ = achados.get(nome), achados.get(nome + ".sha256")
        if zip_ and hash_:
            break
    else:
        return "", "", "", 0
    return (nome, str(zip_.get("browser_download_url") or ""),
            str(hash_.get("browser_download_url") or ""),
            int(zip_.get("size") or 0))


def novidades_do_corpo(corpo, versao):
    """O texto de `## Novidades da versao X` das notas da Release (sem o
    aviso, o como usar e o hash). Sem essa secao, as notas inteiras."""
    corpo = str(corpo or "").replace("\r\n", "\n").strip()
    achou = re.search(r"^##\s+Novidades da vers[ãa]o[^\n]*\n(.*?)(?=^##\s|\Z)",
                      corpo, re.S | re.M | re.I)
    texto = achou.group(1).strip() if achou else corpo
    return texto or "(sem texto de novidades)"


def mais_nova(dados, atual=VERSAO):
    """O lancamento de maior versao entre os da lista da API (rascunhos e
    tags que nao seguem ano.mes.dia.digito ficam de fora), ou None."""
    melhor = None
    for r in dados if isinstance(dados, list) else []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        versao = str(r.get("tag_name") or "").lstrip("vV")
        chave = como_tupla(versao)
        if chave is None:
            continue
        if melhor is None or chave > melhor[0]:
            melhor = (chave, Lancamento(
                versao, str(r.get("body") or "").strip(),
                str(r.get("html_url") or URL_PAGINA),
                bool(r.get("prerelease")), *_arquivos(r, versao)))
            for a in r.get("assets") or []:
                if isinstance(a, dict) and str(a.get("name") or "").endswith("_amd64.deb"):
                    melhor[1].url_deb = str(a.get("browser_download_url") or "")
                    break
    if not melhor:
        return None
    lanc = melhor[1]
    if lanc.url_deb:
        return lanc
    for r in dados:
        if isinstance(r, dict) and str(r.get("tag_name") or "").lstrip(
                "vV") == lanc.versao:
            for a in r.get("assets") or []:
                if isinstance(a, dict) and a.get("name") == "arquivos.json":
                    lanc.url_arquivos = str(
                        a.get("browser_download_url") or "")
            break
    velha = como_tupla(atual)
    vistos = {}
    for r in dados:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        versao = str(r.get("tag_name") or "").lstrip("vV")
        chave = como_tupla(versao)
        if chave and velha and velha < chave <= melhor[0]:
            vistos[chave] = (versao, novidades_do_corpo(r.get("body"),
                                                         versao))
    lanc.historico = [vistos[k] for k in sorted(vistos, reverse=True)]
    return lanc


def e_mais_nova(lancamento, atual=VERSAO):
    nova, velha = como_tupla(lancamento.versao), como_tupla(atual)
    return nova is not None and velha is not None and nova > velha


def deve_avisar_ao_abrir(lancamento, ignorada):
    """Ao abrir o programa: avisa de uma versao nova a cada abertura, ate a
    pessoa atualizar ou marcar "Nao avisar mais nesta versao" (`ignorada` e
    a versao marcada). Uma versao mais nova que a ignorada volta a avisar."""
    return bool(lancamento) and e_mais_nova(lancamento) and \
        lancamento.versao != (ignorada or "")


def deve_baixar_do_dia(ultimo_dia, hoje, empacotado):
    """Uma vez por dia em cada copia; rodando do codigo-fonte, nunca."""
    return bool(empacotado) and ultimo_dia != hoje


def baixar_arquivo_do_dia(tempo=10):
    """Baixa o arquivo publico do dia. Falhar nao importa: nao avisa ninguem."""
    pedido = urllib.request.Request(URL_DO_DIA, headers={
        "User-Agent": "Aurora Social/" + VERSAO})
    try:
        with abrir_url(pedido, tempo) as r:
            r.read(1024)
    except Exception as e:
        log.debug("arquivo do dia não baixado: %s", type(e).__name__)


def _buscar_json(url, tempo=10):
    pedido = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "Aurora Social/" + VERSAO})
    with abrir_url(pedido, tempo) as r:
        return json.loads(r.read().decode("utf-8"))


def falha_de_certificado(erro):
    causa = getattr(erro, "reason", erro)
    return isinstance(causa, ssl.SSLError) or \
        "CERTIFICATE" in str(causa).upper()


def motivo_da_falha(erro):
    """Por que a consulta falhou, em palavras, para a pessoa e para o log."""
    if isinstance(erro, urllib.error.HTTPError):
        if erro.code in (403, 429):
            return ("o GitHub limitou as consultas feitas a partir deste "
                    "endereço de internet; tente de novo daqui a uma hora")
        return "o GitHub respondeu com o erro %d" % erro.code
    causa = getattr(erro, "reason", erro)
    if falha_de_certificado(erro):
        return ("o Windows não confiou no certificado do GitHub; confira a "
                "data e a hora do computador e o antivírus, ou baixe o "
                "instalador pelo navegador, na página de download")
    if isinstance(causa, (socket.timeout, TimeoutError)):
        return "o GitHub demorou demais para responder"
    if isinstance(causa, socket.gaierror):
        return ("não achei o endereço do GitHub; confira a conexão com a "
                "internet e o DNS")
    if isinstance(erro, ValueError):
        return "a resposta do GitHub veio em um formato inesperado"
    return "a conexão com o GitHub falhou (%s)" % type(causa).__name__


def novidades_da_pagina(pagina):
    """O texto de `Novidades da versao X` da pagina HTML da Release (a que o
    GitHub mostra no navegador), no mesmo formato de `novidades_do_corpo`
    (um item por linha, com "- "), ou "" se a pagina nao tiver essa secao."""
    achou = re.search(
        r"<h2[^>]*>\s*Novidades da vers[^<]*</h2>(.*?)(?=<h2|</div>\s*$|\Z)",
        str(pagina or ""), re.S | re.I)
    if not achou:
        return ""
    itens = []
    for item in re.findall(r"<li[^>]*>(.*?)</li>", achou.group(1), re.S):
        texto = html.unescape(re.sub(r"<[^>]+>", "", item))
        texto = " ".join(texto.split())
        if texto:
            itens.append("- " + texto)
    return "\n".join(itens)


def _pelo_site(tempo=10):
    """Plano B quando a consulta da API falha (por exemplo, pelo limite de
    consultas por endereco): o proprio site do GitHub leva da pagina da
    ultima Release comum para a pagina da versao, e dai saem os enderecos do
    zip e do hash. As novidades saem da propria pagina da Release (a mesma
    resposta); se nao der para le-las, a janela diz onde estao."""
    pedido = urllib.request.Request(
        URL_ULTIMA, headers={"User-Agent": "Aurora Social/" + VERSAO})
    pagina = ""
    with abrir_url(pedido, tempo) as r:
        final = r.geturl()
        try:
            pagina = r.read().decode("utf-8", "replace")
        except (AttributeError, OSError, ValueError):
            pagina = ""
    achou = re.search(r"/releases/tag/([^/?#]+)$", final)
    versao = achou.group(1).lstrip("vV") if achou else ""
    if como_tupla(versao) is None:
        raise ValueError("pagina da ultima versao inesperada")
    base = "%s/releases/download/%s/" % (SITE, achou.group(1))
    # Asset atual e pontuado ("Aurora.Social.zip", sem espaco): o nome
    # antigo com espaco quebra o urllib ('URL can't contain control
    # characters') e 404 no GitHub. O quote fica como defesa se um nome
    # voltar a ter espaco.
    zip_url = urllib.parse.quote(base + "Aurora.Social.zip",
                                 safe=":/?#[]@!$&'()*+,;=%")
    novidades = novidades_da_pagina(pagina)
    return Lancamento(
        versao, "", final, False, "Aurora.Social.zip", zip_url,
        zip_url + ".sha256", 0,
        [(versao, novidades or
          "As novidades estão na página da versão: " + final)],
        base + "aurora-social_%s_amd64.deb" % versao)


def consultar(buscar=_buscar_json, pelo_site=None):
    """O lancamento mais novo publicado (ou None se ainda nao ha nenhum).
    ErroAtualizacao se nao der para consultar o GitHub."""
    if pelo_site is None and buscar is _buscar_json:
        pelo_site = _pelo_site
    try:
        return mais_nova(buscar(URL_LANCAMENTOS))
    except (urllib.error.URLError, OSError, ValueError) as erro:
        motivo = motivo_da_falha(erro)
        log.warning("consulta da API falhou: %s (%s)", type(erro).__name__,
                    motivo)
        if pelo_site is not None:
            try:
                lanc = pelo_site()
                log.info("versao achada pelo site do GitHub: %s", lanc.versao)
                return lanc
            except (urllib.error.URLError, OSError, ValueError) as erro2:
                log.warning("consulta pelo site tambem falhou: %s",
                            type(erro2).__name__)
        raise ErroAtualizacao(
            "Não consegui consultar o GitHub: %s." % motivo)
