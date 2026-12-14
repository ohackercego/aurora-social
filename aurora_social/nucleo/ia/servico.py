# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Faz o trabalho: le a midia, escolhe o provedor da tarefa, envia o pedido
e devolve o texto. A rede entra como parametro (`enviar`), para testar."""
import json
import logging
import mimetypes
import os
import re
import struct
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass

from aurora_social import VERSAO

from aurora_social.nucleo.ia import catalogo as cat
from aurora_social.nucleo.ia import gemini_arquivos
from aurora_social.nucleo.ia import limites
from aurora_social.nucleo.ia import prompts
from aurora_social.nucleo.ia import provedores as prov
from aurora_social.nucleo.ia import video as quadros_de_video
from aurora_social.nucleo.ia.provedores import ErroIA, Midia

log = logging.getLogger("aurora_social.ia")

TEMPO_LIMITE = 180
subir_arquivo = gemini_arquivos.subir     # os testes trocam por um falso

def _png_branco(lado):
    """Um PNG branco de lado x lado pixels (pequeno, para testar chave e
    modelo sem gastar quase nada; 1x1 e recusado por alguns modelos de
    visao)."""
    def bloco(tipo, dados):
        corpo = tipo + dados
        return struct.pack(">I", len(dados)) + corpo + struct.pack(
            ">I", zlib.crc32(corpo) & 0xFFFFFFFF)
    branco = bytes([255, 255, 255])
    linhas = b"".join(bytes([0]) + branco * lado for _ in range(lado))
    assinatura = bytes([137, 80, 78, 71, 13, 10, 26, 10])
    return (assinatura + bloco(b"IHDR", struct.pack(
        ">IIBBBBB", lado, lado, 8, 2, 0, 0, 0)) +
        bloco(b"IDAT", zlib.compress(linhas)) + bloco(b"IEND", b""))


PNG_MINIMO = _png_branco(64)


@dataclass
class Resultado:
    texto: str
    provedor: str          # nome legivel
    modelo: str
    via_quadros: bool = False   # video visto por quadros (sem a fala)
    falhas: tuple = ()     # "Provedor: motivo" dos que falharam antes


def _mime(caminho, dados, genero):
    """O tipo MIME pelo que o arquivo e (os primeiros bytes), senao pela
    extensao."""
    inicio = dados[:16]
    if inicio.startswith(b"%PDF"):
        return "application/pdf"
    if inicio.startswith(b"OggS"):
        return "audio/ogg"
    if inicio[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "image/webp"
    if inicio.startswith(b"\x89PNG"):
        return "image/png"
    if inicio.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if inicio.startswith(b"GIF8"):
        return "image/gif"
    if dados[4:8] == b"ftyp":
        return "video/mp4" if genero == "video" else "audio/mp4"
    adivinhado = mimetypes.guess_type(caminho)[0]
    if adivinhado:
        return adivinhado
    return {"audio": "audio/ogg", "imagem": "image/jpeg",
            "figurinha": "image/webp", "video": "video/mp4",
            "pdf": "application/pdf"}[genero]


def carregar_midia(caminho, genero, mime=None, provedor=""):
    """Midia pronta para enviar. ErroIA se o arquivo nao serve."""
    if genero not in cat.GENEROS:
        raise ErroIA("genero", "Tipo de arquivo desconhecido.")
    try:
        tamanho = os.path.getsize(caminho)
    except OSError:
        raise ErroIA("arquivo", "O arquivo não está no computador. Baixe a "
                                "mídia antes.")
    if tamanho == 0:
        raise ErroIA("arquivo", "O arquivo está vazio.")
    if provedor in cat.PROVEDORES or provedor == "meta":
        limite, origem = limites.limite(provedor, genero)
    else:
        limite, origem = cat.limite_bytes(genero, provedor), ""
    if tamanho > limite and provedor == "gemini":
        # passou do pedido comum: o Gemini recebe pela API de arquivos
        limite, origem = limites.limite(limites.ARQUIVOS_GEMINI, genero)
        if tamanho <= limite:
            with open(caminho, "rb") as f:
                inicio = f.read(16)
            return Midia(genero, mime or _mime(caminho, inicio, genero), b"",
                         os.path.basename(caminho), tamanho=tamanho)
    if tamanho > limite:
        raise ErroIA("grande", limites.texto_de_limite(
            tamanho, limite, origem,
            cat.PROVEDORES[provedor].nome if provedor in cat.PROVEDORES
            else "este provedor"))
    with open(caminho, "rb") as f:
        dados = f.read()
    return Midia(genero, mime or _mime(caminho, dados, genero), dados,
                 os.path.basename(caminho))


def enviar_pela_rede(pedido):
    """Faz o pedido HTTP e devolve o JSON da resposta. ErroIA com a causa
    em portugues se der errado."""
    if pedido.metodo == "GET":
        dados, cabecalhos = None, dict(pedido.cabecalhos)
    elif pedido.corpo is not None:
        dados, cabecalhos = pedido.corpo, dict(pedido.cabecalhos)
    else:
        dados = json.dumps(pedido.json).encode("utf-8")
        cabecalhos = dict(pedido.cabecalhos, **{
            "Content-Type": "application/json"})
    # Sem um User-Agent proprio a Groq (Cloudflare) responde 403, erro 1010,
    # ao do Python, e parece chave recusada
    cabecalhos.setdefault("User-Agent", "Aurora Social/" + VERSAO)
    req = urllib.request.Request(pedido.url, data=dados, headers=cabecalhos,
                                 method=pedido.metodo)
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_LIMITE) as r:
            bruto = r.read(cat.MAX_RESPOSTA_BYTES + 1)
    except urllib.error.HTTPError as e:
        try:
            detalhe = e.read(2048).decode("utf-8", "replace")
        except Exception:
            detalhe = ""
        raise _erro_http(e.code, detalhe)
    except TimeoutError:
        raise ErroIA("tempo", "O provedor demorou demais para responder.")
    except (urllib.error.URLError, OSError):
        raise ErroIA("rede", "Não consegui falar com o provedor. Veja a "
                             "conexão com a internet.")
    if len(bruto) > cat.MAX_RESPOSTA_BYTES:
        raise ErroIA("resposta", "A resposta do provedor veio grande demais.")
    try:
        return json.loads(bruto.decode("utf-8"))
    except ValueError:
        raise ErroIA("resposta", "A resposta do provedor não é válida.")


def _motivo(detalhe):
    """A mensagem de erro que o provedor mandou, curta, para a pessoa saber
    o que ele reclamou ("" se nao veio)."""
    try:
        dados = json.loads(detalhe)
        erro = dados.get("error", dados) if isinstance(dados, dict) else {}
        msg = erro.get("message") if isinstance(erro, dict) else str(erro)
    except ValueError:
        msg = detalhe
    msg = " ".join(str(msg or "").split()).rstrip(".")
    return (": " + msg[:220] + ("..." if len(msg) > 220 else "") + ".")         if msg else "."


_DIZ_TAMANHO = re.compile(
    r"too (large|big)|request_too_large|payload size|size limit|file size"
    r"|exceeds?\b.{0,30}\b(maximum|max|limit|size|allowed)"
    r"|(maximum|max)\w* (content |file |request |image )?size")


def _diz_tamanho(texto):
    """A mensagem de erro do provedor reclama do tamanho do arquivo?"""
    return bool(_DIZ_TAMANHO.search(texto))


def _erro_http(codigo, detalhe=""):
    texto = detalhe.lower()
    motivo = _motivo(detalhe)
    chave_ruim = ("api key not valid", "invalid_api_key", "api_key_invalid")
    sem_saldo = ("insufficient_quota", "exceeded your current quota",
                 "billing", "credit balance", "insufficient credits",
                 "payment required", "out of credits")
    # o Gemini responde 400, e nao 401, a uma chave que nao vale
    if codigo in (401, 403) or any(t in texto for t in chave_ruim):
        return ErroIA("chave", "O provedor recusou a chave. Confira a chave "
                               "em Configurações, Inteligência artificial.")
    if codigo == 402 or (codigo in (400, 429) and any(
            t in texto for t in sem_saldo)):
        return ErroIA("saldo", "A conta do provedor está sem créditos ou "
                               "passou da cota%s Veja o saldo e o plano no "
                               "site do provedor." % motivo)
    if codigo == 429:
        return ErroIA("limite", "O provedor limitou o uso (muitos pedidos em "
                                "pouco tempo)%s Tente de novo daqui a "
                                "pouco." % motivo)
    if codigo == 413 or (codigo in (400, 422) and _diz_tamanho(texto)):
        return ErroIA("grande", "O arquivo é grande demais para este "
                                "provedor%s" % motivo, http=codigo)
    if codigo in (400, 404, 422):
        return ErroIA("pedido", "O provedor não aceitou o pedido (erro %d)%s "
                                "Confira o modelo escolhido." % (
                                    codigo, motivo))
    return ErroIA("provedor", "O provedor está com problemas (erro %d)%s "
                              "Tente de novo mais tarde." % (codigo, motivo),
                  http=codigo)


def executar(genero, caminho, provedor, chave, modelo, perfil="medio",
             enviar=enviar_pela_rede, mime=None):
    """Transcreve ou descreve o arquivo. `modelo` e um nome ou uma lista, em
    ordem: se um nao existe mais ou o limite de uso dele acabou, tenta o
    proximo. Devolve o Resultado."""
    if provedor not in cat.PROVEDORES:
        raise ErroIA("provedor", "Escolha um provedor em Configurações, "
                                 "Inteligência artificial.")
    if not chave:
        raise ErroIA("chave", "Falta a chave de %s em Configurações, "
                              "Inteligência artificial." %
                     cat.PROVEDORES[provedor].nome)
    if not cat.aceita(provedor, genero):
        raise ErroIA("nao_aceita", "%s não faz isso com este tipo de "
                                   "arquivo." % cat.PROVEDORES[provedor].nome)
    quadros, instrucoes, pergunta = 0, None, None
    if genero == "video" and not _video_inteiro(provedor, caminho):
        # sem o video inteiro: os quadros espalhados, numa imagem so
        jpeg, tempos = quadros_de_video.grade_de_quadros(caminho, perfil)
        quadros = len(tempos)
        midia = Midia("imagem", "image/jpeg", jpeg, "quadros.jpg")
        instrucoes = prompts.instrucoes("video", perfil, quadros=quadros)
        pergunta = prompts.primeira_pergunta("video", quadros)
    else:
        midia = carregar_midia(caminho, genero, mime, provedor)
        instrucoes = prompts.instrucoes(genero, perfil)
        pergunta = prompts.primeira_pergunta(genero)
    nome_no_gemini = ""
    if midia.tamanho and not midia.uri:
        # grande demais para ir dentro do pedido: sobe antes (Gemini)
        try:
            nome_no_gemini, uri = subir_arquivo(caminho, midia.mime, chave)
        except ErroIA as e:
            if e.codigo == "grande":
                limites.aprender_recusa(limites.ARQUIVOS_GEMINI, midia.genero,
                                        midia.tamanho)
            raise
        midia = midia._replace(uri=uri)
    try:
        return _tentar_modelos(provedor, chave, modelo, midia, instrucoes,
                               pergunta, perfil, enviar, genero, quadros)
    finally:
        if nome_no_gemini:
            gemini_arquivos.apagar(nome_no_gemini, chave)


def _tentar_modelos(provedor, chave, modelo, midia, instrucoes, pergunta,
                    perfil, enviar, genero, quadros):
    modelos = [modelo] if isinstance(modelo, str) else list(modelo)
    for i, atual in enumerate(modelos):
        pedido = prov.montar_pedido(provedor, atual, chave, midia,
                                    instrucoes, pergunta, perfil)
        try:
            texto = prov.ler_resposta(provedor, enviar(pedido), genero)
        except ErroIA as e:
            # servidor sobrecarregado (503 e afins): outro modelo do mesmo
            # provedor costuma responder
            fora_do_ar = e.codigo == "provedor" and e.http in (500, 502, 503,
                                                               504)
            if (e.codigo in ("pedido", "limite") or fora_do_ar) and                     i + 1 < len(modelos):
                log.info("modelo %s recusado (%s, erro %s); tentando o "
                         "próximo", atual, e.codigo, e.http or "-")
                continue
            if e.codigo == "grande":
                # o provedor recusou pelo tamanho: o limite dele e esse
                limites.aprender_recusa(
                    limites.ARQUIVOS_GEMINI if midia.uri else provedor,
                    midia.genero, midia.bytes_totais)
            if e.http:
                log.info("%s falhou no modelo %s: erro %s, %s", provedor,
                         atual, e.http, e.texto[:200])
            raise
        limites.aprender_aceite(
            limites.ARQUIVOS_GEMINI if midia.uri else provedor,
            midia.genero, midia.bytes_totais)
        return Resultado(texto, cat.PROVEDORES[provedor].nome, atual,
                         bool(quadros))


# O que vale tentar com o proximo provedor da ordem: a falha e deste
# provedor (chave, saldo, limite, modelo, tamanho, rede...), nao do arquivo
PROXIMO_PROVEDOR = {"chave", "saldo", "limite", "pedido", "grande", "recusa",
                    "provedor", "rede", "tempo", "resposta", "nao_aceita",
                    "vazia"}


def _video_inteiro(provedor, caminho):
    """O video vai inteiro so ao provedor que o recebe e se couber."""
    try:
        tamanho = os.path.getsize(caminho)
    except OSError:
        return True      # o erro do arquivo sai em carregar_midia
    maior = limites.limite(provedor, "video")[0]
    if provedor == "gemini":      # acima do pedido comum, pela API de arquivos
        maior = max(maior, limites.limite(limites.ARQUIVOS_GEMINI,
                                          "video")[0])
    return cat.video_nativo(provedor) and tamanho <= maior


def executar_em_ordem(genero, caminho, ordem, chave_de, modelos, perfil,
                      enviar=enviar_pela_rede, ao_tentar=None,
                      ordem_audio=(), meta=None, externos=None):
    """Tenta os provedores na ordem em que a pessoa os organizou, ate um
    funcionar. `chave_de(provedor)` devolve a chave ("" = sem chave, pula).
    `modelos` e o dicionario ia_modelos. Devolve o Resultado; se nenhum
    funcionou, levanta o erro do ultimo que foi tentado. `meta`, se dado, e
    tentado antes de todos: meta(midia, instrucoes, pergunta) -> texto (a
    Meta AI, pela conta do WhatsApp); se falhar, vale a ordem. `externos`
    ({chave: executor}, como `meta`) tem os bots e a Meta AI no meio da
    `ordem`, cada um na sua posicao entre os provedores."""
    r = None
    falhas = []
    if meta is not None:
        try:
            r = executar_meta(genero, caminho, perfil, meta)
        except ErroIA as e:
            log.info("Meta AI falhou (%s); seguindo a ordem dos provedores",
                     e.codigo)
            falhas.append(_falha("Meta AI", e))
        except Exception:
            log.exception("Meta AI")
    if r is None and externos:
        r = _em_ordem_com_externos(genero, caminho, ordem, chave_de, modelos,
                                   perfil, enviar, ao_tentar, externos,
                                   falhas)
    elif r is None:
        r = _executar_em_ordem(genero, caminho, ordem, chave_de, modelos,
                               perfil, enviar, ao_tentar, falhas=falhas)
    r.falhas = tuple(falhas)
    log.info("%s respondeu (%s)%s", r.provedor, genero,
             "; falharam antes: " + "; ".join(falhas) if falhas else "")
    if genero == "video" and r.via_quadros and ordem_audio:
        r.texto += "\n\n" + _fala_do_video(
            caminho, ordem_audio, chave_de, modelos, perfil, enviar)
    return r


def _falha(nome, erro):
    """Uma linha curta do que falhou, para mostrar junto ao resultado."""
    texto = (erro.texto or erro.codigo or "").strip()
    if texto.lower().startswith(nome.lower() + ":"):
        texto = texto[len(nome) + 1:].strip()
    return "%s: %s" % (nome, texto[:120])


def _em_ordem_com_externos(genero, caminho, ordem, chave_de, modelos, perfil,
                           enviar, ao_tentar, externos, falhas=None):
    """A ordem com os externos no meio: os provedores seguidos viram um
    trecho, tentado por `_executar_em_ordem`; cada externo e tentado na sua
    vez. A falha de um (que valha tentar outro) passa ao proximo."""
    ultimo = None
    trecho = []
    for item in list(ordem) + [None]:
        if item is not None and item not in externos:
            trecho.append(item)
            continue
        if trecho:
            try:
                return _executar_em_ordem(genero, caminho, trecho, chave_de,
                                          modelos, perfil, enviar, ao_tentar,
                                          falhas=falhas)
            except ErroIA as e:
                if e.codigo not in PROXIMO_PROVEDOR:
                    raise
                ultimo = e
            trecho = []
        if item is None:
            break
        executor = externos[item]
        nome = getattr(executor, "nome", item)
        try:
            return executar_meta(genero, caminho, perfil, executor)
        except ErroIA as e:
            log.info("%s falhou (%s); seguindo a ordem", nome, e.codigo)
            ultimo = ErroIA(e.codigo, e.texto)
            if falhas is not None:
                falhas.append(_falha(nome, e))
        except Exception:
            log.exception(nome)
    if ultimo is not None:
        raise ultimo
    raise ErroIA("provedor", "Nenhum provedor com chave está ligado para "
                             "isso. Escolha e ordene os provedores em "
                             "Configurações, Inteligência artificial.")


def executar_meta(genero, caminho, perfil, meta, mime=None):
    """Como `executar`, mas pela Meta AI (sem chave nem modelo): `meta`
    recebe a midia, as instrucoes e a pergunta e devolve o texto. Video vai
    por quadros, numa imagem so."""
    nome = getattr(meta, "nome", "Meta AI")
    if genero not in ("audio", "imagem", "figurinha", "video"):
        raise ErroIA("nao_aceita", "%s não faz isso com este tipo de "
                                   "arquivo." % nome)
    quadros = 0
    if genero == "video" and getattr(meta, "video_inteiro", False):
        # um bot que recebe o video como ele e
        midia = carregar_midia(caminho, "video", mime)
        instrucoes = prompts.instrucoes("video", perfil)
        pergunta = prompts.primeira_pergunta("video")
    elif genero == "video":
        jpeg, tempos = quadros_de_video.grade_de_quadros(caminho, perfil)
        quadros = len(tempos)
        midia = Midia("imagem", "image/jpeg", jpeg, "quadros.jpg")
        instrucoes = prompts.instrucoes("video", perfil, quadros=quadros)
        pergunta = prompts.primeira_pergunta("video", quadros)
    else:
        midia = carregar_midia(caminho, genero, mime, "meta")
        instrucoes = prompts.instrucoes(genero, perfil)
        pergunta = prompts.primeira_pergunta(genero)
    texto = meta(midia, instrucoes, pergunta)
    if not (texto or "").strip():
        raise ErroIA("vazia", "%s não respondeu." % nome)
    return Resultado(texto.strip(), nome, "", bool(quadros))


def _fala_do_video(caminho, ordem_audio, chave_de, modelos, perfil, enviar):
    """A fala do video, transcrita a parte: os quadros nao trazem o som.
    Texto pronto para somar a descricao."""
    try:
        t = _executar_em_ordem("audio", caminho, ordem_audio, chave_de,
                               modelos, perfil, enviar, None, "video/mp4")
    except ErroIA as e:
        if e.codigo == "vazia":
            return "Fala no vídeo: não encontrei fala."
        return "Fala no vídeo: não consegui transcrever. %s" % e.texto
    return "Fala no vídeo (%s): %s" % (t.provedor, t.texto)


def _executar_em_ordem(genero, caminho, ordem, chave_de, modelos, perfil,
                       enviar, ao_tentar, mime=None, falhas=None):
    ultimo = None
    tentados = 0
    for provedor in ordem:
        if provedor not in cat.PROVEDORES or not cat.aceita(provedor, genero):
            continue
        chave = chave_de(provedor)
        if not chave:
            continue
        tentados += 1
        if ao_tentar:
            ao_tentar(provedor)
        try:
            return executar(genero, caminho, provedor, chave,
                            cat.cadeia_de_modelos(provedor, modelos), perfil,
                            enviar, mime)
        except ErroIA as e:
            if e.codigo not in PROXIMO_PROVEDOR:
                raise
            log.info("%s falhou (%s); tentando o próximo da ordem", provedor,
                     e.codigo)
            ultimo = ErroIA(e.codigo, "%s: %s" % (
                cat.PROVEDORES[provedor].nome, e.texto))
            if falhas is not None:
                falhas.append(_falha(cat.PROVEDORES[provedor].nome, e))
    if ultimo is not None:
        raise ultimo
    raise ErroIA("provedor", "Nenhum provedor com chave está ligado para "
                             "isso. Escolha e ordene os provedores em "
                             "Configurações, Inteligência artificial.")


def preparar_texto(operacao, texto, contexto="", tom="natural",
                   destino=prompts.IDIOMA):
    """Corta o que passa do limite (fica o final, o mais recente) e monta a
    instrucao e a pergunta. Texto vazio e erro."""
    texto = (texto or "").strip()
    if not texto:
        raise ErroIA("vazia", "Não há texto para isso.")
    limite = cat.MAX_ENTRADA_TEXTO
    texto = texto[-limite:]
    sobra = limite - len(texto)
    contexto = (contexto or "").strip()
    contexto = contexto[-sobra:] if sobra > 0 else ""
    return (prompts.instrucoes_de_texto(operacao, tom=tom,
                                        destino=destino),
            prompts.pergunta_de_texto(operacao, texto, contexto))


def executar_texto(operacao, texto, provedor, chave, modelo, contexto="",
                   enviar=enviar_pela_rede, tom="natural",
                   destino=prompts.IDIOMA):
    """Corrige, redige ou resume o texto. `modelo` e um nome ou uma lista, em
    ordem, como em `executar`. Devolve o Resultado."""
    if provedor not in cat.PROVEDORES:
        raise ErroIA("provedor", "Escolha um provedor em Configurações, "
                                 "Inteligência artificial.")
    if not chave:
        raise ErroIA("chave", "Falta a chave de %s em Configurações, "
                              "Inteligência artificial." %
                     cat.PROVEDORES[provedor].nome)
    if not cat.aceita(provedor, "texto"):
        raise ErroIA("nao_aceita", "%s não faz isso com texto." %
                     cat.PROVEDORES[provedor].nome)
    instrucoes, pergunta = preparar_texto(operacao, texto, contexto, tom,
                                          destino)
    modelos = [modelo] if isinstance(modelo, str) else list(modelo)
    for i, atual in enumerate(modelos):
        pedido = prov.montar_pedido_de_texto(provedor, atual, chave,
                                             instrucoes, pergunta)
        try:
            resposta = prov.ler_resposta(provedor, enviar(pedido), "texto")
        except ErroIA as e:
            if e.codigo in ("pedido", "limite") and i + 1 < len(modelos):
                log.info("modelo %s recusado (%s); tentando o próximo", atual,
                         e.codigo)
                continue
            raise
        return Resultado(resposta, cat.PROVEDORES[provedor].nome, atual)


def executar_texto_em_ordem(operacao, texto, ordem, chave_de, modelos,
                            contexto="", enviar=enviar_pela_rede,
                            tom="natural", destino=prompts.IDIOMA):
    """Como `executar_em_ordem`, para texto: o primeiro provedor da ordem que
    tem chave e funciona."""
    preparar_texto(operacao, texto, contexto)       # texto vazio: erro logo
    ultimo = None
    for provedor in ordem:
        if provedor not in cat.PROVEDORES or not cat.aceita(provedor,
                                                            "texto"):
            continue
        chave = chave_de(provedor)
        if not chave:
            continue
        try:
            return executar_texto(
                operacao, texto, provedor, chave,
                cat.cadeia_de_modelos(provedor, modelos), contexto, enviar,
                tom, destino)
        except ErroIA as e:
            if e.codigo not in PROXIMO_PROVEDOR:
                raise
            log.info("%s falhou (%s); tentando o próximo da ordem", provedor,
                     e.codigo)
            ultimo = ErroIA(e.codigo, "%s: %s" % (
                cat.PROVEDORES[provedor].nome, e.texto))
    if ultimo is not None:
        raise ultimo
    raise ErroIA("provedor", "Nenhum provedor com chave está ligado para "
                             "isso. Escolha e ordene os provedores em "
                             "Configurações, Inteligência artificial.")


def listar_modelos(provedor, chave, enviar=enviar_pela_rede):
    """Os modelos que o provedor oferece a essa chave."""
    if not chave:
        raise ErroIA("chave", "Digite ou guarde a chave antes de obter os "
                              "modelos.")
    lista = prov.ler_modelos(provedor, enviar(
        prov.pedido_de_modelos(provedor, chave)))
    if not lista:
        raise ErroIA("vazia", "O provedor não listou nenhum modelo.")
    return lista


def testar(provedor, chave, modelo, enviar=enviar_pela_rede):
    """Pedido minimo para ver se a chave e o modelo funcionam. Devolve o
    texto da resposta ou levanta ErroIA."""
    midia = Midia("imagem", "image/png", PNG_MINIMO, "teste.png")
    pedido = prov.montar_pedido(provedor, modelo, chave, midia,
                                "Reply with the single word OK.",
                                "Reply with OK.", "curto")
    return prov.ler_resposta(provedor, enviar(pedido), "imagem")
