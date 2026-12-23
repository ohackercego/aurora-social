# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Atualizar o Aurora Social pelo proprio programa: baixa o zip da Release, confere
o SHA-256, extrai ao lado da pasta do programa e, depois que o programa
fecha, um script troca a pasta e abre a versao nova. A pasta `dados`, a marca
de instalado e a da tela de boas-vindas passam para a pasta nova. Sem
wxPython."""
import gzip
import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import zipfile
import zlib

from aurora_social import NOME, VERSAO
from aurora_social.nucleo import plataforma
from aurora_social.nucleo.atualizacao import (abrir_url, falha_de_certificado,
                                         motivo_da_falha)

log = logging.getLogger("aurora_social.atualizador")

EXE = plataforma.EXE
MANTER = ("dados", "instalado.txt", "sem-boas-vindas.txt",
          "modulos-instalados.txt", "modulos-apagar-dados.txt")
HOSTS = ("github.com", "api.github.com")


class ErroAtualizacao(Exception):
    """O texto e dito a pessoa."""


def pasta_de_espera(programa):
    """Pasta de trabalho da atualização.

    No Windows ela fica ao lado do programa (a pasta de instalação é
    gravável). No Linux o programa vive em /usr/lib/aurora-social (root):
    gravar ali como usuário comum dá Errno 13. Lá, a espera vai para o
    diretório temporário do usuário.
    """
    if plataforma.LINUX:
        return os.path.join(tempfile.gettempdir(),
                            "aurora-social.atualizacao")
    return programa.rstrip("\\/") + ".atualizacao"


def pasta_antiga(programa):
    return programa.rstrip("\\/") + ".antiga"


def marca_de_falha(programa):
    return programa.rstrip("\\/") + ".nao-atualizou"


def troca_falhou(programa):
    """A ultima troca de pasta nao aconteceu? Consome o aviso do script."""
    try:
        os.remove(marca_de_falha(programa))
        return True
    except OSError:
        return False


def limpar_restos(programa):
    """Na abertura: tira as pastas que uma atualizacao anterior deixou."""
    for p in (pasta_de_espera(programa), pasta_antiga(programa)):
        shutil.rmtree(p, ignore_errors=True)


def _url_ok(url):
    p = urllib.parse.urlparse(url)
    return p.scheme == "https" and (p.hostname or "") in HOSTS


def _url_segura(url):
    """URL pronta para o urllib: espaços e outros caracteres de controle
    viram %XX (o GitHub aceita, o urllib rejeita espaço cru com
    'URL can't contain control characters')."""
    return urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%")


def _abrir(url, tempo=30):
    return abrir_url(urllib.request.Request(
        _url_segura(url), headers={"User-Agent": "Aurora Social/" + VERSAO}), tempo)


def _hash_esperado(lanc, abrir):
    with abrir(lanc.url_hash) as r:
        texto = r.read(4096).decode("utf-8", "replace")
    achou = re.match(r"\s*([0-9a-fA-F]{64})\b", texto)
    if not achou:
        raise ErroAtualizacao("O arquivo de conferência da versão %s não "
                              "está no formato esperado." % lanc.versao)
    return achou.group(1).lower()


def baixar(lanc, pasta, progresso=None, abrir=_abrir, cancelado=None):
    """Baixa o artefato da Release para `pasta`: .deb no Linux, zip no Windows."""
    if plataforma.LINUX:
        if not lanc.url_deb or not _url_ok(lanc.url_deb):
            raise ErroAtualizacao("Esta versão não tem o .deb para Linux.")
        os.makedirs(pasta, exist_ok=True)
        destino = os.path.join(pasta, plataforma.nome_deb(lanc.versao))
        with abrir(lanc.url_deb) as r, open(destino, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            feito = 0
            for bloco in iter(lambda: r.read(1 << 20), b""):
                if cancelado is not None and cancelado():
                    raise ErroAtualizacao("Atualização cancelada.")
                f.write(bloco)
                feito += len(bloco)
                if progresso:
                    progresso(feito, total)
        return destino
    if not (lanc.url_zip and lanc.url_hash and lanc.nome_zip):
        raise ErroAtualizacao("Esta versão não tem o arquivo para "
                              "atualização automática.")
    if not (_url_ok(lanc.url_zip) and _url_ok(lanc.url_hash)):
        raise ErroAtualizacao("O endereço do download não é do GitHub.")
    os.makedirs(pasta, exist_ok=True)
    destino = os.path.join(pasta, os.path.basename(lanc.nome_zip))
    total = 0
    try:
        esperado = _hash_esperado(lanc, abrir)
        h = hashlib.sha256()
        feito = 0
        with abrir(lanc.url_zip) as r, open(destino, "wb") as f:
            total = int(r.headers.get("Content-Length") or lanc.tamanho or 0)
            for bloco in iter(lambda: r.read(1 << 20), b""):
                if cancelado is not None and cancelado():
                    raise ErroAtualizacao("Atualização cancelada.")
                f.write(bloco)
                h.update(bloco)
                feito += len(bloco)
                if progresso:
                    progresso(feito, total)
    except ErroAtualizacao:
        try:
            os.remove(destino)
        except OSError:
            pass
        raise
    except OSError as e:
        if falha_de_certificado(e):
            raise ErroAtualizacao("Não consegui baixar a atualização: %s." %
                                  motivo_da_falha(e))
        raise ErroAtualizacao("Não consegui baixar a atualização (%s). "
                              "Tente de novo." % e)
    if total and feito != total:
        # download cortado: o hash podia bater com um arquivo parcial e o
        # erro só aparecia depois, como "arquivo corrompido"
        os.remove(destino)
        raise ErroAtualizacao(
            "A atualização veio incompleta (%d de %d bytes). Tente de novo."
            % (feito, total))
    if h.hexdigest() != esperado:
        os.remove(destino)
        raise ErroAtualizacao("O arquivo baixado não confere com o "
                              "SHA-256 publicado, então não foi usado.")
    return destino


def extrair(arquivo_zip, pasta, progresso=None, programa=None):
    """Extrai o zip em `pasta` e devolve a pasta Aurora Social de dentro dela.
    `progresso(feito, total)`: quantos itens ja foram extraidos. `programa`:
    a pasta do programa em uso; so os modulos instalados nela ficam."""
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(pasta)
    raiz = os.path.realpath(pasta)
    try:
        with zipfile.ZipFile(arquivo_zip) as z:
            nomes = z.namelist()
            if "Aurora Social/" + EXE not in nomes:
                raise ErroAtualizacao("O arquivo da atualização não tem o "
                                      "%s." % EXE)
            for n in nomes:
                alvo = os.path.realpath(os.path.join(pasta, n))
                if alvo != raiz and not alvo.startswith(raiz + os.sep):
                    raise ErroAtualizacao("O arquivo da atualização tem "
                                          "caminhos inválidos.")
            for i, n in enumerate(nomes, 1):
                z.extract(n, pasta)
                if progresso:
                    progresso(i, len(nomes))
    except zipfile.BadZipFile:
        raise ErroAtualizacao("O arquivo da atualização está corrompido.")
    nova = os.path.join(pasta, "Aurora Social")
    if programa:
        from aurora_social.nucleo import pacote_de_modulos as pm
        lista = pm.ler_lista(programa)
        if lista is not None:
            pm.podar(nova, lista)
    return nova


class UsarZip(Exception):
    """A atualizacao so do que mudou nao e possivel; vale o zip inteiro."""


def _sha_do_arquivo(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _caminho_seguro(base, rel):
    """`rel` (com `/`) dentro de `base`, ou None."""
    partes = rel.split("/")
    if (not rel or rel.startswith(("/", "\\")) or ":" in rel
            or any(p in ("", ".", "..") for p in partes)):
        return None
    alvo = os.path.realpath(os.path.join(base, *partes))
    raiz = os.path.realpath(base)
    return alvo if alvo.startswith(raiz + os.sep) else None


def url_do_arquivo(tag, sha):
    from aurora_social.nucleo.atualizacao import REPO
    return "https://github.com/%s/releases/download/%s/%s.gz" % (
        REPO, tag, sha)


def baixar_diferencas(lanc, pasta, programa, progresso=None, preparando=None,
                      abrir=_abrir, cancelado=None, verificando=None):
    """Monta a pasta nova baixando so os arquivos que mudaram: os iguais aos
    da pasta em uso (`programa`) sao copiados, e os modulos que a pessoa nao
    instalou nem entram. `verificando(feito, total)` conta os arquivos
    conferidos com os da pasta em uso; `progresso(feito, total)`, bytes baixados;
    `preparando(feito, total)`, arquivos copiados. Devolve a pasta Aurora Social
    montada. Levanta UsarZip se nao der (o chamador baixa o zip inteiro) e
    ErroAtualizacao se a pessoa cancelou."""
    from aurora_social.nucleo import pacote_de_modulos as pm
    if not lanc.url_arquivos or not _url_ok(lanc.url_arquivos):
        raise UsarZip("sem lista de arquivos")
    try:
        with abrir(lanc.url_arquivos) as r:
            dados = json.loads(r.read(16 << 20).decode("utf-8"))
        arquivos = dados["arquivos"]
        if not isinstance(arquivos, dict) or not arquivos:
            raise ValueError("lista vazia")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise UsarZip("lista de arquivos ilegível: %s" % e)
    shutil.rmtree(pasta, ignore_errors=True)
    nova = os.path.join(pasta, "Aurora Social")
    os.makedirs(nova)

    def checar():
        if cancelado is not None and cancelado():
            raise ErroAtualizacao("Atualização cancelada.")

    def igual_local(rel, info):
        local = _caminho_seguro(programa, rel)
        try:
            return bool(local) and os.path.isfile(local) and \
                os.path.getsize(local) == int(info["tamanho"]) and \
                _sha_do_arquivo(local) == info["sha256"]
        except (OSError, KeyError, ValueError, TypeError):
            return False

    def baixar_um(rel, info, ja=0, total=0):
        tag = info.get("tag")
        if not tag or not re.fullmatch(r"[0-9A-Za-z._-]+", str(tag)):
            raise UsarZip("sem cópia de %s" % rel)
        destino = _caminho_seguro(nova, rel)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        parcial = destino + ".gz.part"
        url = url_do_arquivo(tag, info["sha256"])
        feito = ja
        try:
            with abrir(url) as r, open(parcial, "wb") as f:
                for bloco in iter(lambda: r.read(1 << 20), b""):
                    checar()
                    f.write(bloco)
                    feito += len(bloco)
                    if progresso:
                        progresso(feito, total)
            h = hashlib.sha256()
            with gzip.open(parcial, "rb") as g, open(destino, "wb") as f:
                for bloco in iter(lambda: g.read(1 << 20), b""):
                    h.update(bloco)
                    f.write(bloco)
        except ErroAtualizacao:
            raise
        except (OSError, EOFError, zlib.error) as e:
            raise UsarZip("não baixou %s: %s" % (rel, e))
        finally:
            try:
                os.remove(parcial)
            except OSError:
                pass
        if h.hexdigest() != info["sha256"]:
            raise UsarZip("%s não confere" % rel)
        return feito

    try:
        # a lista de modulos primeiro: ela diz o que nao entra
        info = arquivos.get(pm.MANIFESTO)
        if info is None:
            raise UsarZip("sem %s" % pm.MANIFESTO)
        if not igual_local(pm.MANIFESTO, info):
            baixar_um(pm.MANIFESTO, info)
        else:
            shutil.copy2(os.path.join(programa, pm.MANIFESTO),
                         os.path.join(nova, pm.MANIFESTO))
        lista = pm.ler_lista(programa)
        pular = set() if lista is None else pm.arquivos_a_pular(
            pm.ler_manifesto(nova), lista)
        copiar, baixar = [], []
        conferidos = 0
        for rel, info in arquivos.items():
            checar()
            conferidos += 1
            if verificando:
                verificando(conferidos, len(arquivos))
            if (rel == pm.MANIFESTO or rel in pular
                    or rel.split("/")[0] in MANTER
                    or _caminho_seguro(nova, rel) is None):
                continue
            (copiar if igual_local(rel, info) else baixar).append((rel, info))
        total = sum(int(i.get("gz") or i.get("tamanho") or 0)
                    for _, i in baixar)
        if lanc.tamanho and total >= lanc.tamanho * 0.8:
            raise UsarZip("quase tudo mudou")
        feito = 0
        for rel, info in baixar:
            feito = baixar_um(rel, info, feito, total)
        for i, (rel, _) in enumerate(copiar, 1):
            checar()
            destino = _caminho_seguro(nova, rel)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copy2(os.path.join(programa, *rel.split("/")), destino)
            if preparando:
                preparando(i, len(copiar))
    except (ErroAtualizacao, UsarZip):
        shutil.rmtree(pasta, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(pasta, ignore_errors=True)
        raise UsarZip("falhou: %s" % e)
    if not os.path.isfile(os.path.join(nova, EXE)):
        shutil.rmtree(pasta, ignore_errors=True)
        raise UsarZip("sem %s" % EXE)
    log.info("atualização só do que mudou: %d baixado(s), %d copiado(s)",
             len(baixar), len(copiar))
    return nova


def _bat(texto):
    return texto.replace("%", "%%")


MODELO = r"""@echo off
chcp 65001 >nul
set "P=@P@"
set "N=@N@"
set "A=@A@"
set "F=@F@"
set /a t=0
:esperar
if exist "%A%" rmdir /s /q "%A%" 2>nul
move "%P%" "%A%" >nul 2>&1
if not errorlevel 1 goto trocar
set /a t+=1
if %t% geq 90 goto desistir
ping -n 2 127.0.0.1 >nul
goto esperar
:trocar
move "%N%" "%P%" >nul 2>&1
if errorlevel 1 goto desfazer
for %%K in (@MANTER@) do if exist "%A%\%%K" move "%A%\%%K" "%P%\" >nul
goto abrir
:desfazer
move "%A%" "%P%" >nul 2>&1
:desistir
echo falhou> "%F%"
:abrir
start "" "%P%\@EXE@"
exit
"""


def montar_script(programa, nova, executavel=EXE):
    """O texto do script que troca a pasta depois que o programa fecha."""
    texto = MODELO
    for chave, valor in (("@P@", _bat(programa)), ("@N@", _bat(nova)),
                         ("@A@", _bat(pasta_antiga(programa))),
                         ("@F@", _bat(marca_de_falha(programa))),
                         ("@MANTER@", " ".join(MANTER)),
                         ("@EXE@", executavel)):
        texto = texto.replace(chave, valor)
    return "\r\n".join(texto.splitlines()) + "\r\n"


def aplicar(programa, nova, executavel=EXE):
    """Escreve o script ao lado da pasta nova e o inicia separado. No Linux
    instala o .deb via apt (o chamador fecha o programa em seguida)."""
    if plataforma.LINUX:
        deb = nova if str(nova).endswith(".deb") else programa
        # O .deb baixado mora na pasta de espera (temporária); o script
        # também: nada de gravar em /usr/lib como usuário comum.
        diretorio = os.path.dirname(str(deb)) or tempfile.gettempdir()
        if not os.path.isdir(diretorio) or not os.access(diretorio, os.W_OK):
            diretorio = tempfile.gettempdir()
        script = os.path.join(diretorio, "atualizar-aurora.sh")
        #Usa a mesma elevacao do instalador (pkexec, fallback sudo) e escape
        # por shlex: nome de pacote com espaco ou aspas nao vira outro comando.
        # pkexec pede a senha em Janela (o script roda destacado, sem
        # terminal: um sudo ai travaria esperando senha que nunca vem)
        cmd_el = plataforma.elevacao(["apt", "install", "-y", deb])
        if (not cmd_el or cmd_el[0] == "apt") and shutil.which("pkexec"):
            cmd_el = ["pkexec", "apt", "install", "-y", deb]
        cmd = " ".join(shlex.quote(str(p)) for p in cmd_el)
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/bin/sh\n"
                    "# espera o app fechar antes de instalar o .deb\n"
                    "i=0\n"
                    "while pgrep -f aurora-social >/dev/null 2>&1 && "
                    "[ \"$i\" -lt 90 ]; do\n"
                    "  sleep 1\n"
                    "  i=$((i+1))\n"
                    "done\n"
                    "exec %s\n" % cmd)
        os.chmod(script, 0o755)
        subprocess.Popen(["sh", script], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        log.info("atualização Linux preparada: %s (%s)", deb, cmd)
        return script
    script = os.path.join(os.path.dirname(nova), "atualizar.bat")
    with open(script, "w", encoding="utf-8", newline="") as f:
        f.write(montar_script(programa, nova, executavel))
    # sem DETACHED_PROCESS: com ele o CREATE_NO_WINDOW nao vale, e cada ping da
    # espera abre uma janela, que o leitor de tela le ("ping 127.0.0.1")
    subprocess.Popen(
        ["cmd", "/c", script], cwd=os.path.dirname(programa),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.info("atualização preparada: %s", nova)
    return script
