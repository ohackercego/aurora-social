# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Separa os arquivos da pasta do programa (saida do PyInstaller) por modulo.

`classificar(pasta)` diz, para cada modulo de `aurora_social.nucleo.modulos`,
quais arquivos so ele usa; o resto e do nucleo. A regra nasce das `pecas` de
cada modulo (pacotes e modulos Python) mais `EXTRAS`, o que vem junto sem
ter o mesmo nome (a DLL do tgcalls, as bibliotecas do OpenCV). Na duvida o
arquivo fica no nucleo: sobrar e seguro, faltar quebra o programa.

`gravar_manifesto` escreve `modulos.json` na pasta, que o instalador e o
atualizador leem. Uso (depois do PyInstaller):

    python ferramentas/modulos_do_pacote.py <pasta do programa>
"""
import json
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from aurora_social.nucleo import modulos  # noqa: E402

ARQUIVO = "modulos.json"

# Nomes (sem extensao) que vem com o modulo e nao aparecem nas `pecas`.
EXTRAS = {
    # o bridge do Signal e as DLLs que ele carrega do lado dele, na pasta
    # dele (caminho completo: um VCRUNTIME140 na raiz de _internal e do
    # nucleo, nao do modulo)
    "signal": ("aurora_social/provedores/bin/presage-bridge",
               "aurora_social/provedores/bin/libcrypto-4-x64",
               "aurora_social/provedores/bin/libssl-4-x64",
               "aurora_social/provedores/bin/vcruntime140"),
    "chamadas_telegram": ("ntgcalls", "pytgcalls", "py_tgcalls"),
    "imagem_video": ("opencv_python", "opencv_python_headless",
                     "opencv_contrib_python", "opencv_python_headless"),
    # A CLI do Teams é um executável externo instalado pelo usuário/pipx:
    # o pacote do Aurora não a embute (ela se atualiza sozinha).
    "teams": (),
}


def _nomes_de_pacote(peca):
    """Os nomes de pasta/arquivo (sem extensao) que uma peca ocupa."""
    return [peca.replace(".", os.sep)]


def _casa(relativo, base):
    """True se o caminho relativo e `base` (pasta ou arquivo) ou esta dentro,
    ou e a pasta de metadados do pacote (base-1.2.3.dist-info, base.libs)."""
    r = relativo.replace("\\", "/").lower()
    b = base.replace("\\", "/").lower()
    partes = r.split("/")
    n = b.count("/") + 1
    cabeca = "/".join(partes[:n])
    if cabeca == b or cabeca.startswith(b + "."):
        return True
    if n == 1:
        topo = partes[0]
        for sufixo in (".dist-info", ".libs", ".egg-info"):
            if topo.endswith(sufixo):
                nome = topo[:-len(sufixo)]
                bruto = nome.split("-")[0].replace("-", "_")
                return bruto == b or nome.replace("-", "_") == b
    # executavel que vem junto e mora em subpasta, com o caminho em EXTRAS
    # (aurora_social/provedores/bin/presage-bridge): a regra da cabeca ja cobre.
    return False


def _bases(modulo):
    bases = []
    for peca in modulo.pecas:
        bases += _nomes_de_pacote(peca)
    bases += list(EXTRAS.get(modulo.codigo, ()))
    return bases


def classificar(pasta):
    """{codigo do modulo: [caminhos relativos]}; quem nao esta em nenhum
    modulo e do nucleo. A pasta `_internal` do PyInstaller e levada em conta."""
    donos = {m.codigo: _bases(m) for m in modulos.MODULOS}
    saida = {m.codigo: [] for m in modulos.MODULOS}
    for atual, _, arquivos in os.walk(pasta):
        for a in arquivos:
            completo = os.path.join(atual, a)
            rel = os.path.relpath(completo, pasta).replace("\\", "/")
            interno = rel[len("_internal/"):] if rel.startswith(
                "_internal/") else rel
            for codigo, bases in donos.items():
                if any(_casa(interno, b) for b in bases):
                    saida[codigo].append(rel)
                    break
    return {c: sorted(v) for c, v in saida.items()}


def gravar_manifesto(pasta):
    """Grava `modulos.json` e o devolve. Falha se um modulo ficou vazio:
    a regra nao achou nada e o instalador nao teria o que separar."""
    por_modulo = classificar(pasta)
    vazios = [c for c, v in por_modulo.items() if not v]
    if vazios:
        raise SystemExit("Nenhum arquivo achado para o modulo: %s" %
                         ", ".join(vazios))
    manifesto = []
    for m in modulos.MODULOS:
        arquivos = por_modulo[m.codigo]
        manifesto.append({
            "codigo": m.codigo, "nome": m.nome, "descricao": m.descricao,
            "depende": list(m.depende), "aviso": m.aviso,
            "bytes": sum(os.path.getsize(os.path.join(pasta, a))
                         for a in arquivos),
            "arquivos": arquivos})
    caminho = os.path.join(pasta, ARQUIVO)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump({"modulos": manifesto}, f, ensure_ascii=False, indent=1)
    return caminho


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    por = classificar(sys.argv[1])
    for c, v in por.items():
        print("%-20s %5d arquivos" % (c, len(v)))
    gravar_manifesto(sys.argv[1])
