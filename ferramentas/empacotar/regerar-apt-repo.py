"""Regenera o apt-repo (Packages + Release) do ohackercego/linda.

Roda na raiz do apt-repo: lê todos os .deb do pool/, escreve
dists/stable/main/binary-<arch>/Packages(.gz) por arquitetura encontrada e o
dists/stable/Release declarando as arquiteturas pedidas (amd64, i386, arm64)
com as somas MD5/SHA1/SHA256/SHA512 corretas.
"""
import gzip
import hashlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
ARQUITETURAS = ["amd64", "i386", "arm64"]     # declaradas no Release
# Pacotes grandes demais para o git (>100 MB) ficam na Release do GitHub:
# o Filename do índice aponta para a URL do asset em vez do pool.
BASE_DA_RELEASE = ("https://github.com/ohackercego/linda/releases/"
                   "download/linda/")


def campo(deb, nome):
    saida = subprocess.run(["dpkg-deb", "-f", str(deb), nome],
                           capture_output=True, text=True).stdout.strip()
    return saida


def main():
    debs = sorted((RAIZ / "pool").rglob("*.deb"))
    por_arch = {}
    for deb in debs:
        arch = campo(deb, "Architecture") or "amd64"
        rel = deb.relative_to(RAIZ).as_posix()
        tamanho = deb.stat().st_size
        sha256 = hashlib.sha256(deb.read_bytes()).hexdigest()
        md5 = hashlib.md5(deb.read_bytes()).hexdigest()
        pacote = campo(deb, "Package")
        versao = campo(deb, "Version")
        depends = campo(deb, "Depends")
        desc = campo(deb, "Description")
        secao = campo(deb, "Section") or "net"
        # acima do limite do GitHub: o arquivo vive na Release
        endereco = (BASE_DA_RELEASE + deb.name if tamanho > 100 * 1024 * 1024
                    else rel)
        entrada = ["Package: %s" % pacote, "Version: %s" % versao,
                   "Architecture: %s" % arch]
        if depends:
            entrada.append("Depends: %s" % depends)
        entrada += ["Filename: %s" % endereco, "Size: %d" % tamanho,
                    "MD5sum: %s" % md5, "SHA256: %s" % sha256,
                    "Section: %s" % secao, "Priority: optional",
                    "Description: %s" % desc]
        por_arch.setdefault(arch, []).append("\n".join(entrada) + "\n")

    DIST = RAIZ / "dists" / "stable"
    arquivos = {}
    for arch, entradas in por_arch.items():
        pasta = DIST / "main" / ("binary-%s" % arch)
        pasta.mkdir(parents=True, exist_ok=True)
        texto = "\n".join(entradas)
        (pasta / "Packages").write_text(texto, encoding="utf-8")
        with gzip.open(pasta / "Packages.gz", "wt", encoding="utf-8") as gz:
            gz.write(texto)
        for nome in ("Packages", "Packages.gz"):
            arquivos["main/binary-%s/%s" % (arch, nome)] = (pasta / nome)

    # Release com as somas
    linhas = ["Architectures: %s" % " ".join(ARQUITETURAS),
              "Codename: stable", "Components: main",
              "Date: %s" % datetime.now(timezone.utc).strftime(
                  "%a, %d %b %Y %H:%M:%S +0000"),
              "Label: Linda", "Origin: ohackercego", "Suite: stable"]
    for titulo, funcao in (("MD5Sum", hashlib.md5),
                           ("SHA1", hashlib.sha1),
                           ("SHA256", hashlib.sha256),
                           ("SHA512", hashlib.sha512)):
        linhas.append("%s:" % titulo)
        for rel, caminho in sorted(arquivos.items()):
            resumo = funcao(caminho.read_bytes()).hexdigest()
            linhas.append(" %s %16d %s" % (resumo, caminho.stat().st_size, rel))
    (DIST / "Release").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print("repositorio regerado: %d pacote(s) em %s" % (
        len(debs), ", ".join(sorted(por_arch))))


if __name__ == "__main__":
    main()
