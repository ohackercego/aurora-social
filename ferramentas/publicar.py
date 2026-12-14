# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Prepara a Release do Aurora Social para o GitHub.

Reaproveita o que ferramentas/empacotar.py gerou em lancamento/ (se o zip
ainda nao existe, monta a partir da pasta do programa) e deixa la:

    Aurora Social.exe          o instalador de um arquivo so (gerado pelo
                          empacotar.py); e o que as pessoas baixam
    Aurora Social.zip          a pasta do programa, pronta para extrair (o nome
                          e fixo: .../releases/latest/download/Aurora Social.zip
                          sempre leva a versao mais nova)
    Aurora Social.zip.sha256   o hash para conferir o download
    consulta.txt          arquivo publico que cada copia baixa uma vez por
                          dia; os downloads dele dao a ideia de copias em uso
    notas.md                       o texto da Release (aviso de software
                                   experimental + novidades da versao)

Nada vai para o GitHub sem o --publicar. Uso:

    python ferramentas\\publicar.py                    so monta os arquivos
    python ferramentas\\publicar.py --publicar         e cria a Release comum,
                                                      a "latest" do GitHub
    python ferramentas\\publicar.py --publicar --prerelease
                                                      e cria um pre-lancamento

O executavel precisa ser gerado de novo antes, com a versao que esta em
aurora_social\\__init__.py (a mesma que sai na tag). Precisa do gh (GitHub CLI)
com login feito para --publicar.
"""
import argparse
import gzip
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AVISO = (
    "> **Software experimental.** O Aurora Social está em desenvolvimento e pode "
    "ter erros, inclusive em mensagens e conversas. Use por sua conta e "
    "risco. Não é um produto oficial do WhatsApp nem do Telegram. Os canais "
    "oficiais são a página do projeto "
    "(https://ohackercego.github.io/aurora-social/ ou "
    "https://ohackercego.github.io/aurora-social), estas Releases e as "
    "atualizações feitas pelo próprio programa; cópias obtidas fora deles não "
    "são de responsabilidade de Juan Mathews Rebello Santos.")


def versao_atual():
    texto = open(os.path.join(RAIZ, "aurora_social", "__init__.py"),
                 encoding="utf-8").read()
    achou = re.search(r'^VERSAO = "([^"]+)"', texto, re.M)
    if not achou:
        sys.exit("Não achei VERSAO em aurora_social\\__init__.py.")
    return achou.group(1)


def novidades(versao):
    """Os itens da versao em novidades.html, como lista de texto."""
    caminho = os.path.join(RAIZ, "aurora_social", "ajuda", "novidades.html")
    texto = open(caminho, encoding="utf-8").read()
    achou = re.search(r"<h2>Versão %s</h2>\s*<ul>(.*?)</ul>" %
                      re.escape(versao), texto, re.S)
    if not achou:
        return []
    itens = re.findall(r"<li>(.*?)</li>", achou.group(1), re.S)
    return [html.unescape(re.sub(r"<[^>]+>", "", i)).strip() for i in itens]


def hashes_da_conferencia(caminho):
    """(instalador, programa) do arquivo que o empacotar.py gerou: a pagina do
    projeto confere um arquivo escolhido pela pessoa com estes valores."""
    achados = dict(reversed(l.strip().split(" *", 1)) for l in open(
        caminho, encoding="utf-8") if " *" in l)
    return (achados.get("instalador/Aurora Social.exe", ""),
            achados.get("Aurora Social.exe", ""))


def montar_notas(versao, hash_zip, nome_zip, hash_instalador="",
                 hash_programa=""):
    itens = novidades(versao)
    linhas = [AVISO, "", "## Novidades da versão %s" % versao, ""]
    linhas += ["- " + i for i in itens] or [
        "(Sem texto de novidades para esta versão.)"]
    linhas += [
        "", "## Como usar", "",
        "1. Baixe `Aurora Social.exe` e abra. A tela de boas-vindas tem os "
        "botões Instalar, Criar cópia portátil, Guia de uso e Fechar.",
        "2. Para atualizar, use Ajuda, Verificar atualizações dentro do "
        "programa: ele baixa `%s` (o mesmo programa em zip), confere o "
        "SHA-256 e troca a pasta. Os seus dados não são afetados." % nome_zip,
        "3. O zip também serve para extrair a pasta `Aurora Social` à mão e "
        "usar sem instalar.",
        "", "SHA-256 do zip: `%s`" % hash_zip]
    if hash_instalador:
        linhas += ["", "SHA-256 do instalador: `%s`" % hash_instalador]
    if hash_programa:
        linhas += ["", "SHA-256 do programa instalado (`Aurora Social.exe` da "
                       "pasta): `%s`" % hash_programa]
    linhas += ["", "Para conferir um arquivo, use a seção Verificar um arquivo "
                   "da página do projeto.", ""]
    return "\n".join(linhas)


def montar_zip(pasta, destino):
    """Zip com a pasta Aurora Social dentro; devolve o SHA-256."""
    if not os.path.isfile(os.path.join(pasta, "Aurora Social.exe")):
        sys.exit("Não achei Aurora Social.exe em %s. Gere o executável antes." %
                 pasta)
    import modulos_do_pacote
    modulos_do_pacote.gravar_manifesto(pasta)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED,
                         compresslevel=9) as z:
        for atual, _, arquivos in os.walk(pasta):
            for a in arquivos:
                completo = os.path.join(atual, a)
                z.write(completo, os.path.join(
                    "Aurora Social", os.path.relpath(completo, pasta)))
    h = hashlib.sha256()
    with open(destino, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


LIMITE_DE_ARQUIVOS = 900        # o GitHub aceita 1000 arquivos por Release


def arquivos_da_release_anterior(pasta_tmp):
    """O arquivos.json da ultima Release publicada, ou {} (sem Release ou sem
    esse arquivo nela: tudo cai no zip inteiro na primeira vez)."""
    try:
        tag = subprocess.run(
            ["gh", "release", "view", "--json", "tagName", "-q", ".tagName"],
            cwd=RAIZ, capture_output=True, text=True, check=True
        ).stdout.strip()
        os.makedirs(pasta_tmp, exist_ok=True)
        subprocess.run(
            ["gh", "release", "download", tag, "--pattern", "arquivos.json",
             "--dir", pasta_tmp, "--clobber"], cwd=RAIZ, check=True,
            capture_output=True)
        with open(os.path.join(pasta_tmp, "arquivos.json"),
                  encoding="utf-8") as f:
            return json.load(f)["arquivos"]
    except (subprocess.CalledProcessError, OSError, ValueError, KeyError,
            FileNotFoundError):
        return {}


def montar_arquivos(zip_, versao, saida, anteriores):
    """Le o zip do programa e grava `arquivos.json` (caminho -> SHA-256,
    tamanho, tamanho comprimido e a Release onde esta a copia) e, so dos
    arquivos que mudaram desde a Release anterior, a copia comprimida
    `<sha256>.gz` em saida/arquivos. Arquivo igual ao da anterior mantem a
    Release de onde ja vinha (null: so existe no zip). Devolve (caminho do
    arquivos.json, lista das copias a enviar)."""
    pasta = os.path.join(saida, "arquivos")
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta)
    arquivos, novos = {}, {}
    with zipfile.ZipFile(zip_) as z:
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith("Aurora Social/"):
                continue
            rel = info.filename[len("Aurora Social/"):]
            dados = z.read(info)
            sha = hashlib.sha256(dados).hexdigest()
            antes = anteriores.get(rel)
            if antes and antes.get("sha256") == sha:
                arquivos[rel] = dict(antes)
                continue
            gz = os.path.join(pasta, sha + ".gz")
            if sha not in novos:
                with open(gz, "wb") as f:
                    f.write(gzip.compress(dados, compresslevel=9, mtime=0))
                novos[sha] = gz
            arquivos[rel] = {"sha256": sha, "tamanho": len(dados),
                             "gz": os.path.getsize(gz), "tag": versao}
    if not anteriores or len(novos) > LIMITE_DE_ARQUIVOS:
        print("Sem Release anterior com arquivos.json (ou mais de %d "
              "arquivos mudaram): esta Release vai só com o zip inteiro." %
              LIMITE_DE_ARQUIVOS)
        for rel in arquivos:
            if arquivos[rel].get("tag") == versao:
                arquivos[rel]["tag"] = None
        novos = {}
    for rel, info in arquivos.items():
        info.setdefault("gz", 0)
        info.setdefault("tag", None)
    caminho = os.path.join(saida, "arquivos.json")
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump({"versao": versao, "arquivos": arquivos}, f,
                  ensure_ascii=False, indent=0, sort_keys=True)
    return caminho, sorted(novos.values())


def conferir_com_a_lista_oficial(lista_json, conferencia):
    """O arquivos.json e a lista do validador de copia oficial
    (Aurora.Social.conferencia.txt) vem do mesmo programa e tem de dizer o mesmo:
    senao uma pasta montada pela atualizacao so do que mudou seria acusada de
    "copia nao oficial". Devolve as diferencas (vazio = tudo certo)."""
    with open(lista_json, encoding="utf-8") as f:
        a = {r: i["sha256"] for r, i in json.load(f)["arquivos"].items()}
    b = {}
    for linha in open(conferencia, encoding="utf-8"):
        h, _, r = linha.strip().partition(" *")
        if r and r != "instalador/Aurora Social.exe":
            b[r] = h
    return sorted(r for r in set(a) | set(b) if a.get(r) != b.get(r))


def enviar_em_lotes(tag, caminhos, lote=40):
    for i in range(0, len(caminhos), lote):
        subprocess.check_call(["gh", "release", "upload", tag,
                               *caminhos[i:i + lote]], cwd=RAIZ)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pasta", default=os.path.join(
        RAIZ, "build-pyinstaller", "programa", "Aurora Social"),
        help="pasta do programa, so se o zip ainda nao existe em --saida")
    ap.add_argument("--saida", default=os.path.join(RAIZ, "lancamento"))
    ap.add_argument("--publicar", action="store_true",
                    help="cria a Release no GitHub com o gh")
    ap.add_argument("--prerelease", action="store_true",
                    help="com --publicar: pre-lancamento (o padrao e a "
                         "Release comum, a latest)")
    ap.add_argument("--final", action="store_true",
                    help=argparse.SUPPRESS)      # antigo: agora e o padrao
    args = ap.parse_args()

    versao = versao_atual()
    os.makedirs(args.saida, exist_ok=True)
    nome_zip = "Aurora Social.zip"
    zip_ = os.path.join(args.saida, nome_zip)
    if os.path.isfile(zip_):          # o empacotar.py ja montou
        print("Usando %s." % zip_)
        h = hashlib.sha256()
        with open(zip_, "rb") as f:
            for bloco in iter(lambda: f.read(1 << 20), b""):
                h.update(bloco)
        hash_zip = h.hexdigest()
    else:
        print("Montando %s..." % zip_)
        hash_zip = montar_zip(args.pasta, zip_)
    instalador = os.path.join(args.saida, "Aurora Social.exe")
    if not os.path.isfile(instalador):
        sys.exit("Não achei %s. Rode ferramentas/empacotar.py antes." %
                 instalador)
    conferencia = os.path.join(args.saida, "Aurora.Social.conferencia.txt")
    if not os.path.isfile(conferencia):
        sys.exit("Não achei %s. Rode ferramentas/empacotar.py antes." %
                 conferencia)
    arquivo_hash = zip_ + ".sha256"
    with open(arquivo_hash, "w", encoding="utf-8") as f:
        f.write("%s *%s\n" % (hash_zip, nome_zip))
    consulta = os.path.join(args.saida, "consulta.txt")
    with open(consulta, "w", encoding="utf-8") as f:
        f.write(versao + "\n")
    notas =os.path.join(args.saida, "notas.md")
    with open(notas, "w", encoding="utf-8") as f:
        f.write(montar_notas(versao, hash_zip, nome_zip,
                             *hashes_da_conferencia(conferencia)))
    print("Pronto: %.0f MB, SHA-256 %s" % (os.path.getsize(zip_) / 1048576,
                                            hash_zip))
    print("Confira as notas em %s antes de publicar." % notas)

    anteriores = arquivos_da_release_anterior(
        os.path.join(args.saida, "anterior")) if args.publicar else {}
    lista_json, copias = montar_arquivos(zip_, versao, args.saida, anteriores)
    print("arquivos.json: %d cópia(s) comprimida(s) das que mudaram." %
          len(copias))
    divergentes = conferir_com_a_lista_oficial(lista_json, conferencia)
    if divergentes:
        sys.exit("O arquivos.json não bate com %s (%d arquivo(s), por "
                 "exemplo %s): a atualização só do que mudou geraria o alerta "
                 "de cópia não oficial. Nada foi publicado." % (
                     os.path.basename(conferencia), len(divergentes),
                     ", ".join(divergentes[:3])))

    comando = ["gh", "release", "create", versao, instalador, zip_, arquivo_hash,
               conferencia, consulta, "--title", "Aurora Social %s" % versao, "--notes-file", notas]
    comando.append("--prerelease" if args.prerelease else "--latest")
    if not args.publicar:
        print("Para publicar:\n  " + " ".join(comando))
        print("Depois, as cópias e, por último, o arquivos.json (sem ele o "
              "programa usa o zip inteiro).")
        return
    if subprocess.call(comando, cwd=RAIZ):
        sys.exit(1)
    # o arquivos.json vai por ultimo: ate ele existir, quem atualiza usa o zip
    enviar_em_lotes(versao, copias)
    sys.exit(subprocess.call(["gh", "release", "upload", versao, lista_json],
                             cwd=RAIZ))


if __name__ == "__main__":
    main()
