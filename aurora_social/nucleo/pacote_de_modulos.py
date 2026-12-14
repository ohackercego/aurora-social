# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O que o instalador, o atualizador e o programa sabem sobre os modulos de
uma pasta do Aurora Social.

Tres arquivos ficam na pasta do programa:

- `modulos.json`, que vem no zip: para cada modulo, os arquivos dele;
- `modulos-instalados.txt`, gravado pelo instalador: os codigos dos modulos
  que a pessoa escolheu (sem ele, a copia tem tudo: versoes antigas e o
  programa rodando pelo codigo);
- `modulos-apagar-dados.txt`, gravado pelo instalador quando a pessoa pediu
  para apagar os dados de um modulo removido: o programa apaga as contas do
  servico na proxima abertura e remove o arquivo.

Cada arquivo do pacote pertence a um modulo so; o que nao pertence a nenhum
e do nucleo. Remover um modulo e nao copiar os arquivos dele; as chamadas
dependem do servico, entao saem junto com ele.

Sem wx nem rede.
"""
import json
import logging
import os

from aurora_social.nucleo import modulos

log = logging.getLogger("aurora_social.pacote")

MANIFESTO = "modulos.json"
LISTA = "modulos-instalados.txt"
APAGAR_DADOS = "modulos-apagar-dados.txt"

# modulo -> servico cujas contas guardam dados dele
SERVICO_DO_MODULO = {"whatsapp": "whatsapp", "telegram": "telegram"}


def ler_manifesto(pasta):
    """{codigo: entrada do modulo} de `modulos.json`, ou {} se nao ha."""
    try:
        with open(os.path.join(pasta, MANIFESTO), encoding="utf-8") as f:
            return {m["codigo"]: m for m in json.load(f)["modulos"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def normalizar(marcados):
    """Os codigos em ordem de caixa, sem os que dependem de um modulo que
    nao esta entre eles (chamadas sem o servico)."""
    ficam = set(c for c in marcados if c in modulos.codigos())
    mudou = True
    while mudou:
        mudou = False
        for c in list(ficam):
            if any(d not in ficam for d in modulos.modulo(c).depende):
                ficam.discard(c)
                mudou = True
    return [c for c in modulos.codigos() if c in ficam]


def _ler_codigos(caminho):
    try:
        with open(caminho, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip()]
    except OSError:
        return None


def ler_lista(pasta):
    """Os modulos instalados em `pasta`, ou None se nao ha lista (tem tudo)."""
    lido = _ler_codigos(os.path.join(pasta, LISTA))
    return None if lido is None else normalizar(lido)


def gravar_lista(pasta, codigos):
    with open(os.path.join(pasta, LISTA), "w", encoding="utf-8") as f:
        f.write("\n".join(normalizar(codigos)) + "\n")


def instalados_em(pasta):
    """Como `ler_lista`, mas sem lista devolve todos os modulos."""
    lista = ler_lista(pasta)
    return modulos.codigos() if lista is None else lista


def arquivos_a_pular(manifesto, marcados):
    """Os caminhos (com `/`, relativos a pasta) dos modulos NAO marcados."""
    ficam = set(normalizar(marcados))
    pular = set()
    for codigo, m in manifesto.items():
        if codigo not in ficam:
            pular.update(m.get("arquivos", ()))
    return pular


def podar(pasta, marcados):
    """Apaga da pasta os arquivos dos modulos que nao estao em `marcados`
    (depois de extrair um zip inteiro). Sem manifesto, nao faz nada. Devolve
    quantos arquivos saíram."""
    pular = arquivos_a_pular(ler_manifesto(pasta), marcados)
    apagados = 0
    pastas = set()
    for rel in pular:
        caminho = os.path.join(pasta, *rel.split("/"))
        try:
            os.remove(caminho)
            apagados += 1
            pastas.add(os.path.dirname(caminho))
        except OSError:
            pass
    for p in sorted(pastas, key=len, reverse=True):
        while p and os.path.normcase(p) != os.path.normcase(pasta):
            try:
                os.rmdir(p)
            except OSError:
                break
            p = os.path.dirname(p)
    return apagados


def removidos(antes, depois):
    """Os modulos que estavam em `antes` e nao ficam em `depois`."""
    depois = set(normalizar(depois))
    return [c for c in normalizar(antes) if c not in depois]


# ----------------------------------------------------- dados dos modulos
def servicos_dos(codigos):
    return sorted({SERVICO_DO_MODULO[c] for c in codigos
                   if c in SERVICO_DO_MODULO})


def contas_dos(cfg, codigos):
    """As contas guardadas na configuracao que pertencem aos modulos."""
    servicos = servicos_dos(codigos)
    return [c for c in cfg.contas() if c.get("servico") in servicos]


def pedir_apagar_dados(pasta, codigos):
    """Instalador: deixa o pedido para o programa cumprir ao abrir."""
    servicos = servicos_dos(codigos)
    if servicos:
        with open(os.path.join(pasta, APAGAR_DADOS), "w",
                  encoding="utf-8") as f:
            f.write("\n".join(servicos) + "\n")


def apagar_dados_pendentes(pasta, cfg, banco, remover_conta):
    """Programa, ao abrir: cumpre o pedido do instalador. `remover_conta(
    cfg, banco, conta_id)` apaga tudo de uma conta. Devolve quantas contas
    foram apagadas."""
    marca = os.path.join(pasta, APAGAR_DADOS)
    servicos = _ler_codigos(marca)
    if not servicos:
        return 0
    feitas = 0
    for conta in list(cfg.contas()):
        if conta.get("servico") in servicos and conta.get("id"):
            try:
                remover_conta(cfg, banco, conta["id"])
                feitas += 1
            except Exception:
                log.exception("não consegui apagar os dados da conta %s",
                              conta["id"])
                return feitas       # a marca fica: tenta na proxima vez
    try:
        os.remove(marca)
    except OSError:
        pass
    log.info("dados dos módulos removidos apagados: %d conta(s)", feitas)
    return feitas
