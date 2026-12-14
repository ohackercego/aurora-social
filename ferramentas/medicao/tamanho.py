"""Mede o tamanho em disco de cada dependencia instalada no venv e o atribui
as dependencias diretas de requirements.txt (com suas dependencias).
Ferramenta de desenvolvimento: NAO faz parte do aplicativo nem do pacote.
Uso: venv/Scripts/python.exe ferramentas/medicao/tamanho.py"""
import os
import re
import sys
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SAIDA = Path(__file__).resolve().parent / "saida"


def norm(n):
    return re.sub(r"[-_.]+", "-", n).lower()


def tamanho_dist(d):
    total, vistos = 0, set()
    for f in d.files or []:
        p = Path(d.locate_file(f))
        try:
            if p.is_file() and p not in vistos:
                vistos.add(p)
                total += p.stat().st_size
        except OSError:
            pass
    return total


def principal(d):
    return norm(d.metadata["Name"])


def dependencias(d):
    saida = []
    for r in d.requires or []:
        if "extra ==" in r:
            continue
        m = re.match(r"[A-Za-z0-9_.-]+", r)
        if m:
            saida.append(norm(m.group(0)))
    return saida


def main():
    dists = {principal(d): d for d in metadata.distributions()}
    tam = {n: tamanho_dist(d) for n, d in dists.items()}
    diretas = []
    for linha in (RAIZ / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*([A-Za-z0-9_.-]+)", linha)
        if m and not linha.strip().startswith("#"):
            diretas.append(norm(m.group(1)))

    def fecho(n, vistos):
        if n in vistos or n not in dists:
            return
        vistos.add(n)
        for x in dependencias(dists[n]):
            fecho(x, vistos)

    donos = {}
    for d in diretas:
        s = set()
        fecho(d, s)
        for n in s:
            donos.setdefault(n, []).append(d)

    linhas = []
    for d in diretas:
        s = set()
        fecho(d, s)
        # parte exclusiva = so este requisito usa; compartilhada = outros tambem
        excl = sum(tam[n] for n in s if donos[n] == [d])
        comp = sum(tam[n] for n in s if donos[n] != [d])
        linhas.append((d, tam.get(d, 0), excl, comp, sorted(
            (n for n in s if n != d and donos[n] == [d]),
            key=lambda n: -tam[n])[:4]))
    linhas.sort(key=lambda x: -(x[2]))
    out = ["# Tamanho por dependencia direta (em disco, venv)", "",
           "Exclusivo = so existe por causa desta; compartilhado = outras tambem usam.",
           "", f"{'dependencia':26}{'ela mesma':>11}{'exclusivo':>11}{'compart.':>11}  maiores exclusivas"]
    for d, eu, ex, co, mais in linhas:
        out.append(f"{d:26}{eu/1e6:9.1f}MB{ex/1e6:9.1f}MB{co/1e6:9.1f}MB  {', '.join(mais)}")
    total = sum(tam.values())
    out += ["", f"Total do venv (todas as distribuicoes): {total/1e6:.1f} MB", "",
            "# 25 maiores distribuicoes", ""]
    for n, t in sorted(tam.items(), key=lambda x: -x[1])[:25]:
        out.append(f"{t/1e6:8.1f} MB  {n}  (de: {', '.join(donos.get(n, ['-']))})")
    # codigo do proprio app, por modulo/pasta
    out += ["", "# Codigo do Aurora Social (.py) por pasta", ""]
    pastas = {}
    for p in (RAIZ / "aurora_social").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            rel = p.relative_to(RAIZ / "aurora_social").parts
            k = "/".join(rel[:2]) if len(rel) > 2 else rel[0]
            pastas[k] = pastas.get(k, 0) + p.stat().st_size
    for k, t in sorted(pastas.items(), key=lambda x: -x[1])[:25]:
        out.append(f"{t/1e3:9.0f} KB  {k}")
    SAIDA.mkdir(exist_ok=True)
    (SAIDA / "tamanho.txt").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
