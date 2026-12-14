# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Maior arquivo que cada provedor recebe, por tipo de midia.

Nenhum provedor informa esse limite por uma API (a lista de modelos nao traz
tamanho de arquivo), so a documentacao. Por isso o limite que vale vem de duas
fontes, sem numero inventado:

1. OFICIAIS: o que a documentacao do provedor diz (com o endereco e a data da
   conferencia). Onde ela nao diz nada, vale so o TETO, que protege a memoria
   deste computador (o arquivo e lido inteiro e vai em base64).
2. Recusas reais: se o provedor responde "grande demais" a um arquivo, o
   tamanho fica anotado e vale como limite daquela conta por um tempo (a
   documentacao pode estar atrasada, ou o plano da pessoa ser menor). Se depois
   um arquivo igual ou maior passa, a anotacao some.

Sem wxPython, rede ou disco: quem usa passa o que guardar (`carregar`)."""
import threading
import time

MB = 1024 * 1024
TETO = 100 * MB           # nada maior que isso e lido para a memoria
VALIDADE_S = 30 * 86400   # quanto tempo uma recusa anotada vale
CONFERIDO_EM = "06/12/2026"
ARQUIVOS_GEMINI = "gemini-arquivos"   # a API de arquivos do Gemini

# (provedor, tipo) -> (bytes do arquivo, de onde vem). O tipo "*" vale para os
# que nao tem linha propria. Os numeros sao do arquivo cru; quando o provedor
# conta o pedido em base64 (+33%), ja esta convertido.
OFICIAIS = {
    # Pedido de ate 20 MB com tudo embutido (prompt e arquivos), em base64.
    # Acima disso, pela API de arquivos (ia/gemini_arquivos.py).
    ("gemini", "*"): (14 * MB, "aistudio.google.com/docs/files: pedido de "
                               "até 20 MB com os arquivos embutidos"),
    # Pela API de arquivos do Gemini (provedor "gemini-arquivos" aqui): ate
    # 2 GB por arquivo, 50 MB por PDF (ai.google.dev/gemini-api/docs/files)
    ("gemini-arquivos", "*"): (2000 * MB, "ai.google.dev, API de arquivos: "
                                          "2 GB por arquivo"),
    ("gemini-arquivos", "pdf"): (50 * MB, "ai.google.dev, API de arquivos: "
                                          "50 MB por PDF"),
    # 10 MB por imagem em base64 (7 MB do arquivo); PDF: pedido de 128 MB
    ("claude", "imagem"): (7 * MB, "platform.claude.com, visão: 10 MB em "
                                   "base64 por imagem"),
    ("claude", "pdf"): (95 * MB, "platform.claude.com, PDF: pedido de até "
                                 "128 MB em base64"),
    # PDF: 50 MB por arquivo e 50 MB no pedido; audio: arquivo de 25 MB.
    # Imagem: so o pedido inteiro tem limite (512 MB).
    ("openai", "pdf"): (49 * MB, "developers.openai.com, arquivos: 50 MB "
                                 "por pedido"),
    ("openai", "audio"): (25 * MB, "developers.openai.com, voz em texto: "
                                   "arquivos de até 25 MB"),
    # Audio: 25 MB no plano gratuito e 100 MB no de desenvolvedor. Vale o
    # maior; se o plano da pessoa for menor, a recusa dele fica anotada.
    ("groq", "audio"): (100 * MB, "console.groq.com, voz em texto: 25 MB "
                                  "(gratuito) e 100 MB (desenvolvedor)"),
    # Imagens com endereco: 20 MB por pedido
    ("groq", "imagem"): (20 * MB, "console.groq.com, visão: 20 MB por "
                                  "pedido"),
    ("mistral", "imagem"): (10 * MB, "docs.mistral.ai, visão: arquivos de "
                                     "10 MB"),
    # Bots do Telegram so baixam ate 20 MB; a Meta AI, o mesmo
    ("meta", "*"): (20 * MB, "API de bots do Telegram: 20 MB"),
}

_trava = threading.Lock()
_recusas = {}             # "provedor|tipo" -> {"bytes": n, "quando": epoch}
_ao_mudar = None


def tipo_de(genero):
    """Figurinha e imagem seguem o mesmo limite."""
    return "imagem" if genero == "figurinha" else genero


def _chave(provedor, genero):
    return "%s|%s" % (provedor, tipo_de(genero))


def oficial(provedor, genero):
    """(bytes, origem) do limite documentado; sem linha na tabela, vale o
    TETO (o provedor nao diz um numero)."""
    tipo = tipo_de(genero)
    achado = OFICIAIS.get((provedor, tipo)) or OFICIAIS.get((provedor, "*"))
    if achado:
        if provedor == ARQUIVOS_GEMINI:     # sobe do disco, sem ir a memoria
            return achado
        return min(achado[0], TETO), achado[1]
    return TETO, ""


def carregar(dados, ao_mudar=None):
    """Poe de volta as recusas guardadas (o que `ao_mudar` recebeu antes) e
    diz para onde mandar o estado quando mudar."""
    global _ao_mudar
    with _trava:
        _recusas.clear()
        for chave, v in (dados or {}).items():
            try:
                _recusas[str(chave)] = {"bytes": int(v["bytes"]),
                                        "quando": float(v["quando"])}
            except (KeyError, TypeError, ValueError):
                continue
        _ao_mudar = ao_mudar


def _avisar():
    if _ao_mudar:
        try:
            _ao_mudar({k: dict(v) for k, v in _recusas.items()})
        except Exception:
            pass


def recusa_anotada(provedor, genero, agora=None):
    """O menor tamanho que o provedor ja recusou (vale por VALIDADE_S), ou 0."""
    agora = time.time() if agora is None else agora
    item = _recusas.get(_chave(provedor, genero))
    if not item or agora - item["quando"] > VALIDADE_S:
        return 0
    return item["bytes"]


def limite(provedor, genero, agora=None):
    """(bytes, origem): o maior arquivo a enviar. `origem` e "documentação"
    ou "recusa" (o provedor ja recusou um arquivo desse tamanho)."""
    base, fonte = oficial(provedor, genero)
    recusado = recusa_anotada(provedor, genero, agora)
    if recusado and recusado - 1 < base:
        return recusado - 1, "recusa"
    return base, "documentação" if fonte else "teto"


def aprender_recusa(provedor, genero, tamanho, agora=None):
    """O provedor disse "grande demais" a um arquivo de `tamanho` bytes."""
    if not tamanho or not provedor:
        return
    agora = time.time() if agora is None else agora
    with _trava:
        atual = recusa_anotada(provedor, genero, agora)
        if atual and atual <= tamanho:
            _recusas[_chave(provedor, genero)]["quando"] = agora
        else:
            _recusas[_chave(provedor, genero)] = {"bytes": int(tamanho),
                                                  "quando": agora}
        _avisar()


def aprender_aceite(provedor, genero, tamanho, agora=None):
    """O provedor aceitou um arquivo de `tamanho` bytes: uma recusa anotada de
    tamanho igual ou menor estava errada (plano novo, limite maior)."""
    with _trava:
        chave = _chave(provedor, genero)
        item = _recusas.get(chave)
        if item and tamanho >= item["bytes"]:
            del _recusas[chave]
            _avisar()


def texto_de_limite(tamanho, limite_bytes, origem, nome):
    """A frase dita quando o arquivo passa do limite."""
    por = {"documentação": " (segundo a documentação do provedor)",
           "recusa": " (o provedor já recusou um arquivo desse tamanho)",
           "teto": ""}.get(origem, "")
    return ("O arquivo tem %.1f MB e o limite para enviar a %s é %.1f MB%s."
            % (tamanho / MB, nome, limite_bytes / MB, por))
