# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor do WhatsApp (neonize, ligacao Python da whatsmeow).

- O neonize bloqueia ao conectar: connect() roda numa thread so dele, e os
  envios passam por uma fila com a sua propria thread.
- Os eventos do WhatsApp chegam em threads do neonize: aqui so se converte,
  grava no banco e publica eventos para a interface.
- O WhatsApp so entrega historico logo depois do pareamento: o banco local e
  a fonte das conversas. O pacote de historico e guardado conforme o periodo
  escolhido pela pessoa antes de parear (OPCOES_HISTORICO).
- As mensagens enviadas pelo app nao voltam como evento: o app as registra.

O registro nunca grava texto de mensagens, telefones completos ou codigos.
"""
import base64
import contextlib
import ctypes
import dataclasses
import functools
import hashlib
import json
import logging
import os
import platform
import queue
import re
import sysconfig
import threading
import time
import traceback
import types
import unicodedata
import uuid

from aurora_social import config
from aurora_social.midia import armazem, envio
from aurora_social.midia import tipos_de_arquivo
from aurora_social.nucleo import chamadas as ch
from aurora_social.nucleo import enviar_contatos as cartoes
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import grupo as ng
from aurora_social.nucleo import limpeza
from aurora_social.nucleo import localizacao
from aurora_social.nucleo import online
from aurora_social.nucleo import uso
from aurora_social.provedores import conversas_recentes
from aurora_social.provedores.base import APAGAR_PENDENTE
from aurora_social.nucleo import mencoes as nucleo_mencoes
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import previa_links
from aurora_social.provedores.base import (CelularSemResposta, DownloadCancelado,
                                       ErroBloqueio, MidiaForaDoCelular,
                                      ErroMidia, ErroPerfil, Provedor)

log = logging.getLogger("aurora_social.whatsapp")

# O neonize poe <bot biz_bot="1"/> em toda mensagem de conversa privada, e o
# destinatario ve o selo "IA" com botoes de avaliacao. Desligado ja ao carregar
# o modulo (e de novo a cada conexao), antes de qualquer envio, para nunca
# depender da ordem em que as coisas abrem. A DLL do Aurora Social tambem nasce com
# o selo desligado; so "on" o liga.
os.environ["NEONIZE_BOT_TAG"] = "off"


class _ConsultaRecusada(RuntimeError):
    """O WhatsApp respondeu, mas recusou a consulta (id ou variaveis que
    este aparelho nao aceita): vale tentar a proxima candidata."""

class _VotoSemSuporte(Exception):
    """Nao da para votar nesta enquete de canal; a mensagem diz o motivo."""


class ColecaoFora(Exception):
    """O estado do WhatsApp nao confere: o envio espera a copia do celular."""


EMBRULHOS = ("deviceSentMessage", "ephemeralMessage", "viewOnceMessage",
             "viewOnceMessageV2", "viewOnceMessageV2Extension",
             "documentWithCaptionMessage", "editedMessage",
             "associatedChildMessage", "commentMessage",
             # outros envelopes (FutureProofMessage) do WhatsApp
             "groupMentionedMessage", "spoilerMessage", "botInvokeMessage",
             "limitSharingMessage", "questionMessage", "questionReplyMessage",
             "botForwardedMessage", "groupStatusMessage",
             "groupStatusMessageV2",
             # a enquete V4 vem dentro de um envelope
             "pollCreationMessageV4",
             # figurinha com audio embutido (25/11): o envelope guarda uma
             # Message com stickerMessage dentro, que por sua vez tem um
             # AudioMessage embutido (stickerMessage.audioMessage)
             "audioStickerMessage")
# Todas as versoes da mensagem que cria uma enquete (a V4 e aberta como
# envelope, ver EMBRULHOS)
CRIACAO_DE_ENQUETE = ("pollCreationMessage", "pollCreationMessageV2",
                      "pollCreationMessageV3", "pollCreationMessageV5",
                      "pollCreationMessageV6")
# Campos sem conteudo para a pessoa (chaves, controle): a mensagem e ignorada
SO_CONTROLE = {"senderKeyDistributionMessage", "messageContextInfo",
               "protocolMessage", "reactionMessage", "pollUpdateMessage",
               "encReactionMessage",
               "keepInChatMessage", "pinInChatMessage",
               # cabecalho de album (as fotos e videos chegam um a um),
               # aviso de grupo mencionado em status e aviso de historico
               "albumMessage", "groupStatusMentionMessage",
               "messageHistoryNotice",
               # edicao de um evento ou de uma enquete, cifrada com o segredo
               # da mensagem original: nao traz mensagem nova
               "secretEncryptedMessage",
               # resposta a um convite de evento (vou / nao vou), cifrada com
               # o segredo do evento: nao traz mensagem nova
               "encEventResponseMessage"}
# Tipos de recibo do neonize (Receipt.Type)
RECIBO_ENTREGUE, RECIBO_LIDO, RECIBO_LIDO_POR_MIM, RECIBO_OUVIDO = 1, 4, 5, 6
RECIBO_OUVIDO_POR_MIM = 7     # toquei a voz ou audio no celular
RECIBO_REENVIO = 3            # o aparelho nao decifrou e pede de novo
TEXTO_SESSAO_COM_DEFEITO = (
    "O celular não conseguiu ler o pedido, porque a conexão segura entre ele e "
    "o Aurora Social está com defeito. No celular, em Aparelhos conectados, "
    "desconecte o Aurora Social. Depois, conecte esta conta de novo em Ferramentas, "
    "Gerenciar contas.")
MAX_GUARDADAS = 2000
# Sem o aviso de fim da sincronia, os avisos voltam depois deste tempo sem
# chegar mensagem, ou no teto abaixo
TEMPO_MAX_SINCRONIA = 45
# Ja chegando mensagem acumulada: espera o aviso de fim do WhatsApp por mais
# tempo (so uma rede de seguranca, o normal e o aviso encerrar)
TEMPO_OCIOSO_COM_FILA = 600
TETO_SINCRONIA = 1800
# Oferta de chamada que veio na fila de quando o app estava fechado: mais velha
# que isto (s) ja nao esta tocando. So vale antes do fim da fila, para um
# relogio errado no computador nao calar as chamadas de verdade
OFERTA_VELHA_S = 60
# Passada a fila, a sincronizacao de mensagens antigas (pedido ao celular, novo
# pareamento) ainda pode trazer ofertas de chamada de tempos atras: com mais
# que isto (s) a oferta nunca esta tocando, mesmo com o relogio meio errado
OFERTA_ANTIGA_S = 600
# quanto a janela de chamada espera o evento com a data da oferta (s)
ESPERA_DATA_DA_OFERTA_S = 1.0
# espera (segundos) antes de cada nova tentativa de conexao; a ultima repete
ESPERAS_RECONEXAO = (3, 10, 30, 60, 120)
# Mensagem nao decifrada: depois de quantos segundos pedir ao celular que a
# reenvie (uma tentativa por prazo); so se ainda estiver como "aguardando"
ESPERAS_REENVIO = (20, 180)
# Nomes de grupo: um pedido por vez, com este intervalo (s) entre eles; se o
# WhatsApp responder 429 (rate-overlimit), espera ESPERA_LIMITE * tentativa
PASSO_NOMES_GRUPO = 1.0
ESPERA_LIMITE = 30
TENTATIVAS_NOME_GRUPO = 4
# HistorySync.HistorySyncType.ON_DEMAND e quantas mensagens pedir de cada vez
SYNC_SOB_DEMANDA = 6
QUANTAS_SOB_DEMANDA = 50

TEXTO_CELULAR_MUDO = ("A mídia expirou no WhatsApp e o celular não respondeu. "
                      "Confira se ele está ligado e com internet, abra o "
                      "WhatsApp nele e tente de novo em alguns minutos.")
# midia que expirou no servidor: quanto esperar o celular reenviar e, se ele nao
# responder, por quanto tempo nao perguntar de novo (um lote nao fica parado)
ESPERA_DO_CELULAR = 45
PAUSA_SEM_CELULAR = 60
# quanto esperar a resposta do celular antes de dizer que ele nao respondeu
ESPERA_DO_HISTORICO = 45
NAO_PEDI_AS_ANTIGAS = "Não consegui pedir as mensagens ao celular."
# a varredura para tras pede ate este numero de rodadas de ~50 mensagens, com
# uma pausa entre elas para nao saturar o celular
RODADAS_MAXIMAS = 60
RODADAS_MOVIMENTACAO = 80    # ate ~4000 mensagens para tras
SALTOS_DA_MOVIMENTACAO = 4   # recomecos depois de um fim antes do prazo
ESPERA_ENTRE_RODADAS = 1.0
# busca sozinha ao reconectar: quantas conversas e quantas rodadas no maximo
LIMITE_AUTOMATICAS = 40
RODADAS_AUTOMATICAS = 20
# Status de mensagem no historico (WebMessageInfo.Status)
HIST_ENTREGUE, HIST_LIDA, HIST_OUVIDA = 3, 4, 5
# A Meta AI: o endereco conhecido (o numero muda a cada conversa)
META_AI = "867051314767696@bot"
CONVERSAS_META_AI = (META_AI, "13135550002@s.whatsapp.net")
# O Muse (agente da Meta): o WhatsApp o chama de "Meta AI", igual a Meta AI
# comum; aqui ele tem o nome proprio para nao confundir as duas conversas
MUSE = "1807055946647697@bot"
NOME_DO_MUSE = "Muse"


def e_aviso_de_termos(texto):
    """O aviso da Meta AI pedindo para aceitar os termos pelo celular (nao
    e resposta). O texto exato varia: procura os sinais."""
    t = (texto or "").lower()
    pede = any(p in t for p in ("termos", "terms", "términos"))
    celular = any(p in t for p in ("celular", "telefone", "phone",
                                   "teléfono", "aparelho", "dispositivo",
                                   "aplicativo", "app"))
    aceitar = any(p in t for p in ("aceit", "accept", "acept", "concord",
                                   "continuar", "continue"))
    return pede and (celular or aceitar) and len(t) < 600


def e_conversa_de_robo_meta(cid):
    """A Meta AI usa um numero que muda a cada conversa: qualquer endereco
    @bot (ou o telefone antigo) e ela."""
    cid = cid or ""
    return cid.endswith("@bot") or cid in CONVERSAS_META_AI

# Conversas que nao sao conversas para a pessoa
IGNORAR_CONVERSAS = ("status@broadcast",)
# Cada pessoa com status vira uma "conversa" de tipo status, `status:<jid>`,
# com os status dela como mensagens (somem 24 h depois, como no WhatsApp)
# Arquivos a partir deste tamanho sobem e descem direto do disco, com
# progresso (e sem carregar o arquivo na memoria), se a DLL sabe fazer isso
LIMITE_ENVIO_POR_ARQUIVO = 8 * 1024 * 1024
PREFIXO_STATUS = "status:"
RESPOSTA_A_STATUS = "status!"       # resposta_a de um envio que cita status
VALIDADE_STATUS = 24 * 3600 + 3600
INTERVALO_ARQUIVADAS = 60   # segundos entre conferencias das arquivadas
IGNORAR_SERVIDORES = ("newsletter", "broadcast")

# Quanto historico pedir ao celular no pareamento: chave -> (rotulo, dias).
# None = o padrao do WhatsApp (so as mensagens recentes).
OPCOES_HISTORICO = {
    "recentes": ("Só as recentes (padrão do WhatsApp)", None),
    "30": ("Últimos 30 dias", 30),
    "180": ("Últimos 6 meses", 180),
    "365": ("Último ano", 365),
    "tudo": ("Todo o histórico (pode demorar e ocupar bastante espaço)",
             3650),
}


# o WhatsApp manda o 1o QR com 60 s de validade e os outros com 20 s
PRAZO_DO_PRIMEIRO_QR = 60.0
PRAZO_DO_QR = 20.0
MARGEM_DO_QR = 8.0


def sem_conexao(erro):
    """O pedido de codigo de pareamento chegou com a conexao ja fechada: o
    WhatsApp para de mandar QR Code e fecha o websocket uns 2 min e 40 s
    depois de abrir (60 s o primeiro QR e 20 s cada um dos outros cinco)."""
    return "not connected" in str(erro).lower()


def motivo_do_codigo(erro):
    """O que dizer quando o WhatsApp nao gerou o codigo de pareamento. O texto
    do erro vem da biblioteca (em ingles) e diz o que houve; ele entra na
    frase para a pessoa e para o relato, sem so o nome da classe."""
    texto = " ".join(str(erro).split())[:160]
    nome = type(erro).__name__
    return ("O WhatsApp não gerou o código (%s%s). Confira o número ou use o "
            "QR Code." % (nome, ": " + texto if texto else ""))


@contextlib.contextmanager
def arquitetura_do_processo():
    """O neonize escolhe a DLL pelo platform.machine(), que no Python 3.12+
    devolve o processador real. Num Windows ARM (maquina virtual em Mac, por
    exemplo) o Aurora Social x64 roda emulado e a conta pedia a DLL arm64, que
    nao existe: durante a importacao, diz a arquitetura do proprio processo."""
    real = platform.machine
    if sysconfig.get_platform() == "win-amd64" and \
            real().lower() not in ("amd64", "x86_64"):
        platform.machine = lambda: "AMD64"
        go_sem_preempcao_assincrona()
    try:
        yield
    finally:
        platform.machine = real


def go_sem_preempcao_assincrona(ambiente=None):
    """Num Windows ARM o Aurora Social x64 roda emulado, e a DLL em Go do neonize
    morria sem deixar rastro quando comecava a conectar (relato de pareamento,
    11/11/2026, Windows 11 build 22631). O Go interrompe as threads com
    SuspendThread/SetThreadContext (preempcao assincrona), que o emulador x64
    do Windows ARM trata mal; GODEBUG=asyncpreemptoff=1 desliga isso. Vale para
    o processo e tem de estar no ambiente antes de a DLL carregar."""
    ambiente = os.environ if ambiente is None else ambiente
    atual = [x for x in (ambiente.get("GODEBUG") or "").split(",") if x]
    if any(x.startswith("asyncpreemptoff=") for x in atual):
        return False
    ambiente["GODEBUG"] = ",".join(atual + ["asyncpreemptoff=1"])
    log.info("Windows ARM com o Aurora Social x64: GODEBUG=%s", ambiente["GODEBUG"])
    return True


_TRAVA_IMPORTACAO = threading.RLock()
_TRAVA_AGENDADAS = threading.Lock()


def eventos_do_neonize():
    """O modulo de eventos do neonize. E o primeiro a importar o neonize na
    conexao (o pacote carrega a DLL), entao tambem precisa da arquitetura
    certa: sem isso, num Windows ARM a DLL arm64 era pedida e a conta nao
    pareava."""
    # Duas contas conectando ao mesmo tempo importavam o neonize em threads
    # diferentes e o Python acusava _DeadlockError (13:00 de 12/11): uma de
    # cada vez, e mais uma tentativa se o erro vier mesmo assim
    with _TRAVA_IMPORTACAO:
        for tentativa in range(3):
            try:
                with arquitetura_do_processo():
                    import neonize.events as nev
                return nev
            except Exception as e:
                if "deadlock" not in type(e).__name__.lower() or tentativa == 2:
                    raise
                log.warning("importação do neonize em conflito; tentando de "
                            "novo")
                time.sleep(0.2)


# ----------------------------------------------------- conversao (testavel)
def campos(msg):
    try:
        return [f.name for f, _ in msg.ListFields()]
    except Exception:
        return []


def _varint(dados, i):
    valor = deslocamento = 0
    while True:
        b = dados[i]
        i += 1
        valor |= (b & 0x7F) << deslocamento
        if not (b & 0x80):
            return valor, i
        deslocamento += 7


def campos_brutos(msg):
    """[(numero, tipo_wire, tamanho_ou_valor)] de TODOS os campos na
    serializacao de `msg`, inclusive os que o nosso .proto nao conhece (nao
    aparecem em campos()/ListFields) - o UnknownFields() do protobuf nao
    funciona com o backend instalado (upb). Usado so para investigar tipos
    de mensagem novos da Meta; nunca registra o conteudo, so o formato."""
    try:
        dados = msg.SerializeToString()
    except Exception:
        return []
    saida, i, n = [], 0, len(dados)
    try:
        while i < n:
            tag, i = _varint(dados, i)
            numero, wire = tag >> 3, tag & 7
            if wire == 0:
                valor, i = _varint(dados, i)
                saida.append((numero, wire, valor))
            elif wire == 1:
                saida.append((numero, wire, 8))
                i += 8
            elif wire == 2:
                tamanho, i = _varint(dados, i)
                saida.append((numero, wire, tamanho))
                i += tamanho
            elif wire == 5:
                saida.append((numero, wire, 4))
                i += 4
            else:
                break
    except (IndexError, ValueError):
        pass
    return saida


def desembrulhar(msg):
    """Abre os envelopes ate a mensagem de verdade."""
    for _ in range(6):
        for nome in EMBRULHOS:
            try:
                if msg.HasField(nome):
                    if nome == "audioStickerMessage":
                        # a Meta pode ter posto o audio num campo que o
                        # nosso .proto ainda nao conhece (so sabemos abrir
                        # o campo 1, "message", o fallback) - registra o
                        # formato bruto pra investigar quando chegar um
                        # exemplo real com o audio de verdade
                        brutos = [t for t in
                                  campos_brutos(getattr(msg, nome))
                                  if t[0] != 1]
                        if brutos:
                            log.info(
                                "audioStickerMessage: campos desconhecidos "
                                "(numero, tipo_wire, tamanho/valor): %s",
                                brutos)
                    msg = getattr(msg, nome).message
                    break
            except (ValueError, AttributeError):
                continue
        else:
            break
    return msg


SEM_NOME = "Contato sem nome"
CANAL_SEM_NOME = "Canal"


class ListaDeTransmissao(Exception):
    """Envio para uma lista de transmissao: a biblioteca nao suporta."""


# caracteres que parecem vazios mas nao sao espaco (braille em branco etc.)
BRANCOS = "⠀ㅤᅟᅠ᠎"


def _achadas(n, _=True):
    """'1 mensagem que faltava' / 'N mensagens que faltavam'."""
    return "%d %s" % (n, "mensagem que faltava" if n == 1
                      else "mensagens que faltavam")


def recado_visivel(texto):
    """O recado sem espacos nas pontas; "" se so tem espacos e caracteres
    invisiveis (algumas pessoas deixam o recado em branco de proposito)."""
    texto = (texto or "").strip()
    if not any(unicodedata.category(c)[0] not in "CZ" and c not in BRANCOS
               for c in texto):
        return ""
    return texto


def so_numero(nome):
    """O nome da conversa e so o telefone (ou nada)? Esses sao os que a busca
    de nome tenta completar."""
    nome = (nome or "").strip()
    return (not nome or nome == SEM_NOME or nome.startswith("+")
            or parece_codigo(nome))


def parece_codigo(nome):
    """O 'nome' e so o codigo interno do WhatsApp (numero de endereco LID,
    JID)? Telefones de verdade aparecem com '+'."""
    nome = (nome or "").strip()
    return "@" in nome or (nome.isdigit() and len(nome) >= 14)


def jid_texto(jid):
    """JID -> 'usuario@servidor', sem o numero do aparelho."""
    if jid is None or not getattr(jid, "User", ""):
        return ""
    return "%s@%s" % (jid.User, jid.Server)


def limite_de_pedidos(erro):
    """O WhatsApp recusou por excesso de pedidos (status 429)?"""
    texto = str(erro)
    return "rate-overlimit" in texto or "status 429" in texto


def forma_da_exclusao(conversa, minha, remetente):
    """Como uma exclusao "so para mim" aponta a mensagem, sem os numeros:
    "grupo, de outra pessoa, remetente LID". O celular so apaga se a forma
    bater com a que ele guarda."""
    servidor = conversa.rsplit("@", 1)[-1] if "@" in conversa else ""
    tipo = {"g.us": "grupo", "lid": "individual por LID",
            "s.whatsapp.net": "individual por número"}.get(
                servidor, "conversa %s" % (servidor or "sem endereço"))
    if minha:
        return "%s, minha" % tipo
    rem = remetente.rsplit("@", 1)[-1] if "@" in (remetente or "") else ""
    quem = {"lid": "remetente LID", "s.whatsapp.net": "remetente número"}.get(
        rem, "sem remetente")
    return "%s, de outra pessoa, %s" % (tipo, quem)


def segundos(ts):
    """Timestamp do neonize (segundos ou milissegundos) -> segundos."""
    t = float(ts or 0)
    return t / 1000.0 if t > 1e11 else t


def _contexto(interna):
    for nome in ("extendedTextMessage", "imageMessage", "videoMessage",
                 "audioMessage", "documentMessage", "stickerMessage"):
        try:
            if interna.HasField(nome):
                sub = getattr(interna, nome)
                if sub.HasField("contextInfo"):
                    return sub.contextInfo
        except (ValueError, AttributeError):
            continue
    return None


def _encaminhada(ctx):
    """O contexto da mensagem diz que ela foi encaminhada (ou muito
    encaminhada)?"""
    try:
        return ctx is not None and bool(
            ctx.isForwarded or int(ctx.forwardingScore or 0) > 0)
    except (TypeError, ValueError, AttributeError):
        return False


def _prazo(ctx):
    """Segundos de prazo (mensagens temporarias) do contexto da mensagem; 0
    se nao ha."""
    try:
        return int(ctx.expiration or 0) if ctx is not None else 0
    except (TypeError, ValueError, AttributeError):
        return 0


def com_expiracao(mensagem, segundos):
    """A mensagem pronta para enviar, com o prazo das mensagens temporarias
    da conversa (o servidor nao poe sozinho: sem isso a mensagem nao some
    no celular). Texto simples vira extendedTextMessage."""
    segundos = int(segundos or 0)
    if segundos <= 0:
        return mensagem
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
        ContextInfo, ExtendedTextMessage)
    if mensagem.HasField("conversation"):
        texto = mensagem.conversation
        mensagem.ClearField("conversation")
        mensagem.extendedTextMessage.CopyFrom(ExtendedTextMessage(
            text=texto, contextInfo=ContextInfo(expiration=segundos)))
        return mensagem
    for nome in ("extendedTextMessage", "imageMessage", "videoMessage",
                 "audioMessage", "documentMessage", "stickerMessage",
                 "pollCreationMessage", "locationMessage", "contactMessage",
                 "contactsArrayMessage"):
        if mensagem.HasField(nome):
            getattr(mensagem, nome).contextInfo.expiration = segundos
            return mensagem
    return mensagem


def _valor_vcard(linha):
    return linha.split(":", 1)[1].strip() if ":" in linha else ""


def telefones_do_vcard(vcard):
    """[(telefone legivel, id do WhatsApp ou '')] dos TEL de um vCard. O
    parametro waid= diz o numero no WhatsApp; sem ele, so o texto."""
    achados = []
    for linha in (vcard or "").replace("\r", "").split("\n"):
        if not linha.upper().startswith(("TEL", "ITEM1.TEL", "ITEM2.TEL")):
            continue
        achou = re.search(r"waid=(\d+)", linha, re.I)
        texto = _valor_vcard(linha)
        digitos = achou.group(1) if achou else ""
        if digitos:
            achados.append(("+" + digitos, digitos + "@s.whatsapp.net"))
        elif texto:
            achados.append((texto, ""))
    return achados


def contatos_da_mensagem(interna, presentes=None):
    """[{'nome', 'telefone', 'id'}] dos cartoes de contato (um ou varios) da
    mensagem, um item por telefone. Entram nas pessoas da mensagem, e Enter
    numa delas abre a conversa."""
    cartoes = []
    try:
        if interna.HasField("contactMessage"):
            cartoes.append(interna.contactMessage)
        if interna.HasField("contactsArrayMessage"):
            cartoes += list(interna.contactsArrayMessage.contacts)
    except (ValueError, AttributeError):
        return []
    pessoas = []
    for c in cartoes:
        nome = c.displayName or ""
        tels = telefones_do_vcard(c.vcard) or [("", "")]
        for tel, id_ in tels[:3]:
            if nome or tel:
                pessoas.append({"nome": nome, "telefone": tel, "id": id_})
    return pessoas


def entradas_de_grupo(interna, texto=""):
    """Botoes "Entrar no grupo": o convite que um administrador manda (para
    quem so aceita grupos de contatos) e os links chat.whatsapp.com do texto
    (grupos e comunidades), mais os whatsapp.com/channel/ (canais).
    Entram junto das acoes da mensagem, com tipo "entrar"."""
    entradas, vistos = [], set()
    try:
        if interna.HasField("groupInviteMessage"):
            x = interna.groupInviteMessage
            if x.inviteCode:
                vistos.add(x.inviteCode)
                nome = x.groupName or "sem nome"
                entradas.append({
                    "tipo": "entrar", "rotulo": "Entrar no grupo " + nome,
                    "codigo": x.inviteCode, "grupo": x.groupJID,
                    "expira": int(x.inviteExpiration or 0), "nome": nome})
        if interna.HasField("extendedTextMessage"):   # link so na previa
            texto = "%s %s" % (texto or "",
                               interna.extendedTextMessage.matchedText)
    except (ValueError, AttributeError):
        pass
    entradas += ng.entradas_de_links(texto, vistos)
    return entradas


def opcoes_da_meta_ai(interna, texto):
    """As opcoes numeradas ("1. ...", "2. ...") no fim de uma resposta da
    Meta AI/Muse viram acoes de tipo "opcao_texto": escolher uma manda o texto
    da opcao como mensagem. No app oficial sao botoes; aqui chegam so no texto
    (o log mostra a parte de texto com as chaves __typename e text, nada mais)."""
    try:
        if not interna.HasField("richResponseMessage"):
            return []
    except (ValueError, AttributeError):
        return []
    return m.opcoes_numeradas(texto)


def mencoes_do_contexto(ctx):
    """[{'jid': ...}] de quem foi mencionado (@) na mensagem; os nomes sao
    achados depois, pelo provedor, que tem acesso aos contatos."""
    if ctx is None:
        return []
    return [{"jid": str(j)} for j in ctx.mentionedJID if str(j)]


def rotulos_dos_botoes(interna):
    """(botoes, opcoes): rotulos dos botoes e das linhas de lista."""
    botoes, opcoes = [], []
    try:
        if interna.HasField("buttonsMessage"):
            botoes += [b.buttonText.displayText
                       for b in interna.buttonsMessage.buttons]
        inter = None
        if interna.HasField("templateMessage"):
            t = interna.templateMessage
            h = t.hydratedTemplate if t.HasField("hydratedTemplate") else \
                t.hydratedFourRowTemplate
            for b in h.hydratedButtons:
                for nome in ("quickReplyButton", "urlButton", "callButton"):
                    if b.HasField(nome):
                        botoes.append(getattr(b, nome).displayText)
            if t.HasField("interactiveMessageTemplate"):
                inter = t.interactiveMessageTemplate
        if interna.HasField("interactiveMessage"):
            inter = interna.interactiveMessage
        if inter is not None and inter.HasField("nativeFlowMessage"):
            for b in inter.nativeFlowMessage.buttons:
                dados = json.loads(b.buttonParamsJSON or "{}")
                botoes.append(dados.get("display_text") or
                              dados.get("flow_cta") or "")
        if interna.HasField("listMessage"):
            for sec in interna.listMessage.sections:
                opcoes += [r.title for r in sec.rows]
    except Exception:
        log.info("não consegui ler os rótulos dos botões")
    return ([b for b in botoes if b], [o for o in opcoes if o])


def _partes_texto(*partes):
    return "\n".join(p.strip() for p in partes if p and p.strip())


def texto_estruturado(interna, presentes):
    """Texto das mensagens de empresa (botoes, modelos, listas, respostas a
    botoes, pedidos), com os botoes e opcoes no fim. None se o tipo nao e um
    destes."""
    texto = _texto_estruturado(interna, presentes)
    if texto is None:
        return None
    botoes, opcoes = rotulos_dos_botoes(interna)
    return _partes_texto(texto,
                         ("Botões: " + ", ".join(botoes)) if botoes else "",
                         ("Opções: " + ", ".join(opcoes)) if opcoes else "")


def _texto_estruturado(interna, presentes):
    if "buttonsMessage" in presentes:
        x = interna.buttonsMessage
        return _partes_texto(x.text, x.contentText, x.footerText)
    if "templateMessage" in presentes:
        x = interna.templateMessage
        h = x.hydratedTemplate if x.HasField("hydratedTemplate") else \
            x.hydratedFourRowTemplate
        texto = _partes_texto(h.hydratedTitleText, h.hydratedContentText,
                              h.hydratedFooterText)
        if texto:
            return texto
        if x.HasField("interactiveMessageTemplate"):
            return _texto_interativo(x.interactiveMessageTemplate)
        return ""
    if "interactiveMessage" in presentes:
        return _texto_interativo(interna.interactiveMessage)
    if "listMessage" in presentes:
        x = interna.listMessage
        return _partes_texto(x.title, x.description, x.footerText)
    if "buttonsResponseMessage" in presentes:
        return "resposta: " + interna.buttonsResponseMessage.\
            selectedDisplayText
    if "listResponseMessage" in presentes:
        return "resposta: " + interna.listResponseMessage.title
    if "templateButtonReplyMessage" in presentes:
        return "resposta: " + interna.templateButtonReplyMessage.\
            selectedDisplayText
    if "interactiveResponseMessage" in presentes:
        return "resposta: " + interna.interactiveResponseMessage.body.text
    if "orderMessage" in presentes:
        x = interna.orderMessage
        return _partes_texto("pedido", x.orderTitle, x.message)
    return None


NOMES_ACOES_INTERATIVAS = {
    "galaxy_message": "formulário do WhatsApp",
    "payment_info": "solicitação de pagamento",
    "review_and_pay": "solicitação de pagamento",
    "order_details": "detalhes do pedido",
    "send_location": "pedido de localização",
}


ACOES_DE_PAGAMENTO = ("payment_info", "review_and_pay", "order_details")


def _valor_em_dinheiro(v, moeda=""):
    """{'value': 12990, 'offset': 100} -> 'R$ 129,90'."""
    try:
        if isinstance(v, dict):
            desloc = int(v.get("offset") or 100)
            numero = int(v.get("value")) / desloc
        else:
            numero = float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return ""
    texto = ("%.2f" % numero).replace(".", ",")
    inteiro, dec = texto.split(",")
    inteiro = "{:,}".format(int(inteiro)).replace(",", ".")
    prefixo = "R$" if (moeda or "BRL").upper() == "BRL" else (moeda or "")
    return "%s %s,%s" % (prefixo, inteiro, dec)


def _detalhes_do_pagamento(dados):
    """Linhas com valor, itens, referencia e formas de pagamento (Pix etc.)
    de uma solicitacao de pagamento. Tolerante: campo que falta e pulado."""
    if not isinstance(dados, dict):
        return []
    moeda = str(dados.get("currency") or "")
    linhas = []
    pedido = dados.get("order") if isinstance(dados.get("order"), dict) \
        else {}
    for item in pedido.get("items") or []:
        if not isinstance(item, dict):
            continue
        nome = str(item.get("name") or "").strip()
        preco = _valor_em_dinheiro(item.get("amount"), moeda)
        qtd = item.get("quantity")
        linhas.append(_partes_texto(
            ("%s x " % qtd if qtd and str(qtd) != "1" else "") + nome,
            preco).replace("\n", ", "))
    total = _valor_em_dinheiro(dados.get("total_amount"), moeda)
    if total:
        linhas.append("Total: " + total)
    if dados.get("reference_id"):
        linhas.append("Referência: " + str(dados["reference_id"]))
    for forma in dados.get("payment_settings") or []:
        if not isinstance(forma, dict):
            continue
        tipo = str(forma.get("type") or "")
        d = forma.get(tipo) if isinstance(forma.get(tipo), dict) else {}
        if tipo == "pix_static_code":
            linhas.append("Pix: " + ", ".join(p for p in (
                str(d.get("key") or ""), str(d.get("merchant_name") or ""))
                if p))
        elif tipo == "pix_dynamic_code":
            linhas.append("Pix copia e cola: " + str(d.get("code") or ""))
        elif tipo == "payment_link":
            linhas.append("Link de pagamento: " + str(d.get("uri") or ""))
        elif tipo == "boleto":
            linhas.append("Boleto: " + str(d.get("digitable_line") or ""))
        elif tipo:
            linhas.append("Pagamento: " + tipo)
    return [l for l in linhas if l.strip()]


def _texto_interativo(x):
    texto = _partes_texto(x.header.title, x.body.text, x.footer.text)
    if not x.HasField("nativeFlowMessage"):
        return texto
    detalhes = []
    for b in x.nativeFlowMessage.buttons:
        if b.name in ACOES_DE_PAGAMENTO:
            try:
                detalhes += _detalhes_do_pagamento(
                    json.loads(b.buttonParamsJSON or "{}"))
            except ValueError:
                pass
    if texto:
        return _partes_texto(texto, "\n".join(detalhes))
    nomes = [NOMES_ACOES_INTERATIVAS.get(b.name, b.name)
             for b in x.nativeFlowMessage.buttons if b.name]
    return _partes_texto(
        ("mensagem interativa: " + ", ".join(nomes)) if nomes else "",
        "\n".join(detalhes))


def _botoes_da_meta_ai(x):
    """[(rotulo, endereco)] dos cartoes de conectar um servico (GitHub etc.)
    de uma resposta da Meta AI: o link de autorizacao vira botao."""
    botoes = []
    if not x.unifiedResponse.data:
        return botoes
    resposta = json.loads(bytes(x.unifiedResponse.data).decode("utf-8"))
    for secao in resposta.get("sections") or []:
        modelo = secao.get("view_model") or {}
        primitivos = modelo.get("primitives") or []
        if modelo.get("primitive"):
            primitivos = [modelo["primitive"]]
        for p in primitivos:
            if p.get("__typename") != "GenAIMuseConnectorActionCardPrimitive":
                continue
            url = (p.get("action_url") or "").strip()
            if url.lower().startswith(("http://", "https://")):
                nome = (p.get("title") or "").strip()
                botoes.append(("Conectar " + nome if nome else "Conectar",
                               url))
    return botoes


def botoes_do_whatsapp(interna):
    """[(rotulo, endereco)] dos botoes de link de mensagens de empresa."""
    botoes = []
    try:
        if interna.HasField("richResponseMessage"):
            botoes += _botoes_da_meta_ai(interna.richResponseMessage)
        if interna.HasField("templateMessage"):
            t = interna.templateMessage
            h = t.hydratedTemplate if t.HasField("hydratedTemplate") else \
                t.hydratedFourRowTemplate
            for b in h.hydratedButtons:
                if not b.HasField("urlButton"):
                    continue
                url = b.urlButton.URL
                if url:
                    botoes.append((b.urlButton.displayText or url, url))
        inter = None
        if interna.HasField("interactiveMessage"):
            inter = interna.interactiveMessage
        elif interna.HasField("templateMessage") and \
                interna.templateMessage.HasField("interactiveMessageTemplate"):
            inter = interna.templateMessage.interactiveMessageTemplate
        if inter is not None and inter.HasField("nativeFlowMessage"):
            for b in inter.nativeFlowMessage.buttons:
                if b.name != "cta_url":
                    continue
                dados = json.loads(b.buttonParamsJSON or "{}")
                url = dados.get("url") or dados.get("merchant_url") or ""
                if url:
                    botoes.append((dados.get("display_text") or url, url))
    except Exception:
        log.info("não consegui ler os botões de uma mensagem de empresa")
    return botoes


# nome da acao do botao que abre um formulario (Flow) dentro do WhatsApp
ACAO_DE_FORMULARIO = "galaxy_message"


def acoes_do_whatsapp(interna):
    """Botoes de resposta e opcoes de lista que o toque pode acionar:
    [{'tipo', 'rotulo', 'id', 'indice', 'descricao'}]. Tipos: modelo
    (botao de resposta rapida de modelo de empresa), botoes (buttonsMessage),
    fluxo (quick_reply de mensagem interativa) e lista (linha de lista).
    Botoes de link, ligar e pagamento nao entram: nao sao respostas."""
    acoes = []
    try:
        if interna.HasField("buttonsMessage"):
            for i, b in enumerate(interna.buttonsMessage.buttons):
                if b.buttonText.displayText:
                    acoes.append({"tipo": "botoes", "indice": i,
                                  "rotulo": b.buttonText.displayText,
                                  "id": b.buttonID})
        inter = None
        if interna.HasField("templateMessage"):
            t = interna.templateMessage
            h = t.hydratedTemplate if t.HasField("hydratedTemplate") else \
                t.hydratedFourRowTemplate
            for pos, b in enumerate(h.hydratedButtons):
                if b.HasField("quickReplyButton") and \
                        b.quickReplyButton.displayText:
                    acoes.append({
                        "tipo": "modelo",
                        "indice": b.index if b.index else pos,
                        "rotulo": b.quickReplyButton.displayText,
                        "id": b.quickReplyButton.ID})
            if t.HasField("interactiveMessageTemplate"):
                inter = t.interactiveMessageTemplate
        if interna.HasField("interactiveMessage"):
            inter = interna.interactiveMessage
        if inter is not None and inter.HasField("nativeFlowMessage"):
            for i, b in enumerate(inter.nativeFlowMessage.buttons):
                if b.name == ACAO_DE_FORMULARIO:
                    # formulario do WhatsApp (Flow): o rotulo vem em flow_cta
                    dados = json.loads(b.buttonParamsJSON or "{}")
                    acoes.append({
                        "tipo": "formulario", "indice": i,
                        "rotulo": dados.get("flow_cta") or
                        dados.get("display_text") or "Abrir o formulário",
                        "id": str(dados.get("flow_id") or ""),
                        "params": b.buttonParamsJSON or ""})
                    continue
                if b.name != "quick_reply":
                    continue
                dados = json.loads(b.buttonParamsJSON or "{}")
                if dados.get("display_text"):
                    acoes.append({"tipo": "fluxo", "indice": i,
                                  "rotulo": dados["display_text"],
                                  "id": dados.get("id") or str(i)})
        if interna.HasField("listMessage"):
            for sec in interna.listMessage.sections:
                for r in sec.rows:
                    if r.title:
                        acoes.append({"tipo": "lista", "indice": 0,
                                      "rotulo": r.title, "id": r.rowID,
                                      "descricao": r.description})
    except Exception:
        log.info("não consegui ler as ações de uma mensagem de empresa")
    return acoes


CAMPOS_INTERATIVOS = ("buttonsMessage", "templateMessage", "interactiveMessage",
                      "listMessage", "buttonsResponseMessage",
                      "listResponseMessage", "templateButtonReplyMessage",
                      "interactiveResponseMessage")


_CAMPOS_PESADOS = ("JPEGThumbnail", "jpegThumbnail", "contextInfo",
                   "mediaKey", "thumbnail", "fileEncSHA256", "fileSHA256",
                   "mediaKeyTimestamp", "directPath", "fileEncSha256",
                   "fileSha256", "streamingSidecar")


def _limpar(x, truncar=0, manter=()):
    """Tira miniaturas e chaves de midia de uma estrutura (dict/list) e, se
    `truncar`, corta textos maiores que isso."""
    if isinstance(x, dict):
        return {k: _limpar(v, truncar, manter) for k, v in x.items()
                if k not in _CAMPOS_PESADOS or k in manter}
    if isinstance(x, list):
        return [_limpar(v, truncar, manter) for v in x]
    if truncar and isinstance(x, str) and len(x) > truncar:
        return x[:truncar] + "…"
    return x


def original_com_acoes(interna, acoes):
    """JSON (sem miniaturas) da mensagem que tem botoes/opcoes, guardado
    para citar a mensagem inteira ao responder, como faz o celular. Vazio
    se nao ha acoes."""
    if not acoes:
        return ""
    from google.protobuf.json_format import MessageToDict
    try:
        return json.dumps(_limpar(MessageToDict(interna)), ensure_ascii=False,
                          separators=(",", ":"))
    except Exception:
        return ""


def estrutura_bruta(mensagem, info=None):
    """Estrutura original (JSON, sem miniaturas nem chaves) de uma mensagem
    do WhatsApp, para o menu Depurar. `mensagem` e o protobuf Message ou
    WebMessageInfo; `info` (opcional) e o Info do evento ao vivo."""
    from google.protobuf.json_format import MessageToDict
    saida = {}
    try:
        if info is not None:
            saida["info"] = _limpar(MessageToDict(info))
        saida["mensagem"] = _limpar(MessageToDict(mensagem), manter=(
            "contextInfo",))
    except Exception as e:
        saida["erro"] = "não consegui ler a estrutura: %s" % type(e).__name__
    return json.dumps(saida, ensure_ascii=False, indent=2, default=str)


def evento_do_hatch(interna):
    """O JSON de um hatchMetadataSync (o estado interno do Muse: pedidos de
    permissao, andamento...), ou {} se a mensagem nao e um."""
    try:
        if not interna.HasField("protocolMessage"):
            return {}
        op = interna.protocolMessage.aiMetadataOperation
        if not op.HasField("hatchMetadataSync"):
            return {}
        dados = json.loads(bytes(op.hatchMetadataSync.data).decode("utf-8"))
    except Exception:
        return {}
    return dados if isinstance(dados, dict) else {}


def decisao_de_permissao(approval_id, decisao):
    """Mensagem que o celular manda ao Muse para permitir ou negar um
    pedido (hitl.approval.decide), no mesmo formato visto ao vivo."""
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (Message,
                                                          ProtocolMessage)
    pm = ProtocolMessage(type=ProtocolMessage.AI_METADATA_OPERATION)
    h = pm.aiMetadataOperation.hatchMetadataSync
    h.data = json.dumps(
        {"version": 1, "payload": {"params": {
            "decision": decisao, "approval_id": approval_id},
            "method": "hitl.approval.decide"}, "type": "req"},
        ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    h.timestampMS = int(time.time() * 1000)
    h.requestID = str(uuid.uuid4()).upper()
    return Message(protocolMessage=pm)


_NOME_DE_ENUM = re.compile(r"^[A-Z][A-Z0-9_]{2,40}$")


def forma_sem_textos(x):
    """So o formato de uma estrutura (chaves e nomes de tipo em maiusculas):
    os textos viram '<texto N>', para o registro nao guardar o que foi
    escrito nas mensagens."""
    if isinstance(x, dict):
        return {k: forma_sem_textos(v) for k, v in x.items()}
    if isinstance(x, list):
        return [forma_sem_textos(v) for v in x[:5]]
    if isinstance(x, str):
        return x if _NOME_DE_ENUM.match(x) else "<texto %d>" % len(x)
    return "<n>" if isinstance(x, (int, float)) else x


def _nome_da_acao(nome):
    """O nome de uma acao de botao (galaxy_message, cta_url...) para o
    registro: so se parece mesmo um identificador; senao so o tamanho."""
    nome = nome or ""
    if re.fullmatch(r"[a-z][a-z0-9_]{0,39}", nome):
        return nome
    return "<texto %d>" % len(nome)


def _chaves_do_json(texto):
    """As chaves (nunca os valores) de um JSON de parametros."""
    try:
        dados = json.loads(texto or "{}")
    except ValueError:
        return ["<json invalido>"]
    if not isinstance(dados, dict):
        return ["<%s>" % type(dados).__name__]
    return sorted(_nome_da_acao(k) for k in dados)[:20]


def acoes_interativas(interna):
    """[{"acao": nome, "chaves": [...]}] dos botoes de fluxo de uma mensagem
    de empresa (e da resposta a eles), sem nenhum texto das mensagens: o
    registro mostra qual acao e (galaxy_message abre um formulario do
    WhatsApp, cta_url um link...) e que dados ela traz."""
    saida = []
    try:
        inter = None
        if interna.HasField("interactiveMessage"):
            inter = interna.interactiveMessage
        elif interna.HasField("templateMessage") and                 interna.templateMessage.HasField("interactiveMessageTemplate"):
            inter = interna.templateMessage.interactiveMessageTemplate
        if inter is not None and inter.HasField("nativeFlowMessage"):
            for b in inter.nativeFlowMessage.buttons[:10]:
                saida.append({"acao": _nome_da_acao(b.name),
                              "chaves": _chaves_do_json(b.buttonParamsJSON)})
        if interna.HasField("interactiveResponseMessage"):
            r = interna.interactiveResponseMessage
            if r.HasField("nativeFlowResponseMessage"):
                n = r.nativeFlowResponseMessage
                saida.append({"resposta": _nome_da_acao(n.name),
                              "chaves": _chaves_do_json(n.paramsJSON)})
    except Exception:
        log.info("não consegui ler as ações dos botões")
    return saida


def estrutura_interativa(interna):
    """Formato (sem textos longos nem imagens) de uma mensagem de empresa
    com botoes ou lista, para o registro: serve para implementarmos o toque
    nos botoes com dados reais. None se nao e deste tipo."""
    from google.protobuf.json_format import MessageToDict
    for nome in CAMPOS_INTERATIVOS:
        try:
            if not interna.HasField(nome):
                continue
            dados = MessageToDict(getattr(interna, nome))
        except Exception:
            continue

        return {nome: _limpar(dados, 80)}
    return None


def _de_comunidade(info):
    """O grupo e uma comunidade ou faz parte de uma?"""
    return bool(info.GroupParent.IsParent or
                info.GroupLinkedParent.LinkedParentJID.User)


def nome_do_grupo(info):
    """Nome para mostrar. O grupo de avisos de uma comunidade (subgrupo
    padrao) tem no servidor o nome da comunidade, mas o celular o mostra como
    "Avisos"; aqui fica "Avisos - <comunidade>" para nao se perder entre as
    conversas."""
    nome = info.GroupName.Name
    if nome and info.GroupIsDefaultSub.IsDefaultSubGroup and             info.GroupLinkedParent.LinkedParentJID.User:
        return "Avisos - %s" % nome
    return nome


def nome_verificado(info):
    """Nome verificado de empresa que vem junto da mensagem, ou ''."""
    try:
        return info.VerifiedName.Details.verifiedName or ""
    except Exception:
        return ""


def _texto_do_evento(x):
    """'evento: nome, inicio, local, descricao' (ou 'evento cancelado')."""
    partes = ["evento cancelado" if x.isCanceled else "evento: " + x.name]
    if x.isCanceled and x.name:
        partes.append(x.name)
    if x.startTime:
        partes.append("início " + time.strftime(
            "%d/%m/%Y %H:%M", time.localtime(x.startTime)))
    if x.endTime:
        partes.append("fim " + time.strftime(
            "%d/%m/%Y %H:%M", time.localtime(x.endTime)))
    local = x.location.name or x.location.address
    if local:
        partes.append("local: " + local)
    if x.joinLink:
        partes.append("link: " + x.joinLink)
    texto = ", ".join(partes)
    return texto + ("\n" + x.description if x.description else "")


def _texto_do_produto(x):
    """'produto: titulo, preco, descricao' de uma mensagem de catalogo."""
    p = x.product
    partes = ["produto: " + (p.title or "sem nome")]
    if p.priceAmount1000:
        partes.append("%s %.2f" % (p.currencyCode or "",
                                   p.priceAmount1000 / 1000))
    if p.URL:
        partes.append(p.URL)
    texto = ", ".join(p_.strip() for p_ in partes)
    return _partes_texto(texto, p.description, x.body)


def _sem_marcadores(texto):
    """O texto da Meta AI traz citacoes como {{chave}}trecho{{/chave}}."""
    return re.sub(r"\{\{([^\s}]+)}}([\s\S]*?)\{\{/[^\s}]+}}", r"\2", texto or "")


_CHAVES_DE_TEXTO = ("title", "subtitle", "text", "body", "description",
                    "label", "name", "message", "header", "cta_text")


def _textos_soltos(x, fundo=0):
    """Textos legiveis de uma parte desconhecida da resposta da Meta AI: os
    valores em texto de chaves como title, body e label, em qualquer nivel."""
    if fundo > 5:
        return ""
    achados = []
    if isinstance(x, dict):
        for k, v in x.items():
            if isinstance(v, str) and k in _CHAVES_DE_TEXTO and v.strip():
                achados.append(_sem_marcadores(v).strip())
            elif isinstance(v, (dict, list)):
                achados.append(_textos_soltos(v, fundo + 1))
    elif isinstance(x, list):
        achados = [_textos_soltos(v, fundo + 1) for v in x]
    unicos = []
    for a in achados:
        if a and a not in unicos:
            unicos.append(a)
    return chr(10).join(unicos)


def _texto_de_primitivo(p):
    """O que uma parte da resposta da Meta AI tem para ler. Partes sem texto
    (ainda pensando, separador, publicacoes) ficam de fora."""
    tipo = p.get("__typename", "")
    if tipo in ("GenAIMarkdownTextUXPrimitive", "FOATextPrimitive"):
        return _sem_marcadores(p.get("text"))
    if tipo == "GenAIMetadataTextPrimitive":
        return p.get("text") or ""
    if tipo == "GenAICodeUXPrimitive":
        return "".join(b.get("content") or "" for b in p.get("code_blocks") or [])
    if tipo == "GenATableUXPrimitive":
        return "\n".join(" | ".join(r.get("cells") or [])
                         for r in p.get("rows") or [])
    if tipo == "GenAILatexUXPrimitive":
        return (p.get("item") or {}).get("latex_expression") or \
            p.get("latex_expression") or ""
    if tipo in ("GenAIProductItemCardPrimitive", "GenAITaskPrimitive"):
        return p.get("title") or ""
    if tipo in ("GenAIImagePrimitive", "GenAIImaginePrimitive"):
        return "imagem gerada pela Meta AI"
    if tipo == "GenAIMuseConnectorActionCardPrimitive" and \
            str(p.get("action") or "").upper() == "CONNECT":
        # oferta de conectar um servico (GitHub etc.): nome e descricao; o link
        # que autoriza a conexao vira botao (botoes_do_whatsapp)
        nome = (p.get("title") or "").strip()
        linhas = ["A Meta AI oferece conectar " + (nome or "um serviço") + "."]
        sub = _sem_marcadores(p.get("subtitle")).strip()
        if sub and sub != nome:
            linhas.append(sub)
        return chr(10).join(linhas)
    # cartoes e conectores (ainda nao conhecidos): le os textos que trazem
    # e registra so a forma, para ajustarmos depois
    if tipo not in _PRIMITIVOS_SEM_TEXTO:
        # qualquer parte ainda nao conhecida (documento, anexo, cartao...):
        # registra o tipo e so a forma, para implementarmos depois
        try:
            log.info("parte da Meta AI desconhecida %s: %s", tipo,
                     json.dumps(forma_sem_textos(p), ensure_ascii=False)[:2500])
        except Exception:
            pass
    if any(k in tipo for k in ("Connector", "ActionCard", "Card")):
        return _textos_soltos(p)
    return ""


# partes da resposta da Meta AI que sabemos que nao tem texto para ler
_PRIMITIVOS_SEM_TEXTO = frozenset((
    "GenAIThinkingPrimitive", "GenAIDividerUXPrimitive"))


def _forma_da_resposta_rica(x):
    """Registra o formato (sem textos) de uma resposta rica da Meta AI: quais
    campos vem alem do texto (documentos, anexos). O conteudo de
    unifiedResponse e as submensagens ficam de fora, so nomes de campos."""
    try:
        from google.protobuf.json_format import MessageToDict
        d = MessageToDict(x)
        unif = d.pop("unifiedResponse", None)
        subs = d.pop("submessages", None)
        log.info("resposta rica da Meta AI: campos=%s unifiedResponse=%s "
                 "submensagens=%s forma=%s", sorted(d),
                 "sim" if unif else "não",
                 [sorted(s) for s in (subs or [])[:5]],
                 json.dumps(forma_sem_textos(d), ensure_ascii=False)[:1500])
    except Exception:
        log.info("não consegui ler a forma da resposta rica da Meta AI")


def _texto_da_resposta_unificada(dados):
    """Resposta da Meta AI no formato novo: JSON com as secoes da tela."""
    resposta = json.loads(bytes(dados).decode("utf-8"))
    partes, tipos = [], set()
    try:
        # so nomes de campos: mostra onde um documento anexado pode estar
        def _prims(s):
            modelo = s.get("view_model") or {}
            if modelo.get("primitive"):
                return [modelo["primitive"]]
            return modelo.get("primitives") or []
        log.info("resposta da Meta AI: chaves=%s secoes=%s",
                 sorted(k for k in resposta if k != "sections"),
                 [[sorted(s), sorted(s.get("view_model") or {}),
                   [p.get("__typename", "?") for p in _prims(s)]]
                  for s in (resposta.get("sections") or [])[:12]])
        for s in (resposta.get("sections") or [])[:12]:
            for p in _prims(s):
                if p.get("__typename") not in (
                        "GenAIMarkdownTextUXPrimitive", "FOATextPrimitive"):
                    log.info("parte da Meta AI %s: %s", p.get("__typename"),
                             json.dumps(forma_sem_textos(p),
                                        ensure_ascii=False)[:2500])
                else:
                    # so as chaves da parte de texto: as opcoes de resposta
                    # (1., 2.) podem vir em campos ao lado do texto
                    log.info("parte de texto da Meta AI: chaves=%s forma=%s",
                             sorted(p), json.dumps(
                                 {k: v for k, v in forma_sem_textos(p).items()
                                  if k != "text"}, ensure_ascii=False)[:1500])
        log.info("resposta da Meta AI, passthrough_payload: %s",
                 json.dumps(forma_sem_textos(
                     resposta.get("passthrough_payload")),
                     ensure_ascii=False)[:2500])
    except Exception:
        pass
    for secao in resposta.get("sections") or []:
        modelo = secao.get("view_model") or {}
        primitivos = modelo.get("primitives") or []
        if modelo.get("primitive"):
            primitivos = [modelo["primitive"]]
        for p in primitivos:
            tipos.add(p.get("__typename", "?"))
            partes.append(_texto_de_primitivo(p))
    texto = _partes_texto(*partes)
    if not texto:
        log.info("resposta da Meta AI sem texto; partes: %s",
                 ", ".join(sorted(tipos)) or "nenhuma")
    return texto


def _texto_de_submensagem(s):
    """Uma parte da resposta da Meta AI no formato antigo."""
    if s.HasField("codeMetadata"):
        return "".join(b.codeContent for b in s.codeMetadata.codeBlocks)
    if s.HasField("tableMetadata"):
        t = s.tableMetadata
        return _partes_texto(t.title, *[" | ".join(r.items) for r in t.rows])
    if s.HasField("latexMetadata"):
        return s.latexMetadata.text
    if s.HasField("imageMetadata"):
        return s.imageMetadata.imageText or "imagem gerada pela Meta AI"
    if s.HasField("gridImageMetadata"):
        return "imagem gerada pela Meta AI"
    if s.HasField("mapMetadata"):
        return _partes_texto(*[_partes_texto(a.title, a.body)
                               for a in s.mapMetadata.annotations])
    return s.messageText


def _texto_da_meta_ai(x):
    """Texto de uma resposta da Meta AI, '' se nao der para ler nenhum."""
    texto = ""
    if x.unifiedResponse.data:
        try:
            texto = _texto_da_resposta_unificada(x.unifiedResponse.data)
        except (ValueError, AttributeError, TypeError):
            log.warning("resposta da Meta AI em formato desconhecido (%d bytes)",
                        len(x.unifiedResponse.data))
    return texto or _partes_texto(
        *[_texto_de_submensagem(s) for s in x.submessages])


_AVISO_DE_MIDIA = re.compile(
    r"^\s*(A m[ií]dia nessa mensagem|Media in this message)\b")


def arquivos_da_meta_ai(interna):
    """Os arquivos que o Muse anexou a uma resposta, como DocumentMessage que
    o download comum entende (lista, talvez vazia). Eles vêm no
    passthrough_payload da resposta unificada: jarvis_envelope (JSON) ->
    file_metadata -> o encrypted_media com caminho, chaves e hashes."""
    achados = []
    try:
        if not interna.HasField("richResponseMessage"):
            return achados
        dados = interna.richResponseMessage.unifiedResponse.data
        if not dados:
            return achados
        resposta = json.loads(bytes(dados).decode("utf-8"))
        envelope = (resposta.get("passthrough_payload") or {}) \
            .get("jarvis_envelope")
        if isinstance(envelope, str):
            envelope = json.loads(envelope)
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import \
            DocumentMessage
        for caminho, f in ((envelope or {}).get("file_metadata")
                           or {}).items():
            try:
                e = f.get("encrypted_media") or {}
                if not (e.get("direct_path") and e.get("media_key_b64")):
                    continue
                nome = f.get("filename") or str(caminho).rsplit("/", 1)[-1]
                achados.append(DocumentMessage(
                    mimetype=f.get("mime_type") or e.get("mime_type") or "",
                    fileName=nome, directPath=e["direct_path"],
                    mediaKey=base64.b64decode(e["media_key_b64"]),
                    fileEncSHA256=base64.b64decode(
                        e.get("file_enc_sha256_b64") or ""),
                    fileSHA256=base64.b64decode(
                        e.get("file_sha256_b64") or ""),
                    fileLength=int(e.get("file_length")
                                   or f.get("size_bytes") or 0),
                    mediaKeyTimestamp=int(
                        (e.get("media_key_timestamp_ms") or 0) // 1000)))
            except (ValueError, AttributeError, TypeError, KeyError):
                log.info("não consegui ler um arquivo da resposta da "
                         "Meta AI")
    except (ValueError, AttributeError, TypeError, KeyError):
        log.info("não consegui ler os arquivos da resposta da Meta AI")
    return achados


def arquivo_da_meta_ai(interna):
    """O único arquivo da resposta do Muse, ou None se não há arquivo ou há
    mais de um (aí a mensagem ganha o botão de arquivos anexados)."""
    arquivos = arquivos_da_meta_ai(interna)
    return arquivos[0] if len(arquivos) == 1 else None


ACAO_ANEXOS = "anexos"


def anexos_da_meta_ai(interna, id_da_mensagem):
    """Botão 'Ver arquivos anexados' quando a resposta traz mais de um
    arquivo: [] ou uma ação com a lista (id próprio de cada um, nome,
    tamanho)."""
    arquivos = arquivos_da_meta_ai(interna)
    if len(arquivos) < 2:
        return []
    return [{"tipo": ACAO_ANEXOS,
             "rotulo": "Ver arquivos anexados (%d)" % len(arquivos),
             "arquivos": [{"id": "%s#%d" % (id_da_mensagem, n),
                           "nome": a.fileName, "tamanho": int(a.fileLength)}
                          for n, a in enumerate(arquivos, 1)]}]


def fichas_dos_anexos(interna, id_da_mensagem):
    """(id do anexo, ficha) de cada arquivo, para baixá-los depois; só quando
    a resposta tem mais de um (com um só, a ficha é da própria mensagem)."""
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    arquivos = arquivos_da_meta_ai(interna)
    if len(arquivos) < 2:
        return []
    return [("%s#%d" % (id_da_mensagem, n),
             Message(documentMessage=a).SerializeToString())
            for n, a in enumerate(arquivos, 1)]


def _sem_aviso_do_arquivo(texto, nome):
    """Tira do texto a linha 'Documento: <nome>' e o aviso 'A mídia nessa
    mensagem...' que o servidor escreve para quem não abre o arquivo."""
    linhas = []
    for linha in (texto or "").splitlines():
        s = linha.strip().replace("⁨", "").replace("⁩", "")
        if re.match(r"^(Documento|Document):\s", s) or \
                _AVISO_DE_MIDIA.match(s):
            continue
        linhas.append(linha)
    return "\n".join(linhas).strip()


def previa_do_whatsapp(interna):
    """A previa de link que quem enviou mandou junto do texto (titulo e
    descricao); o Aurora Social nao abre o link para gerar uma."""
    if not interna.HasField("extendedTextMessage"):
        return {}
    x = interna.extendedTextMessage
    return m.previa_de_link(x.matchedText, x.title,
                            x.description)


def enquete_do_whatsapp(interna):
    """Pergunta, opcoes e quantas dá para marcar de uma enquete criada ({} se
    a mensagem nao e uma enquete)."""
    presentes = set(campos(interna))
    for nome in CRIACAO_DE_ENQUETE:
        if nome in presentes:
            p = getattr(interna, nome)
            opcoes = [o.optionName for o in p.options]
            if not opcoes:
                return {}
            enq = {"pergunta": p.name, "opcoes": opcoes,
                   "maximo": int(p.selectableOptionsCount or 0) or
                   len(opcoes)}
            if p.pollType == 1:            # PollType.QUIZ
                enq["quiz"] = True
                certa = p.correctAnswer.optionName
                if certa in opcoes:
                    enq["correta"] = opcoes.index(certa)
            if p.hideParticipantName:
                enq["anonima"] = True
            if p.allowAddOption:
                enq["permite_adicionar"] = True
            if p.pollContentType == 2:     # PollContentType.IMAGE
                enq["com_imagens"] = True
            if p.endTime:
                # o WhatsApp manda em segundos; por garantia, aceita ms
                fim = float(p.endTime)
                enq["encerra_em"] = fim / 1000 if fim > 1e11 else fim
            return enq
    return {}


def resultado_da_enquete(interna):
    """Texto do resumo final que o WhatsApp manda quando a enquete fecha
    ('' se a mensagem nao e esse resumo)."""
    presentes = set(campos(interna))
    for nome in ("pollResultSnapshotMessage", "pollResultSnapshotMessageV3"):
        if nome in presentes:
            r = getattr(interna, nome)
            linhas = ["Resultado da %s: %s" % (
                "quiz" if r.pollType == 1 else "enquete", r.name)]
            for v in r.pollVotes:
                n = int(v.optionVoteCount)
                linhas.append("%s: %s" % (
                    v.optionName, "nenhum voto" if n == 0 else
                    "1 voto" if n == 1 else "%d votos" % n))
            return "; ".join(linhas)
    return ""


def consertar_decifrar_voto(cliente):
    """O neonize 0.5.2 esqueceu `DecryptPollVote` na lista das funcoes cujo
    retorno (um ponteiro de bytes do Go) vira `bytes`: sem isso, decifrar um
    voto levanta TypeError (\"expected bytes, LP_Bytes found\"). Poe o mesmo
    tratamento que as outras funcoes ja tem. Roda uma vez por biblioteca."""
    import ctypes
    go = next((getattr(cliente, a) for a in dir(cliente)
               if a.endswith("__client")), None)
    funcao = getattr(go, "DecryptPollVote", None)
    if funcao is None or getattr(funcao, "errcheck", None) is not None:
        return False

    def consumir(resultado, func, argumentos):
        if not resultado:
            return b""
        try:
            conteudo = resultado.contents
            if not conteudo.ptr or conteudo.size == 0:
                return b""
            return ctypes.string_at(conteudo.ptr, conteudo.size)
        finally:
            go.FreeBytesStruct(resultado)
    funcao.errcheck = consumir
    return True


def indices_do_voto(opcoes, selecionados):
    """Posicoes das opcoes escolhidas num voto: o WhatsApp manda o SHA-256 do
    texto de cada opcao marcada."""
    por_hash = {hashlib.sha256(o.encode()).digest(): i
                for i, o in enumerate(opcoes)}
    return sorted({por_hash[bytes(h)] for h in selecionados
                   if bytes(h) in por_hash})


def cabecalho_de_modelo(interna):
    """(nome do campo, midia) do cabecalho de um modelo de empresa
    (templateMessage) que traz documento, foto ou video; None se nao traz."""
    try:
        if not interna.HasField("templateMessage"):
            return None
        x = interna.templateMessage
        for nome_h in ("hydratedTemplate", "hydratedFourRowTemplate"):
            if not x.HasField(nome_h):
                continue
            h = getattr(x, nome_h)
            for nome in ("documentMessage", "imageMessage", "videoMessage"):
                if h.HasField(nome):
                    return nome, getattr(h, nome)
    except (ValueError, AttributeError):
        pass
    return None


def conteudo_de(interna):
    """(tipo, texto, segundos, nome_arquivo, tamanho) ou None se a mensagem
    nao tem nada para mostrar (chaves, reacoes, controle)."""
    presentes = set(campos(interna))
    if not presentes or presentes <= SO_CONTROLE:
        return None
    cab = cabecalho_de_modelo(interna)
    if cab:
        # modelo de empresa com anexo no cabecalho: a midia vira a mensagem
        # e o texto e os botoes do modelo ficam como legenda
        nome, x = cab
        legenda = texto_estruturado(interna, presentes) or ""
        if nome == "documentMessage":
            return (m.DOCUMENTO, legenda, 0, x.fileName or x.title,
                    x.fileLength)
        if nome == "imageMessage":
            return m.FOTO, legenda, 0, "", x.fileLength
        return m.VIDEO, legenda, x.seconds, "", x.fileLength
    if interna.conversation:
        return m.TEXTO, interna.conversation, 0, "", 0
    if "extendedTextMessage" in presentes:
        return m.TEXTO, interna.extendedTextMessage.text, 0, "", 0
    if "imageMessage" in presentes:
        x = interna.imageMessage
        return m.FOTO, x.caption, 0, "", x.fileLength
    if "videoMessage" in presentes:
        x = interna.videoMessage
        return m.VIDEO, x.caption, x.seconds, "", x.fileLength
    if "audioMessage" in presentes:
        x = interna.audioMessage
        return (m.VOZ if x.PTT else m.AUDIO), "", x.seconds, "", x.fileLength
    if "documentMessage" in presentes:
        x = interna.documentMessage
        return (m.DOCUMENTO, x.caption, 0, x.fileName or x.title,
                x.fileLength)
    if "stickerMessage" in presentes:
        x = interna.stickerMessage
        segundos = x.audioMessage.seconds if x.HasField("audioMessage") \
            else 0
        return m.FIGURINHA, "", segundos, "", x.fileLength
    for nome in CRIACAO_DE_ENQUETE:
        if nome in presentes:
            p = getattr(interna, nome)
            return m.OUTRO, ("quiz: " if p.pollType == 1 else "enquete: ") \
                + p.name, 0, "", 0
    resultado = resultado_da_enquete(interna)
    if resultado:
        return m.OUTRO, resultado, 0, "", 0
    if "locationMessage" in presentes:
        x = interna.locationMessage
        return m.OUTRO, localizacao.descrever(
            x.degreesLatitude, x.degreesLongitude, x.name, x.address,
            x.isLive, x.comment), 0, "", 0
    if "liveLocationMessage" in presentes:
        x = interna.liveLocationMessage
        return m.OUTRO, localizacao.descrever(
            x.degreesLatitude, x.degreesLongitude, ao_vivo=True,
            legenda=x.caption), 0, "", 0
    if "groupInviteMessage" in presentes:
        x = interna.groupInviteMessage
        return m.OUTRO, _partes_texto(
            "convite para o grupo: " + (x.groupName or "sem nome"),
            x.caption), 0, "", 0
    if "contactMessage" in presentes:
        x = interna.contactMessage
        tels = [t for t, _ in telefones_do_vcard(x.vcard)]
        return m.OUTRO, ", ".join(p for p in (
            "contato: " + (x.displayName or "sem nome"),
            ", ".join(tels)) if p), 0, "", 0
    if "ptvMessage" in presentes:       # mensagem de video (bolinha)
        x = interna.ptvMessage
        return m.VIDEO, x.caption, x.seconds, "", x.fileLength
    if "contactsArrayMessage" in presentes:
        x = interna.contactsArrayMessage
        nomes = []
        for c in x.contacts:
            tels = [t for t, _ in telefones_do_vcard(c.vcard)]
            nome = ", ".join(p for p in (c.displayName, *tels[:1]) if p)
            if nome:
                nomes.append(nome)
        return m.OUTRO, "%d contatos: %s" % (
            len(x.contacts), ("; " if any(", " in n for n in nomes)
                              else ", ").join(nomes)) if nomes else \
            "%d contatos" % len(x.contacts), 0, "", 0
    if "eventMessage" in presentes:
        return m.OUTRO, _texto_do_evento(interna.eventMessage), 0, "", 0
    if "productMessage" in presentes:
        return m.OUTRO, _texto_do_produto(interna.productMessage), 0, "", 0
    if "callLogMesssage" in presentes:      # assim mesmo, com tres s
        x = interna.callLogMesssage
        return m.OUTRO, ch.texto_do_registro(
            x.isVideo, x.CallOutcome.Name(x.callOutcome), x.durationSecs,
            x.CallType.Name(x.callType)), 0, "", 0
    if "richResponseMessage" in presentes:
        _forma_da_resposta_rica(interna.richResponseMessage)
        try:
            from google.protobuf.json_format import MessageToDict
            log.info("mensagem da Meta AI: campos=%s contexto=%s",
                     sorted(presentes), json.dumps(forma_sem_textos(
                         MessageToDict(interna.messageContextInfo)),
                         ensure_ascii=False)[:1500])
        except Exception:
            pass
        texto = _texto_da_meta_ai(interna.richResponseMessage)
        arq = arquivo_da_meta_ai(interna)
        if arq is not None:
            log.info("arquivo da Meta AI: %s (%s, %d bytes)", arq.fileName,
                     arq.mimetype, arq.fileLength)
            return (m.DOCUMENTO, _sem_aviso_do_arquivo(texto, arq.fileName),
                    0, arq.fileName, arq.fileLength)
        varios = arquivos_da_meta_ai(interna)
        if len(varios) > 1:
            log.info("arquivos da Meta AI: %d", len(varios))
            return m.TEXTO, _sem_aviso_do_arquivo(texto, ""), 0, "", 0
        if texto:
            return m.TEXTO, texto, 0, "", 0
    texto = texto_estruturado(interna, presentes)
    if texto:
        return m.TEXTO, texto, 0, "", 0
    if "conditionalRevealMessage" in presentes:
        # mensagem agendada: o conteudo vem cifrado e so abre com a chave de
        # revelacao, que o WhatsApp entrega na hora marcada. Ninguem sabe
        # ainda decifrar; o registro guarda o que chegou para estudarmos.
        x = interna.conditionalRevealMessage
        log.info("mensagem agendada cifrada: revealKeyID=%s payload=%d "
                 "bytes iv=%d bytes tipo=%s",
                 x.revealKeyID, len(x.encPayload), len(x.encIV),
                 x.ConditionalRevealMessageType.Name(
                     x.conditionalRevealMessageType))
        return m.OUTRO, ("mensagem agendada do WhatsApp: o conteúdo ainda "
                         "está cifrado e o Aurora Social não consegue abri-lo. "
                         "Veja no celular"), 0, "", 0
    if "placeholderMessage" in presentes:
        # o WhatsApp esconde o conteudo dos aparelhos conectados (so o celular
        # o recebe): nao ha o que abrir aqui
        try:
            tipo_ph = interna.placeholderMessage.PlaceholderType.Name(
                interna.placeholderMessage.type)
        except Exception:
            tipo_ph = "?"
        log.info("mensagem oculta dos aparelhos conectados: tipo=%s", tipo_ph)
        return m.OUTRO, ("mensagem que o WhatsApp não entrega aos aparelhos "
                         "conectados, só ao celular, como um código de "
                         "verificação. Veja no celular"), \
            0, "", 0
    # nao reconhecido: o nome do campo fica na mensagem e no registro, para
    # tratarmos cada caso
    desconhecidos = sorted(presentes - SO_CONTROLE)
    log.info("conteúdo ainda sem suporte: %s", ", ".join(desconhecidos))
    return m.OUTRO, "tipo do WhatsApp: " + ", ".join(desconhecidos), 0, \
        "", 0


def converter(evento, conta_id, conversa_id, autor=""):
    """MessageEv do neonize -> modelos.Mensagem, ou None se for so controle.
    Devolve tambem o JID (texto) de quem enviou, para responder e marcar
    como lida."""
    interna = desembrulhar(evento.Message)
    dados = conteudo_de(interna)
    if dados is None:
        return None, ""
    tipo, texto, seg, arquivo, tamanho = dados
    info = evento.Info
    origem = info.MessageSource
    minha = bool(origem.IsFromMe)
    ctx = _contexto(interna)
    forma = estrutura_interativa(interna)
    if forma:
        log.info("mensagem interativa: %s", json.dumps(
            forma_sem_textos(forma), ensure_ascii=False))
        acoes = acoes_interativas(interna)
        if acoes:
            log.info("ações da mensagem interativa: %s", json.dumps(
                acoes, ensure_ascii=False))
    msg = m.Mensagem(
        conta_id=conta_id, conversa_id=conversa_id, id=info.ID,
        autor="" if minha else (autor or info.Pushname or
                                nome_verificado(info)),
        minha=minha, data=segundos(info.Timestamp) or time.time(),
        tipo=tipo, texto=texto or "", segundos=int(seg or 0),
        nome_arquivo=arquivo or "", tamanho=int(tamanho or 0),
        estado=m.ENVIADA if minha else "",
        resposta_a=(ctx.stanzaID if ctx is not None and ctx.stanzaID
                    else ""),
        remetente="" if minha else jid_texto(origem.Sender))
    msg.expira = m.expira_em(msg.data, _prazo(ctx))
    interna_ = desembrulhar(evento.Message)
    acoes_ = acoes_do_whatsapp(interna_)
    m.guardar_extras(msg, botoes=botoes_do_whatsapp(interna_),
                     mencoes=mencoes_do_contexto(ctx) +
                     contatos_da_mensagem(interna_),
                     acoes=acoes_ + entradas_de_grupo(interna_, msg.texto) +
                     opcoes_da_meta_ai(interna_, msg.texto) +
                     anexos_da_meta_ai(interna_, msg.id),
                     original=original_com_acoes(interna_, acoes_),
                     previa=previa_do_whatsapp(interna_))
    enquete_ = enquete_do_whatsapp(interna_)
    if _encaminhada(ctx):
        m.atualizar_extras(msg, encaminhada=True)
    if enquete_:
        if conversa_id.endswith("@newsletter") and info.ServerID:
            # o voto em canal precisa do id que o servidor deu a enquete
            enquete_["servidor_id"] = int(info.ServerID)
        m.atualizar_extras(msg, enquete=enquete_)
    return msg, msg.remetente


CAMPOS_MIDIA = ("imageMessage", "videoMessage", "audioMessage",
                "documentMessage", "stickerMessage")


def variantes_de_documento(mensagem):
    """Para um documento que nao baixou (hmac invalido), as mesmas chaves
    como video, audio e imagem (o do tipo do arquivo primeiro)."""
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
        AudioMessage, ImageMessage, Message, VideoMessage)
    if not mensagem.HasField("documentMessage"):
        return []
    d = mensagem.documentMessage
    if not (d.mediaKey and d.directPath):
        return []
    tipos = {"video": ("videoMessage", VideoMessage),
             "audio": ("audioMessage", AudioMessage),
             "image": ("imageMessage", ImageMessage)}
    ordem = sorted(tipos, key=lambda k: not (d.mimetype or "").startswith(k))
    saida = []
    for k in ordem:
        campo, classe = tipos[k]
        corpo = classe(mimetype=d.mimetype, directPath=d.directPath,
                       mediaKey=d.mediaKey, fileEncSHA256=d.fileEncSHA256,
                       fileSHA256=d.fileSHA256, fileLength=d.fileLength,
                       mediaKeyTimestamp=d.mediaKeyTimestamp)
        saida.append(Message(**{campo: corpo}))
    return saida


def midia_expirou(erro):
    """O servidor disse que nao tem mais a midia (e o celular pode reenviar)?"""
    return re.search(r"status code (403|404|410)\b", str(erro)) is not None


def ficha_de(interna):
    """O minimo que o WhatsApp exige para baixar a midia depois (chaves e
    caminho), sem miniatura nem resposta citada. None se nao ha midia."""
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    try:
        if interna.HasField("ptvMessage"):
            # mensagem de video: e um VideoMessage, mas o whatsmeow so baixa
            # pelo campo videoMessage
            video = type(interna.ptvMessage)()
            video.CopyFrom(interna.ptvMessage)
            for campo in ("contextInfo", "JPEGThumbnail", "caption"):
                video.ClearField(campo)
            return Message(videoMessage=video).SerializeToString()
    except (ValueError, AttributeError):
        pass
    try:
        if interna.HasField("audioStickerMessage"):
            # figurinha com audio mais nova: o audio em si nao tem formato
            # conhecido ainda, mas o fallback (dentro do FutureProofMessage)
            # costuma ser uma figurinha comum - guarda isso, pelo menos a
            # imagem fica baixavel
            aninhada = ficha_de(interna.audioStickerMessage.message)
            if aninhada:
                return aninhada
    except (ValueError, AttributeError):
        pass
    arq = arquivo_da_meta_ai(interna)
    if arq is not None:
        return Message(documentMessage=arq).SerializeToString()
    cab = cabecalho_de_modelo(interna)
    for nome in CAMPOS_MIDIA:
        try:
            if cab and cab[0] == nome:
                origem = cab[1]
            elif interna.HasField(nome):
                origem = getattr(interna, nome)
            else:
                continue
        except (ValueError, AttributeError):
            continue
        sub = type(origem)()
        sub.CopyFrom(origem)
        for campo in ("contextInfo", "JPEGThumbnail", "caption"):
            try:
                sub.ClearField(campo)
            except ValueError:
                pass
        return Message(**{nome: sub}).SerializeToString()
    return None


def mime_da_ficha(dados):
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    interna = Message.FromString(dados)
    for nome in CAMPOS_MIDIA:
        if interna.HasField(nome):
            return getattr(interna, nome).mimetype
    return ""


# Colecoes do estado do aplicativo (arquivar, fixar, favoritar, contatos...)
COLECOES_DE_ESTADO = ("regular_high", "regular_low", "regular",
                      "critical_unblock_low", "critical_block")
COLECAO_DO_TIPO = {1: "critical_block", 2: "critical_unblock_low",
                   3: "regular_low", 4: "regular_high", 5: "regular"}


def sinal_de_queda(texto):
    """O que um aviso do whatsmeow diz sobre uma queda da conexao: "servidor"
    (o WhatsApp mandou fechar: fim do stream ou 503), "keepalive" (o ping nao
    foi respondido), "rede" (conexao reiniciada, "read tcp"), "EOF" (fechada,
    sem dizer por quem) ou "" se o aviso nao e de queda."""
    if "Received stream end frame" in texto or "503 stream error" in texto:
        return "servidor"
    if "Keepalive timed out" in texto:
        return "keepalive"
    if "Error reading from websocket" in texto:
        if "read tcp" in texto or "reset" in texto or "timeout" in texto:
            return "rede"
        return "EOF"
    return ""


def causa_da_queda(sinais):
    """Resume os sinais recentes numa causa so, do mais ao menos revelador."""
    for ordem in ("servidor", "keepalive", "rede", "EOF"):
        if ordem in sinais:
            return ordem
    return "desconhecida"


def colecao_fora_de_sincronia(texto):
    """Nome da colecao do estado do app que o whatsmeow nao conseguiu ler
    numa notificacao ("mismatching LTHash"), ou None se o texto e outro."""
    if "mismatching LTHash" not in texto:
        return None
    achado = re.search(r"failed to decode app state (\w+) patches", texto)
    return achado.group(1) if achado else None


def fim_do_silencio(valor, ms=False):
    """Fim do silencio como o WhatsApp manda (segundos, ou milissegundos
    com ms=True; -1 ou um numero enorme = para sempre) -> 0.0 (com som),
    -1.0 (para sempre) ou o timestamp em segundos."""
    valor = int(valor or 0)
    if valor == 0:
        return 0.0
    if valor < 0 or valor >= 2 ** 62:
        return -1.0
    if ms:
        valor /= 1000
    return -1.0 if valor > 4e9 else float(valor)


def silencio_do_armazem(valor):
    """O mesmo para MutedUntil do armazem do whatsmeow (segundos; o tempo
    zero do Go vem negativo e quer dizer sem silencio)."""
    valor = float(valor or 0)
    if valor <= 0:
        return 0.0
    return -1.0 if valor > 4e9 else valor


def jid_de_texto(texto):
    """'usuario@servidor' -> (usuario, servidor)."""
    if "@" not in (texto or ""):
        return texto or "", "s.whatsapp.net"
    usuario, servidor = texto.split("@", 1)
    return usuario.split(":")[0], servidor


def converter_historico(wmi, conta_id, conversa_id, autor=""):
    """WebMessageInfo do pacote de historico -> (Mensagem, jid de quem
    enviou) ou (None, "") se for so controle."""
    if not wmi.HasField("message"):
        return None, ""
    dados = conteudo_de(desembrulhar(wmi.message))
    if dados is None:
        return None, ""
    tipo, texto, seg, arquivo, tamanho = dados
    minha = bool(wmi.key.fromMe)
    estado = ""
    if minha:
        estado = {HIST_ENTREGUE: m.ENTREGUE, HIST_LIDA: m.LIDA,
                  HIST_OUVIDA: m.REPRODUZIDA}.get(int(wmi.status),
                                                  m.ENVIADA)
    forma = estrutura_interativa(desembrulhar(wmi.message))
    if forma:
        log.info("mensagem interativa: %s", json.dumps(
            forma_sem_textos(forma), ensure_ascii=False))
        acoes = acoes_interativas(desembrulhar(wmi.message))
        if acoes:
            log.info("ações da mensagem interativa: %s", json.dumps(
                acoes, ensure_ascii=False))
    ctx = _contexto(desembrulhar(wmi.message))
    remetente = wmi.key.participant or wmi.participant or wmi.key.remoteJID
    msg = m.Mensagem(
        conta_id=conta_id, conversa_id=conversa_id, id=wmi.key.ID,
        autor="" if minha else (autor or wmi.pushName or ""),
        minha=minha, data=segundos(wmi.messageTimestamp),
        tipo=tipo, texto=texto or "", segundos=int(seg or 0),
        nome_arquivo=arquivo or "", tamanho=int(tamanho or 0),
        estado=estado,
        resposta_a=(ctx.stanzaID if ctx is not None and ctx.stanzaID
                    else ""),
        remetente="" if minha else _sem_aparelho(remetente))
    msg.expira = m.expira_em(msg.data, _prazo(ctx))
    interna_ = desembrulhar(wmi.message)
    acoes_ = acoes_do_whatsapp(interna_)
    m.guardar_extras(msg, botoes=botoes_do_whatsapp(interna_),
                     mencoes=mencoes_do_contexto(ctx) +
                     contatos_da_mensagem(interna_),
                     acoes=acoes_ + entradas_de_grupo(interna_, msg.texto) +
                     opcoes_da_meta_ai(interna_, msg.texto) +
                     anexos_da_meta_ai(interna_, msg.id),
                     original=original_com_acoes(interna_, acoes_),
                     previa=previa_do_whatsapp(interna_))
    enquete_ = enquete_do_whatsapp(interna_)
    if _encaminhada(ctx):
        m.atualizar_extras(msg, encaminhada=True)
    if enquete_:
        m.atualizar_extras(msg, enquete=enquete_)
    if wmi.starred:
        m.atualizar_extras(msg, favorita=True)
    return msg, remetente


def _sem_aparelho(jid):
    """'5551...:12@s.whatsapp.net' -> '5551...@s.whatsapp.net'."""
    usuario, servidor = jid_de_texto(jid)
    return "%s@%s" % (usuario, servidor) if usuario else ""


def props_do_aparelho(historico):
    """DeviceProps: o nome 'Aurora Social' no celular e quanto historico pedir."""
    from neonize.proto.waCompanionReg.WAWebProtobufsCompanionReg_pb2 \
        import DeviceProps
    props = DeviceProps(os="Aurora Social", platformType=DeviceProps.DESKTOP)
    dias = OPCOES_HISTORICO.get(historico, OPCOES_HISTORICO["recentes"])[1]
    if dias:
        props.requireFullSync = True
        props.historySyncConfig.fullSyncDaysLimit = dias
        props.historySyncConfig.fullSyncSizeMbLimit = 102400
        props.historySyncConfig.storageQuotaMb = 102400
    return props


# avisos de sistema do grupo que o celular manda no historico (stubType do
# WebMessageInfo): 27 adicionou, 28 removeu, 31 entrou por convite, 32 saiu,
# 140 entrou com o pedido aprovado
STUBS_DE_MEMBROS = {27: "adicionou", 28: "removeu", 31: "convite",
                    32: "saiu", 140: "aprovado"}


def stubs_do_historico(dados):
    """Contagem por tipo dos avisos de sistema dos grupos de um pacote de
    historico, para o log (so numeros)."""
    cont = {}
    for c in dados.conversations:
        if not c.ID.endswith("@g.us"):
            continue
        for h in c.messages:
            t = int(h.message.messageStubType)
            if t:
                cont[t] = cont.get(t, 0) + 1
    return cont


def _usuario_do_jid(texto):
    """So o numero ou o id de um endereco ("55..:3@s.whatsapp.net")."""
    return (texto or "").split("@")[0].split(":")[0]


def _jid_do_parametro(parametro):
    """Os parametros do aviso vem como endereco ou como JSON com lid e pn."""
    if parametro.startswith("{"):
        try:
            d = json.loads(parametro)
            return d.get("pn") or d.get("phoneNumber") or d.get("lid") or \
                d.get("id") or ""
        except (ValueError, AttributeError):
            return ""
    return parametro


def resumo_historico(dados):
    """Numeros do pacote de historico (sem conteudo), para o log."""
    convs = list(dados.conversations)
    msgs = sum(len(c.messages) for c in convs)
    return {
        "tipo": int(dados.syncType),
        "conversas": len(convs),
        "mensagens": msgs,
        "com_nome": sum(1 for c in convs if c.name or c.displayName),
        "grupos": sum(1 for c in convs if c.ID.endswith("@g.us")),
        "lid": sum(1 for c in convs if c.ID.endswith("@lid")),
        "nao_lidas": sum(c.unreadCount for c in convs),
        "pushnames": len(dados.pushnames),
        "progresso": int(dados.progress),
    }


# ---------------------------------------------------------------- provedor
def _ultima_vez(valor):
    """Segundos desde 1970 de um "visto por ultimo", ou 0 se o valor nao
    serve (escondido costuma vir como a data zero do Go, negativa, e alguns
    avisos trazem milissegundos)."""
    try:
        v = float(valor or 0)
    except (TypeError, ValueError):
        return 0.0
    if v > 1e11:
        v /= 1000
    return v if 0 < v < time.time() + 86400 else 0.0


class ProvedorWhatsApp(Provedor):
    servico = "whatsapp"

    def __init__(self, conta, barramento, banco, pedir=None,
                 pasta_sessoes=None, fabrica_cliente=None,
                 historico="recentes"):
        super().__init__(conta, barramento, banco, pedir)
        self.historico = historico
        self._desligada = False     # desconectada pelo celular
        self._pareando = False      # QR ou codigo em andamento
        self._qrs_vistos = 0        # QR Codes desta conexao (o 1o dura 60 s)
        self._prazo_do_qr = None    # relogio: o QR seguinte nao veio
        self._chamadas = {}         # id da chamada -> dados (so aviso)
        self._ofertas_velhas = set()  # chamadas que ja nao estao tocando
        self._chamadas_ocultas = set()   # ignoradas (opcao de avisar desligada)
        self._fila_entregue = False   # a fila offline desta conexao acabou
        self._voz = None            # ChamadasWhatsApp, se as chamadas estao ligadas
        self._destino_video = None  # f(cid, largura, altura, rgb), da janela
        self._disponivel = False    # presenca "disponivel" enviada
        self._observadas = {}       # JID da conversa observada -> conversa_id
        self._presenca_cid = None   # a conversa aberta com presenca
        self._membros_do_grupo = {}  # JID de membro do grupo aberto -> pessoa
        self._online_do_grupo = set()   # pessoas do grupo aberto online
        self._varridas = {}         # JID verificado (contatos online) -> id
        self._presencas_recebidas = 0
        self._presencas_sem_par = 0
        self._varrendo = False      # verificando quem esta online
        self._cancelar_varredura = threading.Event()
        self._janela_usada = False  # a janela do programa esta em uso
        self._janela_gen = 0        # para o atraso de 20 s ao sair da janela
        self._ouvinte = None
        self._ouvinte_quedas = None
        self._sinais_de_queda = []   # (monotonic, sinal) dos avisos recentes
        self._queda_desde = None     # monotonic do inicio da queda
        self._no_ar_desde = None     # monotonic do ultimo conectado
        self._ultimo_reparo = {}
        self._nao_reconectar = False  # banida ou aberta em outro lugar
        self._lid_para_numero = {}  # do pacote de historico
        self._apelidos = {}         # jid -> nome de perfil (pushname)
        self.pasta_sessoes = pasta_sessoes or config.pasta("sessoes")
        self.fabrica_cliente = fabrica_cliente or self._criar_cliente
        self.cliente = None
        self._fila = queue.Queue()
        self._fila_nomes = queue.Queue()    # nomes de grupo a buscar
        self._parar = threading.Event()
        self._threads = []
        self._conversas = {c.id: c for c in banco.conversas(conta.id)}
        muse = self._conversas.get(MUSE)
        if muse is not None and muse.nome != NOME_DO_MUSE and \
                not banco.nome_de_contato(conta.id, MUSE, MUSE):
            muse.nome = NOME_DO_MUSE        # antes aparecia como "Meta AI"
            banco.salvar_conversas([muse])
        self._remetentes = {}      # id da msg -> (jid de quem enviou, texto)
        self._nao_lidas = {}       # conversa -> [(id, jid do remetente)]
        self._vistas = set()
        self._nomes_grupo_pedidos = set()
        self._nomes_empresa_pedidos = set()
        self._nomes_completados = {}    # conversa -> quando a busca foi feita
        self._sem_nome_registrados = set()
        self._conectada = False
        self._go_pronto = threading.Event()   # a DLL ja registrou o cliente
        self._cache_mencoes = {}   # jid mencionado -> nome, id, telefone
        self._mencoes_tentadas = {}  # jid sem nome -> quando procurei por ultimo
        self._escrita_conferida = {}   # grupo -> quando conferi se posso escrever
        self._grupos_lidos = {}    # grupo -> quando os participantes foram lidos
        self._arquivada_vista = {}  # conversa -> arquivada, como o celular disse
        self._ajustes_vistos = {}   # (conversa, campo) -> fixada/silenciada
        self._celular_mudo_ate = 0.0    # nao pedir midia ao celular ate entao
        self._midia_avisada_em = 0.0    # ultimo aviso de pedido ao celular
        self._recuperando = set()   # colecoes do estado em recuperacao
        # um aviso de estado por vez: o whatsmeow nao trava o envio, e dois
        # saindo da mesma versao batem no servidor (409)
        self._trava_envio_estado = threading.Lock()
        self._colecoes_fora = set()  # nao adianta enviar ate o celular responder
        self._apagadas_daqui = set()  # ids que o Aurora Social mandou apagar
        self._no_limite = False      # o ultimo aviso de estado bateu no 429
        self._enviando_pendentes = False
        self._busca_ativa = False   # laco da busca periodica do estado
        self._ultimas_posicoes = {}  # (conversa, quem) -> (lat, lon, quando)
        self._em_nova_tentativa = set()   # colecoes que o laco de novas tentativas cuida
        self._ultima_conferencia = 0.0
        self._sincronizando = False
        self._progresso_historico = 0   # 0 = nada em andamento
        # o celular respondeu ao pedido de conversas que o pareamento omitiu
        self._conversas_recentes_ok = threading.Event()
        self._pedindo_conversas = False
        self._pedidos_de_historico = 0  # pedidos de mensagens que faltam
        self._relogios_de_historico = []  # um por pedido sem resposta
        self._celular_pediu_reenvio_em = 0.0  # nao decifrou um pedido meu
        self._varreduras = {}   # conversa -> andamento da busca para tras
        self._ancoras_da_sincronia = {}   # conversa -> mais antiga entregue
        self._auto_fila = []    # buscas sozinhas esperando a vez
        self._auto_resumo = None   # conversas/novas da rodada de buscas
        self._fila_anunciada = None   # mensagens na fila offline (aviso)
        self._recebidas_na_sincronia = 0
        self._sincronia_geracao = 0     # cada conexao tem o seu vigia
        self._sincronia_inicio = self._sincronia_ultima = 0.0
        self._trava = threading.RLock()

    # ----------------------------------------------------------- execucao
    def _criar_cliente(self):
        inicio = time.monotonic()
        with arquitetura_do_processo():
            from neonize.client import NewClient
        log.info("biblioteca do WhatsApp carregada em %.1f s",
                 time.monotonic() - inicio)
        self._ligar_log_detalhado()
        caminho = caminho_sessao(self.pasta_sessoes, self.conta.id)
        tipos_de_arquivo.consertar_caminho_do_magic()
        return NewClient(dsn_da_sessao(caminho),
                         props=props_do_aparelho(self.historico))

    def _contatos(self):
        """O cadastro de contatos do cliente. Antes de a DLL registrar o
        cliente (o primeiro evento prova que registrou), ler o cadastro
        derruba o programa inteiro com um "nil pointer" em Go: aqui vira um
        erro comum, com a pilha no log, e quem chama usa o que tem."""
        if not self._go_pronto.is_set():
            if not getattr(self, "_avisou_contatos_cedo", False):
                self._avisou_contatos_cedo = True
                log.warning("leitura de contatos antes de a DLL registrar o "
                            "cliente (evitada):\n%s",
                            "".join(traceback.format_stack(limit=12)))
            raise RuntimeError("o cliente ainda não conectou")
        return self.cliente.contact

    def _vivo(self, funcao):
        """Aviso do WhatsApp que, ao chegar, prova que a DLL ja tem o cliente."""
        @functools.wraps(funcao)
        def interna(*args, **kwargs):
            self._go_pronto.set()
            return funcao(*args, **kwargs)
        return interna

    @staticmethod
    def _ligar_log_detalhado():
        """Com a opcao ligada, o lado em Go grava cada pacote trocado com o
        WhatsApp no log (o nivel e lido quando o cliente conecta)."""
        try:
            from aurora_social import config
            if not config.Config().get("log_detalhado_whatsapp"):
                return
            from neonize.utils import log as log_neonize
            log_neonize.setLevel(logging.DEBUG)
            # os registros do lado em Go chegam com nomes whatsmeow.*, que
            # herdam o nivel destes
            for nome in ("whatsmeow", "Whatsmeow"):
                logging.getLogger(nome).setLevel(logging.DEBUG)
            log.info("registro técnico detalhado do WhatsApp ligado")
        except Exception:
            log.exception("não consegui ligar o registro detalhado")

    def iniciar(self):
        if self._threads:
            return
        for alvo, nome in ((self._conectar, "conexao"),
                           (self._trabalhar, "envios"),
                           (self._trabalhar_nomes, "nomes")):
            t = threading.Thread(target=alvo, daemon=True,
                                 name="whatsapp-%s-%s" % (nome, self.conta.id))
            self._threads.append(t)
            t.start()

    def _avisar(self, texto, grave=False, falar=True):
        self.barramento.publicar(ev.Aviso(self.conta.id, texto, grave, falar))

    def _estado(self, estado, detalhe=""):
        log.info("estado: %s %s", estado, detalhe)
        self.barramento.publicar(ev.EstadoConta(self.conta.id, estado,
                                                detalhe))

    def _conectar(self):
        """Mantem a conexao: se o connect() terminar sem que ninguem tenha
        pedido (queda de rede, websocket fechado), avisa e tenta de novo
        com espera crescente."""
        tentativa = 0
        while not self._parar.is_set():
            inicio = time.monotonic()
            if not self._uma_conexao():
                return          # erro de configuracao: nao adianta repetir
            if self._parar.is_set() or self._desligada \
                    or self._nao_reconectar:
                return
            if time.monotonic() - inicio > 300:
                tentativa = 0   # ficou conectada um bom tempo
            self._conectada = False
            self._avisar_sincronia_interrompida()
            espera = ESPERAS_RECONEXAO[min(tentativa,
                                           len(ESPERAS_RECONEXAO) - 1)]
            tentativa += 1
            log.warning("conexão do WhatsApp encerrada sem pedido; nova "
                        "tentativa em %ds (tentativa %d)", espera, tentativa)
            self._estado(ev.DESCONECTADA, "reconectando")
            if self._parar.wait(espera):
                return

    def _avisar_sincronia_interrompida(self):
        """Se o historico estava chegando, diz em quantos por cento parou."""
        pct = self._progresso_historico
        if 0 < pct < 100:
            self._progresso_historico = 0
            self.barramento.publicar(ev.ProgressoSincronia(
                self.conta.id, pct, interrompida=True))

    def _uma_conexao(self, _repeticao=0):
        """Cria o cliente e conecta (bloqueia ate a conexao acabar).
        Devolve False se houve erro que nao adianta repetir."""
        try:
            nev = eventos_do_neonize()
            # O neonize poe <bot biz_bot="1"/> em toda mensagem de conversa
            # privada, e o destinatario ve o selo "IA" com botoes de avaliacao
            os.environ["NEONIZE_BOT_TAG"] = "off"
            log.info("selo de IA nas mensagens enviadas: desligado "
                     "(NEONIZE_BOT_TAG=%s)", os.environ["NEONIZE_BOT_TAG"])
            self._go_pronto.clear()
            self.cliente = self.fabrica_cliente()
            self._preparar_chamadas()
            registros = {
                "ConnectedEv": self._ao_conectar,
                "PairStatusEv": self._ao_parear,
                "LoggedOutEv": self._ao_sair,
                "DisconnectedEv": self._ao_desconectar,
                "MessageEv": self._ao_receber,
                "UndecryptableMessageEv": self._ao_indecifravel,
                "MessageDeleteForMeEv": self._ao_apagar_mensagem,
                "MessageStarEv": self._ao_favoritar_mensagem,
                "GroupInfoEv": self._ao_grupo_mudou,
                "JoinedGroupEv": self._ao_entrou_no_grupo,
                "ReceiptEv": self._ao_recibo,
                "CallOfferEv": self._ao_chamada,
                "CallAcceptEv": self._ao_chamada_atendida,
                "CallTerminateEv": self._ao_chamada_encerrada,
                "PresenceEv": self._ao_presenca,
                "ChatPresenceEv": self._ao_digitando,
                "HistorySyncEv": self._ao_historico,
                "TemporaryBanEv": self._ao_banimento,
                "StreamReplacedEv": self._ao_substituida,
                "ConnectFailureEv": self._ao_falha_conexao,
                "ClientOutdatedEv": self._ao_desatualizado,
                "OfflineSyncPreviewEv": self._ao_previa_sincronia,
                "OfflineSyncCompletedEv": self._ao_fim_sincronia,
            }
            for nome, funcao in registros.items():
                classe = getattr(nev, nome, None)
                if classe is None:
                    log.warning("evento %s não existe nesta versão", nome)
                    continue
                self.cliente.event(classe)(self._vivo(funcao))
            # avisos de estado do celular (arquivar, trancar): so as versoes
            # novas do neonize os repassam; nas antigas vale a conferencia
            # periodica das arquivadas
            for nome, funcao in (("ChatArchiveEv", self._ao_arquivar),
                                 ("ChatLockEv", self._ao_trancar),
                                 ("ChatPinEv", self._ao_fixar),
                                 ("ChatMuteEv", self._ao_silenciar),
                                 ("ChatDeleteEv", self._ao_apagar_conversa),
                                 ("ChatClearEv", self._ao_limpar_conversa),
                                 ("AppStateMutationEv",
                                  self._ao_mutacao_de_estado),
                                 ("ScheduledMessageRevealEv",
                                  self._ao_agendada_revelada),
                                 ("ChatMarkAsReadEv", self._ao_marcar_lida)):
                classe = getattr(nev, nome, None)
                if classe is not None:
                    self.cliente.event(classe)(self._vivo(funcao))
                    log.info("aviso %s ligado", nome)
            self.cliente.event.qr(self._vivo(self._ao_qr))
            if self._ouvinte is None:
                self._ouvir_falhas_do_pareamento()
            if self._ouvinte_quedas is None:
                self._ouvir_quedas()
            self._estado(ev.CONECTANDO)
            self._inicio = time.perf_counter()
            self.cliente.connect()   # bloqueia ate parar()
            log.info("connect() retornou")
            return True
        except Exception as e:
            # conflito de importacao entre threads: passa sozinho, entao tenta
            # de novo em silencio antes de incomodar quem usa
            if "deadlock" in type(e).__name__.lower() and _repeticao < 3 \
                    and not self._parar.is_set():
                log.warning("conflito de importação ao conectar; tentando de "
                            "novo (%d)", _repeticao + 1)
                time.sleep(0.5)
                return self._uma_conexao(_repeticao + 1)
            if not self._parar.is_set():
                log.exception("erro na conexão do WhatsApp")
                self._estado(ev.ERRO, "falha na conexão")
                self._avisar("Erro na conexão do WhatsApp. Os detalhes estão "
                             "no log.", True)
            return False

    def _trabalhar(self):
        while not self._parar.is_set():
            try:
                tarefa = self._fila.get(timeout=0.5)
            except queue.Empty:
                if self._conectada and time.time() - \
                        self._ultima_conferencia >= INTERVALO_ARQUIVADAS:
                    try:
                        self._conferir_arquivadas()
                    except Exception:
                        log.exception("erro ao conferir as arquivadas")
                continue
            try:
                tarefa()
            except Exception:
                log.exception("erro numa tarefa do WhatsApp")

    def _trabalhar_nomes(self):
        """Busca o nome dos grupos sem nome, um de cada vez. Abrir a conta
        com dezenas deles de uma vez fazia o WhatsApp responder 429
        (rate-overlimit) e os nomes ficavam sem busca."""
        while not self._parar.is_set():
            try:
                cid, chat, tentativa = self._fila_nomes.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._ler_nome_grupo(cid, chat)
            except Exception as e:
                limite = "429" in str(e) or "rate-overlimit" in str(e)
                if limite and tentativa + 1 < TENTATIVAS_NOME_GRUPO:
                    espera = ESPERA_LIMITE * (tentativa + 1)
                    log.info("nome de grupo: o WhatsApp limitou os pedidos; "
                             "espero %d s e tento de novo", espera)
                    self._parar.wait(espera)
                    self._fila_nomes.put((cid, chat, tentativa + 1))
                else:
                    log.warning("não consegui o nome de um grupo: %s", e)
            self._parar.wait(PASSO_NOMES_GRUPO)

    def parar(self):
        self._parar.set()
        self._cancelar_prazo_do_qr()
        if self._voz is not None:
            self._voz.parar()
        if self._ouvinte is not None:
            logging.getLogger("whatsmeow.Client").removeHandler(
                self._ouvinte)
            self._ouvinte = None
        if self._ouvinte_quedas is not None:
            logging.getLogger("whatsmeow.Client").removeHandler(
                self._ouvinte_quedas)
            self._ouvinte_quedas = None
        if self.cliente is not None:
            # so o stop() encerra o connect(), que roda numa thread do
            # neonize que nao e "daemon" e seguraria o fechamento do app
            try:
                self.cliente.stop()
            except Exception:
                log.exception("erro ao parar o cliente")
        for t in self._threads:
            t.join(timeout=6)

    # ---------------------------------------------------------- pareamento
    def _ouvir_quedas(self):
        """Guarda os avisos do whatsmeow que explicam uma queda da conexao
        (chegam um instante antes do evento de desconectada), para o registro
        dizer a causa provavel."""
        provedor = self

        class Ouvinte(logging.Handler):
            def emit(self, registro):
                sinal = sinal_de_queda(registro.getMessage())
                if sinal:
                    agora = time.monotonic()
                    lista = [x for x in provedor._sinais_de_queda
                             if agora - x[0] < 30]
                    lista.append((agora, sinal))
                    provedor._sinais_de_queda = lista
        self._ouvinte_quedas = Ouvinte(logging.WARNING)
        logging.getLogger("whatsmeow.Client").addHandler(self._ouvinte_quedas)

    def _ouvir_falhas_do_pareamento(self):
        """O whatsmeow so conta no registro que o pareamento falhou; este
        ouvinte transforma esses dois avisos num evento, para a janela
        recomecar a conexao (o QR e o codigo antigos deixam de valer)."""
        provedor = self

        class Ouvinte(logging.Handler):
            def emit(self, registro):
                texto = registro.getMessage()
                colecao = colecao_fora_de_sincronia(texto)
                if colecao:
                    provedor._reparar_em_segundo_plano(colecao)
                    return
                if not provedor._pareando:
                    return
                if "Failed to handle code pair notification" in texto:
                    metodo = "codigo"
                elif "Failed to pair device" in texto:
                    metodo = "qr"
                else:
                    return
                log.warning("pareamento recusado (%s)", metodo)
                provedor.barramento.publicar(
                    ev.PareamentoFalhou(provedor.conta.id, metodo))
        self._ouvinte = Ouvinte(logging.ERROR)
        logging.getLogger("whatsmeow.Client").addHandler(self._ouvinte)

    def _ao_qr(self, cliente, dados):
        if self._desligada:
            return   # so pareia de novo quando a pessoa pedir
        self._pareando = True
        codigo = dados.decode() if isinstance(dados, bytes) else str(dados)
        log.info("QR Code de pareamento recebido")
        self._qrs_vistos += 1
        self._armar_prazo_do_qr()
        self.barramento.publicar(ev.QrPareamento(self.conta.id, codigo))

    def _armar_prazo_do_qr(self):
        """O WhatsApp troca o QR a cada 20 s (o primeiro vale 60 s) e, depois
        do sexto, fecha a conexao sem avisar. Se o QR seguinte nao vier, o
        pareamento venceu: a janela refaz a conexao e traz um QR novo."""
        self._cancelar_prazo_do_qr()
        espera = (PRAZO_DO_PRIMEIRO_QR if self._qrs_vistos <= 1
                  else PRAZO_DO_QR) + MARGEM_DO_QR
        relogio = threading.Timer(espera, self._qr_venceu)
        relogio.daemon = True
        self._prazo_do_qr = relogio
        relogio.start()

    def _cancelar_prazo_do_qr(self):
        relogio, self._prazo_do_qr = self._prazo_do_qr, None
        if relogio is not None:
            relogio.cancel()

    def _qr_venceu(self):
        if self._parar.is_set() or self._desligada or not self._pareando                 or getattr(self, "_conectada", False):
            return
        log.info("o QR Code venceu (o WhatsApp não mandou outro); pedindo "
                 "para refazer")
        self.barramento.publicar(ev.PareamentoFalhou(self.conta.id,
                                                     "qr_expirou"))

    def pedir_codigo_pareamento(self, telefone):
        """Gera o codigo de 8 caracteres para o numero (so digitos, com o
        codigo do pais) -> CodigoPareamento."""
        self._fila.put(lambda: self._gerar_codigo(telefone))

    def _gerar_codigo(self, telefone):
        from neonize.utils.enum import ClientName, ClientType
        digitos = "".join(c for c in telefone if c.isdigit())
        self._pareando = True
        ultimo = None
        for tentativa in range(1, 6):
            if self._parar.is_set():
                return
            try:
                codigo = self.cliente.PairPhone(
                    digitos, True, ClientName.WINDOWS, ClientType.EDGE)
                log.info("código de pareamento gerado (tentativa %d) para "
                         "%s", tentativa, config.mascarar_telefone(
                             "+" + digitos))
                self.barramento.publicar(ev.CodigoPareamento(
                    self.conta.id, codigo))
                return
            except Exception as e:
                ultimo = e
                log.warning("pareamento por código, tentativa %d: %r",
                            tentativa, e)
                if sem_conexao(e) and tentativa >= 2:
                    # a conexao fechou (o tempo do QR acabou): repetir nao
                    # adianta; a janela refaz a conexao e pede de novo
                    log.warning("pareamento por código: conexão fechada; "
                                "pedindo para refazer")
                    self.barramento.publicar(ev.PareamentoFalhou(
                        self.conta.id, "sem_conexao"))
                    return
                time.sleep(3)
        self.barramento.publicar(ev.CodigoPareamento(
            self.conta.id, erro=motivo_do_codigo(ultimo)))

    def _ao_parear(self, cliente, e):
        if e.Error:
            log.warning("pareamento falhou: %s", e.Error)
            self._avisar("O pareamento falhou. Tente de novo.", True)
        else:
            log.info("pareamento concluído")

    def _ao_conectar(self, cliente, e):
        log.info("conectado em %.2fs", time.perf_counter() - getattr(
            self, "_inicio", time.perf_counter()))
        agora = time.monotonic()
        if self._queda_desde is not None:
            log.info("queda do WhatsApp: %.1f s fora; causa provável: %s; "
                     "a conexão tinha ficado %s no ar",
                     agora - self._queda_desde, self._causa_da_queda,
                     "%d s" % self._tempo_no_ar
                     if self._tempo_no_ar is not None else "um tempo ignorado")
            self._queda_desde = None
        self._no_ar_desde = agora
        self._conectada = True
        self._pareando = False
        self._cancelar_prazo_do_qr()
        self._disponivel = False
        self._fila.put(self._limpar_status_antigos)
        # as mensagens que chegaram com o app fechado vem agora: sem avisos
        # uma a uma ate o fim da sincronia
        with self._trava:
            self._sincronizando = True
            self._recebidas_na_sincronia = 0
            self._sincronia_geracao += 1
            self._sincronia_inicio = self._sincronia_ultima = agora
            geracao = self._sincronia_geracao
        self._vigiar_sincronia(geracao)
        nome, telefone = self.conta.nome, self.conta.telefone
        try:
            eu = self.cliente.get_me()
            telefone = "+" + eu.JID.User if eu.JID.User else telefone
            nome = eu.PushName or nome or telefone
        except Exception:
            log.exception("não consegui ler os dados da conta")
        self.conta.nome, self.conta.telefone = nome, telefone
        self.barramento.publicar(ev.ContaPronta(self.conta.id, nome,
                                                telefone))
        self._estado(ev.CONECTADA)
        self._publicar_conversas()
        self._fila.put(self._unir_conversas_lid)
        self._fila.put(self._conferir_estado)
        self._iniciar_busca_periodica()

    def _conferir_estado(self):
        """Confere as colecoes do estado do aplicativo. Se uma saiu de
        sincronia ("mismatching LTHash"), as mudancas feitas no celular
        deixam de chegar e as daqui sao recusadas. Roda fora da fila, porque
        pedir a copia ao celular pode levar um minuto."""
        threading.Thread(target=self._conferir_colecoes, daemon=True,
                         name="estado-do-app").start()

    def _conferir_colecoes(self):
        for nome in COLECOES_DE_ESTADO:
            self._reparar_colecao(nome, forcar=False)

    INTERVALO_DA_BUSCA = 90         # segundos entre duas buscas do estado
    COLECOES_DA_BUSCA = ("regular_low", "regular_high")

    def _iniciar_busca_periodica(self):
        """De tempos em tempos busca no WhatsApp as mudancas de estado que o
        celular fez (arquivar, fixar, silenciar, favoritar, trancar, ler,
        apagar mensagem) e o aviso ao vivo deixou passar. Melhor chegar com
        atraso do que nao chegar. Um laco so, mesmo reconectando."""
        with self._trava:
            if self._busca_ativa:
                return
            self._busca_ativa = True

        def laco():
            try:
                while not self._parar.wait(self.INTERVALO_DA_BUSCA):
                    self._buscar_mudancas_de_estado()
            finally:
                with self._trava:
                    self._busca_ativa = False
        threading.Thread(target=laco, daemon=True,
                         name="estado-busca-periodica").start()

    def _buscar_mudancas_de_estado(self):
        """Uma rodada: fetch_app_state das colecoes das conversas e mensagens.
        As mudancas novas viram os mesmos avisos do ao vivo. Pula a colecao que
        ja esta em reparo (nao acumula pedidos ao celular)."""
        if self.cliente is None or not self._conectada:
            return
        for nome in self.COLECOES_DA_BUSCA:
            with self._trava:
                if nome in self._recuperando or nome in self._em_nova_tentativa:
                    continue
            self._reparar_colecao(nome, forcar=False)

    INTERVALO_DE_REPARO = 120       # segundos entre dois reparos da mesma colecao

    def _reparar_em_segundo_plano(self, nome):
        """O whatsmeow avisou no registro que nao leu uma mudanca do celular:
        a colecao saiu de sincronia (acontece quando outro aparelho conectado
        tambem escreve no estado). Baixa de novo, e pede a copia ao celular
        se precisar, fora da thread do registro."""
        agora = time.monotonic()
        with self._trava:
            if agora - self._ultimo_reparo.get(nome, -1e9) < \
                    self.INTERVALO_DE_REPARO:
                return
            self._ultimo_reparo[nome] = agora
        log.warning("estado %s fora de sincronia numa notificacao: "
                    "reparando", nome)
        threading.Thread(target=self._reparar_colecao, args=(nome,),
                         daemon=True, name="reparo-estado").start()

    def _reparar_colecao(self, nome, forcar=True):
        """Sincroniza a colecao. Se nao bate: baixa tudo de novo e, se ainda
        assim nao bate (acontece quando o celular reescreve registros antigos
        e o whatsmeow nao consegue conferir), pede ao celular uma copia nova
        do estado. True se terminou bem."""
        fetch = getattr(self.cliente, "fetch_app_state", None)
        if fetch is None or not self._conectada:
            return False
        try:
            fetch(nome, full_sync=forcar)
            if forcar:
                log.info("estado %s baixado de novo", nome)
            self._colecao_voltou(nome)
            return True
        except Exception as e:
            if "LTHash" not in str(e):
                log.warning("não consegui sincronizar o estado %s: %s",
                            nome, e)
                return False
            if not forcar:
                log.warning("estado %s fora de sincronia; baixando de novo",
                            nome)
                return self._reparar_colecao(nome, forcar=True)
            return self._recuperar_colecao(nome)

    def _colecao_voltou(self, nome):
        """A colecao sincronizou: libera os envios e manda o que ficou
        guardado, fora de quem chamou (pode estar com a trava de envio)."""
        with self._trava:
            self._colecoes_fora.discard(nome)
        if nome == "regular_high" and self.banco.apagar_pendentes(self.conta.id):
            threading.Thread(target=self._enviar_apagar_pendentes, daemon=True,
                             name="apagar-pendentes").start()

    PAUSA_ENTRE_EXCLUSOES = 0.25    # segundos: limpeza grande nao vira rajada

    def apagar_varias_mensagens(self, itens, avisar=True):
        for item in itens:
            self.banco.guardar_apagar_pendente(self.conta.id, *item)
        threading.Thread(target=self._enviar_apagar_pendentes,
                         args=(avisar,), daemon=True,
                         name="apagar-pendentes").start()
        return len(itens)

    def _enviar_apagar_pendentes(self, avisar=True):
        """Um envio de cada vez, e so uma rodada. Para na primeira recusa: a
        colecao saiu de sincronia de novo, e o resto fica guardado."""
        with self._trava:
            if self._enviando_pendentes:
                return
            self._enviando_pendentes = True
        try:
            self._rodada_de_pendentes(avisar)
        finally:
            with self._trava:
                self._enviando_pendentes = False

    ESPERA_NO_LIMITE = 60           # segundos, quando o WhatsApp pede calma
    VEZES_NO_LIMITE = 10            # esperas seguidas antes de deixar para depois

    def _rodada_de_pendentes(self, avisar=True):
        pendentes = self.banco.apagar_pendentes(self.conta.id)
        enviadas = 0
        esperas = [0]
        for cid, mid, minha, data, remetente in pendentes:
            if not self._apagar_com_calma(
                    (cid, mid, minha, data, remetente), esperas, enviadas,
                    len(pendentes)):
                break
            self.banco.tirar_apagar_pendente(self.conta.id, cid, mid)
            enviadas += 1
            self._parar.wait(self.PAUSA_ENTRE_EXCLUSOES)
        if pendentes:
            log.info("exclusões pendentes: %d de %d enviadas", enviadas,
                     len(pendentes))
        if enviadas and avisar:
            faltam = len(pendentes) - enviadas
            self._avisar("Mensagens apagadas no celular: %d.%s" % (
                enviadas, " Faltam %d, que saem na próxima vez que o "
                "WhatsApp aceitar." % faltam if faltam else ""))

    def _apagar_com_calma(self, item, esperas, enviadas, total):
        """Manda uma exclusao. Se o WhatsApp pedir calma ("429
        rate-overlimit"), espera e tenta de novo, ate VEZES_NO_LIMITE esperas
        na rodada (esperas: [contador]). True se foi aceita. Relato do
        Valderi (03/11/2026): a rodada parava ali e mais da metade so ia na
        abertura seguinte."""
        while not self._parar.is_set():
            self._no_limite = False
            if self._apagar_para_mim(*item) is True:
                return True
            if not self._no_limite or esperas[0] >= self.VEZES_NO_LIMITE:
                return False
            esperas[0] += 1
            log.info("exclusões: espero %d s para continuar (%d de %d "
                     "enviadas)", self.ESPERA_NO_LIMITE, enviadas, total)
            self._parar.wait(self.ESPERA_NO_LIMITE)
        return False

    ESPERA_DA_RECUPERACAO = 90      # segundos, no total
    PASSO_DA_RECUPERACAO = 5        # segundos entre as conferencias

    ESPERA_ENTRE_TENTATIVAS = 180   # segundos entre uma nova tentativa e outra
    TENTATIVAS_DE_NOVO = 20         # cerca de uma hora

    def _tentar_de_novo(self, nome):
        """O celular nao mandou a copia do estado (o iPhone so manda com o
        WhatsApp aberto na tela): de tempos em tempos confere se a colecao ja
        voltou e, se nao, pede a copia outra vez. Um laco so por colecao."""
        with self._trava:
            if nome in self._em_nova_tentativa:
                return
            self._em_nova_tentativa.add(nome)

        def laco():
            try:
                for n in range(1, self.TENTATIVAS_DE_NOVO + 1):
                    if self._parar.wait(self.ESPERA_ENTRE_TENTATIVAS):
                        return
                    if not self._conectada or self.cliente is None:
                        continue
                    try:
                        self.cliente.fetch_app_state(nome)
                        log.info("estado %s voltou a sincronizar "
                                 "(tentativa %d)", nome, n)
                        self._colecao_voltou(nome)
                        return
                    except Exception as e:
                        if "LTHash" not in str(e):
                            log.warning("estado %s: %s", nome, e)
                            self._colecoes_fora.discard(nome)
                            return
                    # ainda fora de sincronia: pede a copia de novo, agora que
                    # o WhatsApp do celular pode estar aberto
                    if self._recuperar_colecao(nome, reagendar=False):
                        return
                log.warning("desisti de recuperar o estado %s depois de %d "
                            "tentativas; o próximo envio tenta de novo",
                            nome, self.TENTATIVAS_DE_NOVO)
                self._colecoes_fora.discard(nome)
            finally:
                with self._trava:
                    self._em_nova_tentativa.discard(nome)
        threading.Thread(target=laco, daemon=True,
                         name="estado-nova-tentativa").start()

    def _recuperar_colecao(self, nome, reagendar=True):
        """Pede ao celular a copia do estado e espera ela chegar. O iPhone so
        responde com o WhatsApp aberto, entao, se nao vier, a pessoa e
        avisada (uma vez) e o Aurora Social tenta de novo de tempos em tempos."""
        with self._trava:
            if nome in self._recuperando:
                return False
            self._recuperando.add(nome)
        try:
            log.warning("estado %s: pedindo ao celular uma copia nova", nome)
            try:
                self.cliente.request_app_state_recovery(nome)
            except Exception as e:
                log.warning("não consegui pedir a cópia do estado: %s", e)
                self._colecoes_fora.discard(nome)
                return False
            fim = time.time() + self.ESPERA_DA_RECUPERACAO
            while time.time() < fim:
                if self._parar.wait(self.PASSO_DA_RECUPERACAO):
                    return False
                try:
                    self.cliente.fetch_app_state(nome)
                    log.info("estado %s recuperado com a cópia do celular",
                             nome)
                    self._colecao_voltou(nome)
                    return True
                except Exception as e:
                    if "LTHash" not in str(e):
                        log.warning("estado %s: %s", nome, e)
                        self._colecoes_fora.discard(nome)
                        return False
            log.warning("o celular não respondeu ao pedido do estado %s",
                        nome)
            self._colecoes_fora.add(nome)
            if reagendar:
                self._avisar(
                    "Para as mudanças do celular (favoritar, apagar, "
                    "silenciar, arquivar) voltarem a chegar, abra o WhatsApp "
                    "no celular e deixe-o aberto por um minuto; o Aurora Social "
                    "tenta de novo a cada poucos minutos.", False,
                    falar=bool(config.Config().get(
                        "falar_aviso_estado_celular")))
                self._tentar_de_novo(nome)
            return False
        finally:
            with self._trava:
                self._recuperando.discard(nome)

    def _ao_previa_sincronia(self, cliente, e):
        """O WhatsApp diz, antes de entregar, quantos itens estao na fila
        deste aparelho (o que chegou com o programa fechado). Fica no log
        para comparar com o que de fato chegou."""
        try:
            self._fila_anunciada = int(e.Message)
            log.info("fila do WhatsApp para este aparelho: %d itens (%d "
                     "mensagens, %d avisos, %d recibos, %d mudanças do "
                     "estado)", e.Total, e.Message, e.Notifications,
                     e.Receipts, e.AppDataChanges)
        except Exception:
            log.exception("erro ao ler o aviso da fila offline")

    def _vigiar_sincronia(self, geracao):
        """Sem o aviso de fim do WhatsApp, a sincronia acaba quando passam
        TEMPO_MAX_SINCRONIA s sem chegar mensagem (e no maximo em
        TETO_SINCRONIA s). Antes era um prazo fixo: com a fila grande ele
        vencia no meio e o resto chegava tocando um som por mensagem."""
        def conferir():
            with self._trava:
                if geracao != self._sincronia_geracao or \
                        not self._sincronizando:
                    return
                agora = time.monotonic()
                # Chegando mensagem acumulada, so o aviso de fim encerra o
                # silencio (o resto e rede de seguranca contra aviso perdido)
                espera = (TEMPO_OCIOSO_COM_FILA
                          if self._recebidas_na_sincronia
                          else TEMPO_MAX_SINCRONIA)
                acabou = (agora - self._sincronia_ultima >= espera
                          or agora - self._sincronia_inicio >= TETO_SINCRONIA)
            if acabou:
                self._ao_fim_sincronia(None, None)
            else:
                self._vigiar_sincronia(geracao)
        relogio = threading.Timer(5, conferir)
        relogio.daemon = True
        relogio.start()

    def _ao_fim_sincronia(self, cliente, e):
        with self._trava:
            if not self._sincronizando:
                return
            self._sincronizando = False
            self._fila_entregue = True
            quantas = self._recebidas_na_sincronia
        log.info("sincronia inicial concluída (%d mensagens recebidas; o "
                 "WhatsApp anunciou %s e contou %s)", quantas,
                 self._fila_anunciada if self._fila_anunciada is not None
                 else "nada", getattr(e, "Count", "?"))
        self._fila_anunciada = None
        self.barramento.publicar(ev.SincronizacaoConcluida(self.conta.id,
                                                           quantas))
        # grupos renomeados com o app fechado: o WhatsApp so avisa na hora
        self._fila.put(self._atualizar_nomes_de_grupos)
        self._agendar_varreduras_automaticas()
        self._fila.put(self._enviar_apagar_pendentes)

    def _ao_sair(self, cliente, e):
        self._conectada = False
        self._desligada = True
        log.warning("sessão encerrada pelo WhatsApp (motivo %s)", e.Reason)
        self._estado(ev.PRECISA_LOGIN, DESCONECTADA_PELO_CELULAR)

    def _ao_desconectar(self, cliente, e):
        if self._parar.is_set():
            return
        self._conectada = False
        self._fila_entregue = False
        if self._queda_desde is None:
            self._queda_desde = time.monotonic()
            self._causa_da_queda = causa_da_queda(
                {x[1] for x in self._sinais_de_queda
                 if self._queda_desde - x[0] < 15})
            self._tempo_no_ar = (self._queda_desde - self._no_ar_desde
                                 if self._no_ar_desde else None)
            uso.contar("causas_de_queda", self._causa_da_queda)
        self._avisar_sincronia_interrompida()
        self._estado(ev.DESCONECTADA, "reconectando")

    def _ao_banimento(self, cliente, e):
        log.warning("banimento temporário: %s", e)
        self._avisar("O WhatsApp bloqueou esta conta temporariamente.", True)

    def _ao_substituida(self, cliente, e):
        log.warning("sessão substituída por outro aparelho")
        self._nao_reconectar = True
        self._estado(ev.ERRO, "aberta em outro lugar")
        self._avisar("Esta sessão do WhatsApp foi aberta em outro lugar.",
                     True)

    def _ao_falha_conexao(self, cliente, e):
        log.warning("falha de conexão: %s", e)

    def _ao_desatualizado(self, cliente, e):
        log.warning("cliente desatualizado")
        self._avisar("O WhatsApp diz que esta versão do componente de "
                     "conexão está desatualizada.", True)

    # ----------------------------------------------------------- conversas
    def _publicar_conversas(self):
        with self._trava:
            # canais: _conversa() ja marca somente leitura ao criar (seguro
            # por padrao) e _buscar_nome_canal corrige se a conta administra
            lista = sorted(self._conversas.values(), key=lambda c: -c.data)
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id,
                                                         lista))

    def atualizar_conversas(self):
        self._publicar_conversas()
        self._fila.put(self._conferir_arquivadas)
        self._fila.put(self._atualizar_nomes_de_grupos)

    def atualizar_conversas_avisando(self, ao_terminar):
        self.atualizar_conversas()
        # a fila anda em ordem: isto roda depois das duas conferencias
        self._fila.put(lambda: ao_terminar(True))

    def _ajustes_no_celular(self, conversa_id):
        """Arquivada, fixada e silenciada como o celular deixou a conversa
        (armazem local do whatsmeow, que os avisos do celular mantem em
        dia); None se o armazem nao conhece a conversa."""
        usuario, servidor = jid_de_texto(conversa_id)
        jid = _jid_obj(usuario, servidor)
        candidatos = [jid]
        if servidor == "s.whatsapp.net":
            lid = self._lid_do_pn(jid)      # o armazem pode guardar sob o LID
            if lid is not None and lid.User:
                # o celular grava sob o LID; um registro antigo sob o numero
                # dizia "nao arquivada" e desfazia o que o celular acabou de
                # arquivar. O LID vale primeiro
                candidatos.insert(0, lid)
        for alvo in candidatos:
            try:
                dados = self.cliente.chat_settings.get_chat_settings(alvo)
            except Exception:
                continue
            if dados.Found:
                return dados
        return None

    PODE_TEMPORARIAS = True

    def definir_temporaria(self, conversa_id, segundos):
        self._fila.put(lambda: self._definir_temporaria(conversa_id,
                                                        int(segundos or 0)))

    def _definir_temporaria(self, conversa_id, segundos):
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            jid = self._jid(conversa_id)
            dados = jid.SerializeToString()
            # o neonize converte o prazo de um jeito que nao serve (o Go o
            # le em nanossegundos e a hora da mudanca em milissegundos);
            # chama a DLL direto
            erro = self.cliente._NewClient__client.SetDisappearingTimer(
                self.cliente.uuid, dados, len(dados),
                segundos * 1_000_000_000, int(time.time() * 1000))
            erro = erro.decode() if isinstance(erro, bytes) else (erro or "")
            if erro:
                raise RuntimeError(erro)
        except Exception as e:
            log.warning("mensagens temporárias: falhou: %s: %s",
                        type(e).__name__, str(e)[:200])
            self._avisar("Não consegui mudar as mensagens temporárias: %s" % (
                "sem conexão" if isinstance(e, ConnectionError)
                else str(e)[:120] or type(e).__name__), True)
            return
        self._temporaria_mudou(conversa_id, segundos, True)

    def _temporaria_mudou(self, conversa_id, segundos, minha):
        """O prazo das mensagens temporarias da conversa mudou (aqui ou em
        outro aparelho)."""
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None or conv.temporaria_s == segundos:
                return
            conv.temporaria_s = segundos
        log.info("mensagens temporárias de uma conversa: %s",
                 m.texto_periodo(segundos, "whatsapp"))
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()
        self._avisar("%s as mensagens temporárias de %s%s." % (
            "Você mudou" if minha else "Mudaram", conv.nome,
            ": " + m.texto_periodo(segundos, "whatsapp") if segundos else
            ": desligadas"))

    def _marcar_conversa(self, evento, campo, valor):
        """Poe uma marca (arquivada, trancada) numa conversa que o celular
        acabou de mudar; so conversas que o Aurora Social ja conhece."""
        cid = self._id_da_conversa(evento.JID)
        with self._trava:
            conv = self._conversas.get(cid)
            if conv is None or getattr(conv, campo) == valor:
                return False
            setattr(conv, campo, valor)
        log.info("conversa %s no celular: %s=%s", "mudou", campo, valor)
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()
        return True

    def _ao_arquivar(self, cliente, evento):
        try:
            valor = bool(evento.Action.archived)
            with self._trava:
                self._arquivada_vista[self._id_da_conversa(evento.JID)] = valor
            self._marcar_conversa(evento, "arquivada", valor)
        except Exception:
            log.exception("erro ao tratar o aviso de arquivar")

    def _ao_fixar(self, cliente, evento):
        try:
            self._marcar_conversa(evento, "fixada",
                                  bool(evento.Action.pinned))
        except Exception:
            log.exception("erro ao tratar o aviso de fixar")

    def _ao_silenciar(self, cliente, evento):
        try:
            a = evento.Action
            if not a.muted:
                ate = 0.0
            elif a.HasField("muteEndTimestamp"):
                ate = fim_do_silencio(a.muteEndTimestamp, ms=True)
            else:
                ate = -1.0
            self._marcar_conversa(evento, "silenciada_ate", ate)
        except Exception:
            log.exception("erro ao tratar o aviso de silenciar")

    def _ao_marcar_lida(self, cliente, evento):
        """Conversa lida no celular (ou em outro aparelho), inclusive o que o
        celular fez com o Aurora Social fechado e chega na sincronia ao conectar:
        zera as nao lidas, a menos que ja haja mensagem mais nova que a
        marca."""
        try:
            a = evento.Action
            if not a.read:
                return
            cid = self._id_da_conversa(evento.JID)
            ate = segundos(a.messageRange.lastMessageTimestamp)                 if a.HasField("messageRange") else 0
            with self._trava:
                self._nao_lidas.pop(cid, None)
                conv = self._conversas.get(cid)
                if conv is None or conv.nao_lidas == 0:
                    return
                if ate and conv.data > ate + 5:
                    log.info("conversa marcada como lida no celular, mas há "
                             "mensagem mais nova: mantida como não lida")
                    return
                conv.nao_lidas = 0
            log.info("conversa marcada como lida no celular")
            self.banco.atualizar_conversa(self.conta.id, cid, nao_lidas=0)
            self._publicar_conversas()
        except Exception:
            log.exception("erro ao tratar o aviso de conversa lida")

    def _ao_trancar(self, cliente, evento):
        try:
            self._marcar_conversa(evento, "trancada",
                                  bool(evento.Action.locked))
        except Exception:
            log.exception("erro ao tratar o aviso de trancar")

    def _mandar_estado(self, patch):
        """Um envio por vez. Recusado por conflito, baixa a colecao e tenta
        mais uma vez. Se ela nao confere, pede a copia ao celular em segundo
        plano e levanta ColecaoFora; enquanto isso nem tenta."""
        nome = COLECAO_DO_TIPO.get(int(patch.Type), "regular_high")
        with self._trava_envio_estado:
            if nome in self._colecoes_fora:
                raise ColecaoFora(nome)
            try:
                self.cliente.send_app_state(patch)
                return
            except Exception as e:
                if "LTHash" not in str(e) and "409" not in str(e):
                    raise
            try:
                self.cliente.fetch_app_state(nome, full_sync=True)
                self.cliente.send_app_state(patch)
                return
            except Exception as e:
                if "LTHash" not in str(e) and "409" not in str(e):
                    raise
            self._colecoes_fora.add(nome)
        threading.Thread(target=self._recuperar_colecao, args=(nome,),
                         daemon=True, name="recuperar-estado").start()
        raise ColecaoFora(nome)

    def _enviar_estado(self, indice, versao, tipo, valor, conversa_id,
                       extra=(), tambem_lid=False):
        """Manda um aviso de estado (fixar, silenciar...) ao WhatsApp, como
        o celular faz para os outros aparelhos. True se foi aceito."""
        if self.cliente is None or not self._conectada or \
                "@" not in (conversa_id or ""):
            return False
        try:
            from neonize.proto.Neonize_pb2 import MutationInfo, PatchInfo
            usuario, servidor = jid_de_texto(conversa_id)
            enderecos = ["%s@%s" % (usuario, servidor)]
            if tambem_lid and servidor == "s.whatsapp.net":
                # o iPhone guarda conversa individual sob o endereco LID:
                # avisar so o numero fixa, mas nao desafixa. Vai o aviso
                # nos dois enderecos
                lid = self._lid_do_pn(_jid_obj(usuario, servidor))
                if lid is not None and lid.User:
                    enderecos.append("%s@%s" % (lid.User, lid.Server))
            patch = PatchInfo(
                Timestamp=time.time_ns(), Type=tipo,
                Mutations=[MutationInfo(
                    Index=[indice, alvo, *extra],
                    Version=versao, Value=valor) for alvo in enderecos])
            self._mandar_estado(patch)
            log.info("aviso de estado %s enviado e aceito pelo servidor "
                     "(coleção %s, endereço @%s, valor %s)", indice,
                     COLECAO_DO_TIPO.get(int(tipo), "?"), servidor,
                     " ".join(str(valor).split())[:80])
            if len(enderecos) > 1:
                log.info("aviso %s também no endereço @%s", indice,
                         enderecos[1].split("@")[1])
            return True
        except ColecaoFora as e:
            log.warning("aviso %s não enviado: estado %s fora de sincronia",
                        indice, e)
            return False
        except Exception as e:
            if limite_de_pedidos(e):
                # o aviso costuma ter ido; o que o WhatsApp barrou foi a
                # leitura logo depois. Quem manda varios espera e continua
                self._no_limite = True
                log.warning("aviso %s: o WhatsApp pediu para esperar (%s)",
                            indice, e)
                return False
            log.exception("não consegui avisar o WhatsApp (%s)", indice)
            return False

    def fixar_conversa(self, conversa_id, fixar):
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            PinAction, SyncActionValue)
        return self._enviar_estado(
            "pin_v1", 5, PatchInfo.REGULAR_LOW,
            SyncActionValue(pinAction=PinAction(pinned=bool(fixar))),
            conversa_id, tambem_lid=True)

    def trancar_conversa(self, conversa_id, trancar):
        """Tranca (ou destranca) a conversa no celular: aviso de estado
        `lock` (LockChatAction), regular_low, versao 5, como o Baileys.
        Sem teste no iPhone ate o responsavel conferir."""
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            LockChatAction, SyncActionValue)
        return self._enviar_estado(
            "lock", 5, PatchInfo.REGULAR_LOW,
            SyncActionValue(lockChatAction=LockChatAction(
                locked=bool(trancar))),
            conversa_id, tambem_lid=True)

    def arquivar_conversa(self, conversa_id, arquivar):
        """Arquiva (ou desarquiva) a conversa no celular: o aviso de estado
        `archive`, o mesmo que o celular manda aos outros aparelhos."""
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            ArchiveChatAction, SyncActionMessageRange, SyncActionValue)
        with self._trava:
            conv = self._conversas.get(conversa_id)
            ultima = int(conv.data) if conv is not None and conv.data else                 int(time.time())
            estava_fixada = bool(conv is not None and conv.fixada)
        ok = self._enviar_estado(
            "archive", 3, PatchInfo.REGULAR_LOW,
            SyncActionValue(archiveChatAction=ArchiveChatAction(
                archived=bool(arquivar),
                messageRange=SyncActionMessageRange(
                    lastMessageTimestamp=ultima))),
            conversa_id, tambem_lid=True)
        if ok and arquivar and estava_fixada:
            # arquivar desafixa no WhatsApp (o whatsmeow manda os dois
            # avisos juntos); sem isto o celular e o Aurora Social divergem
            self.fixar_conversa(conversa_id, False)
            with self._trava:
                conv.fixada = False
            self.banco.salvar_conversas([conv])
        return ok

    def silenciar_conversa(self, conversa_id, silenciar, segundos=0):
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            MuteAction, SyncActionValue)
        acao = MuteAction(muted=bool(silenciar))
        if silenciar:
            acao.muteEndTimestamp = int((time.time() + segundos) * 1000) \
                if segundos else -1
        return self._enviar_estado(
            "mute", 2, PatchInfo.REGULAR_HIGH,
            SyncActionValue(muteAction=acao), conversa_id,
            tambem_lid=True)

    APAGA_NA_CONTA = True

    def apagar_conversa(self, conversa_id, ultima=None):
        """Apaga a conversa no celular, com as midias: manda o aviso de estado
        `deleteChat` (o mesmo que o celular manda aos outros aparelhos). Devolve True
        se o WhatsApp aceitou."""
        if self._mudar_conversa_inteira(conversa_id, ultima, "deleteChat"):
            with self._trava:
                self._conversas.pop(conversa_id, None)
            log.info("conversa apagada no celular a pedido do Aurora Social")
            return True
        return False

    LIMPA_MANTENDO_FAVORITAS = True

    def limpar_conversa(self, conversa_id, ultima=None,
                        manter_favoritas=False):
        """Apaga as mensagens no celular e a conversa fica: `clearChat`.
        Formato tirado do Baileys; com `manter_favoritas` o celular deixa as
        favoritas. True se o WhatsApp aceitou."""
        ok = self._mudar_conversa_inteira(conversa_id, ultima, "clearChat",
                                          manter_favoritas)
        if ok:
            log.info("conversa limpa no celular a pedido do Aurora Social")
        return ok

    def _mudar_conversa_inteira(self, conversa_id, ultima, indice,
                                manter_favoritas=False):
        if self.cliente is None or not self._conectada or \
                "@" not in (conversa_id or ""):
            return False
        try:
            from neonize.proto.Neonize_pb2 import MutationInfo, PatchInfo
            from neonize.proto.waCommon.WACommon_pb2 import MessageKey
            from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
                ClearChatAction, DeleteChatAction, SyncActionMessage,
                SyncActionMessageRange, SyncActionValue)
            usuario, servidor = jid_de_texto(conversa_id)
            jid = "%s@%s" % (usuario, servidor)
            agora = int(time.time())
            quando = int(ultima.data) if ultima is not None and \
                ultima.data else agora
            # limite da faixa = agora, para cobrir ate a ultima mensagem (com
            # o horario dela a conversa continuava no celular, com ela)
            faixa = SyncActionMessageRange(
                lastMessageTimestamp=max(agora, quando))
            if ultima is not None and not ultima.id.startswith("local-"):
                chave = MessageKey(remoteJID=jid, fromMe=bool(ultima.minha),
                                   ID=ultima.id)
                if servidor == "g.us" and not ultima.minha and \
                        ultima.remetente:
                    chave.participant = ultima.remetente
                faixa.messages.append(SyncActionMessage(
                    key=chave, timestamp=quando))
            if indice == "clearChat":
                # o "1" apaga tambem as favoritas ("0" as mantem); o ultimo,
                # as midias nao
                pedido = ["clearChat", jid, "0" if manter_favoritas else "1",
                          "0"]
                valor = SyncActionValue(clearChatAction=ClearChatAction(
                    messageRange=faixa))
            else:
                pedido = ["deleteChat", jid, "1"]
                valor = SyncActionValue(deleteChatAction=DeleteChatAction(
                    messageRange=faixa))
            lancamentos = [MutationInfo(Index=pedido, Version=6, Value=valor)]
            if servidor == "s.whatsapp.net":
                # o iPhone guarda a conversa individual sob o LID: vai o
                # aviso nos dois enderecos
                lid = self._lid_do_pn(_jid_obj(usuario, servidor))
                if lid is not None and lid.User:
                    outro = list(pedido)
                    outro[1] = "%s@%s" % (lid.User, lid.Server)
                    lancamentos.append(
                        MutationInfo(Index=outro, Version=6, Value=valor))
            patch = PatchInfo(
                Timestamp=time.time_ns(), Type=PatchInfo.REGULAR_HIGH,
                Mutations=lancamentos)
            self._mandar_estado(patch)
            return True
        except ColecaoFora as e:
            log.warning("%s não enviado: estado %s fora de sincronia", indice,
                        e)
            return False
        except Exception:
            log.exception("não consegui mudar a conversa no celular (%s)",
                          indice)
            return False

    # ----------------------------------------- detalhes da conversa
    def _eu(self, info):
        """O participante do grupo que e esta conta, ou None."""
        eu = self.cliente.get_me()
        meus = {eu.JID.User, eu.LID.User} - {""}
        for p in info.Participants:
            if meus & {p.JID.User, p.LID.User, p.PhoneNumber.User}:
                return p
        return None

    def _id_da_pessoa(self, p):
        """O id da conversa particular com o participante (o telefone, e nao
        o endereco LID, quando o WhatsApp informa)."""
        return jid_texto(p.PhoneNumber) if p.PhoneNumber.User else \
            jid_texto(self._numero_do_jid(p.JID))

    def dados_do_contato(self, conversa_id):
        dados = {}
        if self.cliente is None or not self._conectada or \
                "@" not in conversa_id:
            return dados
        usuario, servidor = jid_de_texto(conversa_id)
        jid = self._numero_do_jid(_jid_obj(usuario, servidor))
        if jid.Server == "s.whatsapp.net" and jid.User:
            dados["telefone"] = "+" + jid.User
        try:
            apelido = self._apelidos.get(jid_texto(jid), "")
            info = self._contatos().get_contact(jid)
            apelido = info.PushName or apelido
            if apelido and not parece_codigo(apelido):
                dados["nome_no_perfil"] = apelido
        except Exception:
            pass
        try:
            achou = False
            for u in self.cliente.get_user_info(jid):
                achou = True
                dados["recado_consultado"] = True
                bruto = u.UserInfo.Status or ""
                recado = recado_visivel(bruto)
                if recado:
                    dados["recado"] = recado
                log.info("recado do contato: %d caracteres (%d visíveis; "
                         "categorias %s), foto %s", len(bruto),
                         len(recado), ",".join(sorted(
                             {unicodedata.category(c) for c in bruto})),
                         "sim" if u.UserInfo.PictureID else "não")
                break
            if not achou:
                log.info("recado do contato: o WhatsApp não devolveu a pessoa")
            if "recado" not in dados:
                self._recado_pelo_lid(jid, dados)
        except Exception:
            log.info("sem o recado do contato", exc_info=True)
        return dados

    def _recado_pelo_lid(self, jid, dados):
        """O recado veio em branco pelo telefone: o WhatsApp guarda a pessoa
        tambem pelo endereco LID, entao pergunta de novo por ele. Registra o
        que veio, para saber se isso explica os recados que faltam."""
        if jid.Server != "s.whatsapp.net":
            return
        lid = self._lid_do_pn(jid)
        if lid is None or not lid.User:
            log.info("recado do contato: sem endereço LID para tentar de novo")
            return
        for u in self.cliente.get_user_info(lid):
            bruto = u.UserInfo.Status or ""
            recado = recado_visivel(bruto)
            log.info("recado do contato pelo LID: %d caracteres (%d "
                     "visíveis)", len(bruto), len(recado))
            if recado:
                dados["recado"] = recado
            break

    def completar_nome(self, conversa_id):
        """Conversa so com o telefone: procura o nome na rede (agenda e
        cadastro de contatos, nome de perfil visto nas mensagens, nome
        verificado de empresa e nome nos grupos em que a pessoa esta) e, se
        achar, poe na lista. Devolve o nome achado ou "". No maximo uma busca
        por conversa a cada 10 minutos. Bloqueia ate o WhatsApp responder."""
        if self.cliente is None or not self._conectada or                 not conversa_id.endswith(("@s.whatsapp.net", "@lid")):
            return ""
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None or not so_numero(conv.nome):
                return ""
            agora = time.time()
            if agora - self._nomes_completados.get(conversa_id, 0) < 600:
                return ""
            self._nomes_completados[conversa_id] = agora
        usuario, servidor = jid_de_texto(conversa_id)
        jid = _jid_obj(usuario, servidor)
        nome = self._nome_contato(jid)
        if so_numero(nome):
            try:
                nome = self._dados_mencao(conversa_id, rede=True)["nome"]
            except Exception:
                log.info("não consegui buscar o nome da conversa")
        if so_numero(nome):
            nome = self._nome_nos_grupos(jid)
        if so_numero(nome):
            log.info("busca de nome: nada achado para a conversa")
            return ""
        self._apelidos.setdefault(conversa_id, nome)
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None or not so_numero(conv.nome):
                return ""
            conv.nome = nome
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()
        log.info("busca de nome: achei o nome de uma conversa")
        return nome

    def _nome_nos_grupos(self, jid):
        """Nome que o WhatsApp mostra para a pessoa nos grupos em que ela
        esta (a lista de participantes traz o nome em alguns grupos)."""
        alvo = self._numero_do_jid(jid)
        procurados = {jid.User, alvo.User} - {""}
        try:
            grupos = list(self.cliente.get_joined_groups())
        except Exception:
            log.info("não consegui ler os grupos para achar um nome")
            return ""
        for g in grupos:
            for p in g.Participants:
                aparece = procurados & {p.JID.User, p.LID.User,
                                        p.PhoneNumber.User}
                if aparece and p.DisplayName and \
                        not parece_codigo(p.DisplayName):
                    return p.DisplayName
        return ""

    def detalhes_do_grupo(self, conversa_id):
        if self.cliente is None or not self._conectada or \
                not conversa_id.endswith("@g.us"):
            return None
        usuario, servidor = jid_de_texto(conversa_id)
        info = self.cliente.get_group_info(_jid_obj(usuario, servidor))
        eu = self._eu(info)
        meus = {x.User for x in (self.cliente.get_me().JID,
                                 self.cliente.get_me().LID)} - {""}
        participantes = []
        for p in info.Participants:
            pessoa = self._numero_do_jid(p.JID) if not p.PhoneNumber.User \
                else p.PhoneNumber
            tel = "+" + pessoa.User if pessoa.Server == "s.whatsapp.net" \
                and pessoa.User else ""
            nome = self._nome_contato(pessoa, p.DisplayName)
            if tel and nome == tel:
                nome = p.DisplayName or tel
            participantes.append({
                "id": self._id_da_pessoa(p), "nome": nome, "telefone": tel,
                "admin": bool(p.IsAdmin or p.IsSuperAdmin),
                "dono": bool(p.IsSuperAdmin),
                "eu": bool(meus & {p.JID.User, p.LID.User,
                                   p.PhoneNumber.User})})
        participantes.sort(key=lambda x: (not x["dono"], not x["admin"],
                                          x["nome"].lower()))
        dono = ""
        if info.OwnerPN.User:
            dono = self._nome_contato(info.OwnerPN)
        subgrupos = []
        subgrupos_fora = []     # os que a conta NAO participa
        # na comunidade, os subgrupos; num grupo da comunidade, os irmaos
        # (a mesma lista, pedida pelo grupo-pai)
        pai = None
        if info.GroupParent.IsParent:
            pai = _jid_obj(usuario, servidor)
        elif info.GroupLinkedParent.LinkedParentJID.User:
            pai = info.GroupLinkedParent.LinkedParentJID
        if pai is not None:
            try:
                for alvo in self.cliente.get_sub_groups(pai):
                    if jid_texto(alvo.JID) != conversa_id:
                        subgrupos.append((jid_texto(alvo.JID),
                                          alvo.GroupName.Name or "Grupo"))
                log.info("subgrupos da comunidade %s pelo servidor: %d",
                         jid_texto(pai), len(subgrupos))
                try:
                    meus = list(self.cliente.get_joined_groups())
                    meus_grupos = {jid_texto(g.JID) for g in meus}
                    # o grupo de avisos (subgrupo padrao) nem sempre vem na
                    # lista do servidor: completa com os grupos de que a
                    # conta participa e que apontam para esta comunidade
                    ja = {c for c, _n in subgrupos}
                    for g in meus:
                        gid = jid_texto(g.JID)
                        if gid in ja or gid == conversa_id or \
                                g.GroupParent.IsParent:
                            continue
                        if g.GroupLinkedParent.LinkedParentJID.User == \
                                pai.User:
                            subgrupos.append(
                                (gid, g.GroupName.Name or "Grupo"))
                            log.info("subgrupo %s acrescentado pelos meus "
                                     "grupos (faltava na lista do servidor)",
                                     gid)
                    subgrupos_fora = [c for c, _n in subgrupos
                                      if c not in meus_grupos]
                except Exception:
                    log.info("sem a lista dos grupos de que participo")
            except Exception:
                log.info("sem a lista de grupos da comunidade")
        ajustes = None
        if eu is not None and (eu.IsAdmin or eu.IsSuperAdmin):
            ajustes = self.ajustes_do_grupo(conversa_id)
        return {"subgrupos": subgrupos, "subgrupos_fora": subgrupos_fora,
            "comunidade_id": jid_texto(pai) if pai is not None else "",
            "ajustes": ajustes,
            "nome": info.GroupName.Name, "descricao": info.GroupTopic.Topic,
            "id_descricao": info.GroupTopic.TopicID,
            "criado_em": float(info.GroupCreated or 0), "dono": dono,
            "anuncio": bool(info.GroupAnnounce.IsAnnounce),
            "trancado": bool(info.GroupLocked.isLocked),
            "comunidade": bool(info.GroupParent.IsParent),
            "da_comunidade": bool(info.GroupLinkedParent.LinkedParentJID.User),
            "sou_admin": bool(eu is not None and (eu.IsAdmin or
                                                  eu.IsSuperAdmin)),
            "participantes": participantes}

    def entrar_no_grupo_da_comunidade(self, comunidade_id, grupo_id):
        """Entra num grupo de uma comunidade de que a conta ja faz parte (o
        pedido do WhatsApp Web, funcao EntrarEmGrupoDaComunidade da DLL do
        Aurora Social). Devolve "entrou", "pedido" (um administrador precisa
        aprovar) ou "pendente" (ja havia um pedido); levanta se falhar."""
        dll = getattr(self.cliente, "_NewClient__client", None)
        funcao = getattr(dll, "EntrarEmGrupoDaComunidade", None)
        if funcao is None:
            raise RuntimeError(
                "Esta versão do componente do WhatsApp ainda não entra em "
                "grupos de comunidades. Entre pelo celular.")
        if not self._conectada:
            raise RuntimeError("Sem conexão com o WhatsApp.")
        texto = ctypes.c_char_p
        funcao.argtypes = [texto, texto, texto]
        funcao.restype = texto
        uuid_ = self.cliente.uuid
        r = funcao(uuid_ if isinstance(uuid_, bytes) else str(uuid_).encode(),
                   comunidade_id.encode(), grupo_id.encode()).decode()
        log.info("entrar no grupo da comunidade %s: %s", grupo_id, r)
        if not r.startswith("ok:"):
            raise RuntimeError(r[5:] if r.startswith("erro:") else r)
        return r[3:]

    def detalhes_do_canal(self, conversa_id):
        if self.cliente is None or not self._conectada or \
                not conversa_id.endswith("@newsletter"):
            return None
        usuario, servidor = jid_de_texto(conversa_id)
        info = self.cliente.get_newsletter_info(_jid_obj(usuario, servidor))
        meta, eu = info.ThreadMeta, info.ViewerMeta
        papel = {1: "seguidor", 2: "visitante", 3: "administrador",
                 4: "dono"}.get(int(eu.Role), "")
        codigo = meta.InviteCode
        return {
            "nome": meta.Name.Text, "descricao": meta.Description.Text,
            "seguidores": int(meta.SubscriberCount),
            "verificado": int(meta.VerificationState) == 1,
            "silenciado": int(eu.Mute) == 1, "papel": papel,
            "criado_em": float(meta.CreationTime or 0),
            "link": ("https://whatsapp.com/channel/" + codigo) if codigo
            else "",
            "sou_admin": papel in ("administrador", "dono")}

    def grupos_em_comum(self, pessoa_id):
        if self.cliente is None or not self._conectada:
            return []
        usuario = jid_de_texto(pessoa_id)[0]
        alvo = self._numero_do_jid(_jid_obj(*jid_de_texto(pessoa_id)))
        procurados = {usuario, alvo.User} - {""}
        achados = []
        for g in self.cliente.get_joined_groups():
            for p in g.Participants:
                if procurados & {p.JID.User, p.LID.User, p.PhoneNumber.User}:
                    achados.append((jid_texto(g.JID), g.GroupName.Name
                                    or "Grupo"))
                    break
        return sorted(achados, key=lambda g: g[1].lower())

    # ---- pedidos de entrada, foto e grupos que administro
    PEDIDOS_DE_ENTRADA = True
    FOTO_DO_GRUPO = True
    LISTA_GRUPOS_ADMIN = True
    ENTRA_POR_LINK = True

    def pedidos_de_entrada(self, conversa_id):
        """Quem pediu para entrar no grupo (que exige aprovacao). Devolve
        (True, [{'id', 'nome', 'telefone', 'quando'}]) ou (False, texto).
        Bloqueia ate o WhatsApp responder."""
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        usuario, servidor = jid_de_texto(conversa_id)
        try:
            lista = list(self.cliente.get_group_request_participants(
                _jid_obj(usuario, servidor)))
        except Exception as e:
            log.warning("pedidos de entrada falhou: %s", type(e).__name__)
            return False, ("Não consegui ler os pedidos de entrada (só "
                           "administradores veem).")
        pedidos = []
        for r in lista:
            alvo = r.Participant
            pessoa = self._numero_do_jid(alvo)
            tel = ("+" + pessoa.User) if pessoa.Server == "s.whatsapp.net"                 and pessoa.User else ""
            nome = self._nome_contato(pessoa)
            pedidos.append({"id": jid_texto(alvo), "nome": nome or tel,
                            "telefone": tel,
                            "quando": float(r.TimeAt or 0)})
        pedidos.sort(key=lambda x: x["quando"])
        return True, pedidos

    def responder_pedidos(self, conversa_id, ids, aprovar):
        """Aprova ou recusa pedidos de entrada. Devolve (ok, texto). Precisa
        de client.update_group_request_participants, so na DLL de teste."""
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        if not hasattr(self.cliente, "update_group_request_participants"):
            return False, ("Aprovar ou recusar pedidos precisa da DLL de "
                           "teste nova do neonize (0.5.2-winzapp-teste.2). "
                           "Veja a Ajuda.")
        from neonize.utils.enum import ParticipantRequestChange
        usuario, servidor = jid_de_texto(conversa_id)
        alvos = [_jid_obj(*jid_de_texto(i)) for i in ids]
        if not alvos:
            return False, "Nenhum pedido escolhido."
        mudanca = ParticipantRequestChange.APPROVE if aprovar             else ParticipantRequestChange.REJECT
        try:
            resp = self.cliente.update_group_request_participants(
                _jid_obj(usuario, servidor), alvos, mudanca)
        except Exception as e:
            log.warning("responder pedidos falhou: %s", type(e).__name__,
                        exc_info=True)
            return False, "O WhatsApp não aceitou (%s)." % type(e).__name__
        erros = [r for r in (resp or []) if getattr(r, "Error", 0)]
        feitos = len(alvos) - len(erros)
        if erros and not feitos:
            return False, "O WhatsApp recusou (erro %s)." % erros[0].Error
        verbo = "aprovado" if aprovar else "recusado"
        texto = "%d pedido%s %s%s." % (
            feitos, "" if feitos == 1 else "s", verbo,
            "" if feitos == 1 else "s")
        if erros:
            texto += " %d não deu certo." % len(erros)
        return True, texto

    FOTO_DO_CONTATO = True

    def foto_do_grupo(self, conversa_id):
        """Baixa a foto atual do grupo. Devolve (True, bytes) ou (False,
        texto). Sem foto, ou foto escondida, o WhatsApp responde igual."""
        return self._baixar_foto(conversa_id, "Este grupo")

    def foto_do_contato(self, conversa_id):
        """Baixa a foto de perfil do contato (True, bytes) ou (False, texto).
        Sem foto, ou com a foto escondida para quem não é contato dela, o
        WhatsApp responde igual."""
        return self._baixar_foto(conversa_id, "Este contato")

    def _baixar_foto(self, conversa_id, quem):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        usuario, servidor = jid_de_texto(conversa_id)
        try:
            info = self.cliente.get_profile_picture(
                _jid_obj(usuario, servidor))
            url = info.URL if info is not None else ""
        except Exception as e:
            log.info("foto de perfil: %s", type(e).__name__)
            url = ""
        if not url:
            return False, "%s não tem foto (ou ela não está visível)." % quem
        try:
            import urllib.request
            with urllib.request.urlopen(url, timeout=20) as r:
                dados = r.read(20 * 1024 * 1024)
        except Exception as e:
            log.warning("baixar foto de perfil: %s", type(e).__name__)
            return False, "Não consegui baixar a foto."
        return (True, dados) if dados else (False, "A foto veio vazia.")

    def grupos_que_administro(self):
        """[(conversa_id, nome)] dos grupos em que esta conta e administradora
        (nao inclui comunidades). Bloqueia ate o WhatsApp responder."""
        if self.cliente is None or not self._conectada:
            return []
        achados = []
        for g in self.cliente.get_joined_groups():
            if g.GroupParent.IsParent:
                continue
            eu = self._eu(g)
            if eu is not None and (eu.IsAdmin or eu.IsSuperAdmin):
                achados.append((jid_texto(g.JID), g.GroupName.Name
                                or "Grupo"))
        return sorted(achados, key=lambda x: x[1].lower())

    def grupos_da_conta(self):
        """[(conversa_id, nome)] dos grupos de que esta conta participa (nao
        inclui o grupo-pai das comunidades). Bloqueia ate o WhatsApp
        responder."""
        if self.cliente is None or not self._conectada:
            return []
        achados = []
        for g in self.cliente.get_joined_groups():
            if g.GroupParent.IsParent:
                continue
            achados.append((jid_texto(g.JID), g.GroupName.Name or "Grupo"))
        return sorted(achados, key=lambda x: x[1].lower())

    def _jid_do_convite(self, msg, acao):
        grupo = acao.get("grupo") or ""
        convidou = (msg.remetente or msg.conversa_id) if msg is not None             else ""
        return (_jid_obj(*jid_de_texto(grupo)) if grupo else None,
                _jid_obj(*jid_de_texto(convidou)) if convidou else None)

    def previa_do_convite(self, msg, acao):
        if self.cliente is None or not self._conectada:
            return {"erro": "Sem conexão com o WhatsApp."}
        if acao.get("modo") == "canal":
            return self._previa_do_canal(acao)
        try:
            grupo, convidou = self._jid_do_convite(msg, acao)
            if grupo is not None and convidou is not None:
                info = self.cliente.get_group_info_from_invite(
                    grupo, convidou, acao["codigo"],
                    int(acao.get("expira") or 0))
            else:
                info = self.cliente.get_group_info_from_link(acao["codigo"])
        except Exception as e:
            log.info("prévia do convite falhou: %s", type(e).__name__)
            return {"erro": "O convite não vale mais ou foi cancelado."}
        return {"nome": info.GroupName.Name or acao.get("nome") or "grupo",
                "tipo": "comunidade" if info.GroupParent.IsParent else "grupo",
                "membros": len(info.Participants),
                "descricao": info.GroupTopic.Topic, "ja_participa": bool(
                    info.Participants and self._eu(info) is not None)}

    def _previa_do_canal(self, acao):
        try:
            info = self.cliente.get_newsletter_info_with_invite(acao["codigo"])
        except Exception as e:
            log.info("prévia do canal falhou: %s", type(e).__name__)
            return {"erro": "O link do canal não vale mais ou foi "
                            "cancelado."}
        meta = info.ThreadMeta
        return {"nome": meta.Name.Text or "canal", "tipo": "canal",
                "membros": int(meta.SubscriberCount),
                "descricao": meta.Description.Text,
                "ja_participa": int(info.ViewerMeta.Role) in (1, 3, 4)}

    def _seguir_canal(self, acao):
        try:
            info = self.cliente.get_newsletter_info_with_invite(acao["codigo"])
            self.cliente.follow_newsletter(info.ID)
        except Exception as e:
            log.warning("seguir o canal falhou: %s", type(e).__name__)
            return False, ("O WhatsApp não deixou seguir o canal (o link "
                           "pode ter sido cancelado).")
        return True, "Você agora segue o canal."

    # ---------------------------------------- buscar canais (diretorio)
    suporta_busca_de_canais = True
    ESPERA_BUSCA_DE_CANAIS_MS = 30000
    _consulta_de_canais_que_valeu = {}

    def _mex(self, consulta, variaveis, espera_ms=None):
        """Uma consulta MEX do WhatsApp pela funcao NewsletterMex da DLL do
        Aurora Social. Devolve o dict `data` da resposta; levanta RuntimeError com
        o motivo (DLL sem a funcao, sem conexao, erro do WhatsApp)."""
        if self.cliente is None or not self._conectada:
            raise RuntimeError("A conta do WhatsApp não está conectada.")
        dll = getattr(self.cliente, "_NewClient__client", None)
        funcao = getattr(dll, "NewsletterMex", None)
        liberar = getattr(dll, "FreeString", None)
        if funcao is None or liberar is None:
            raise RuntimeError("Esta versão do componente do WhatsApp não "
                               "busca canais.")
        funcao.argtypes = [ctypes.c_char_p, ctypes.c_char_p,
                           ctypes.c_char_p, ctypes.c_int]
        funcao.restype = ctypes.c_void_p
        liberar.argtypes = [ctypes.c_void_p]
        liberar.restype = None
        ponteiro = funcao(
            self.cliente.uuid, str(consulta).encode(),
            json.dumps(variaveis).encode(),
            int(espera_ms or self.ESPERA_BUSCA_DE_CANAIS_MS))
        try:
            bruto = ctypes.string_at(ponteiro).decode("utf-8", "replace")
        finally:
            liberar(ponteiro)
        try:
            resposta = json.loads(bruto)
        except ValueError:
            raise RuntimeError("O WhatsApp devolveu uma resposta ilegível.")
        if not resposta.get("ok"):
            erro = str(resposta.get("erro") or "erro desconhecido")
            log.warning("busca de canais: consulta %s falhou: %s (variáveis: "
                        "%s)", consulta, erro[:200],
                        json.dumps(variaveis)[:200])
            if "timed out" in erro or "deadline" in erro:
                raise RuntimeError("O WhatsApp demorou demais para "
                                   "responder.")
            raise _ConsultaRecusada(
                "O WhatsApp recusou a busca de canais (%s)." % erro[:120])
        dados = resposta.get("dados")
        return dados if isinstance(dados, dict) else {}

    def buscar_canais(self, texto="", categoria="", visao="", limite=30,
                      cursor=""):
        """Tenta as consultas do pedido em ordem e fica com a primeira que o
        WhatsApp aceita; a que deu certo e lembrada para a proxima vez (e
        para as paginas seguintes, que repetem o formato que valeu). Devolve
        uma canais_whatsapp.Pagina. Timeout e falta de conexao nao passam
        para a proxima consulta."""
        from aurora_social.nucleo import canais_whatsapp as cw
        paises = [cw.pais_do_telefone(self.conta.telefone)]
        paises = [p for p in paises if p]
        candidatas = cw.pedidos(texto, categoria, visao, limite, paises,
                                cursor)
        tipo = "texto" if (texto or "").strip() else "lista"
        lembrada = self._consulta_de_canais_que_valeu.get(tipo)
        if lembrada is not None:
            for i, c in enumerate(candidatas):
                if cw.identidade(c[0], c[1], not cursor) == \
                        (lembrada[:2] if cursor else lembrada):
                    candidatas.insert(0, candidatas.pop(i))
                    break
        ultimo = None
        for consulta, variaveis, campo in candidatas:
            try:
                dados = self._mex(consulta, variaveis)
            except _ConsultaRecusada as e:
                ultimo = e
                continue
            try:
                canais = cw.canais_da_resposta(dados, campo)
            except ValueError:
                log.warning("busca de canais: resposta da consulta %s sem o "
                            "campo %s (chaves: %s)", consulta, campo,
                            ", ".join(sorted(dados))[:200])
                ultimo = RuntimeError(
                    "O WhatsApp respondeu de um jeito que o Aurora Social não "
                    "entende. A busca de canais pode ter mudado.")
                continue
            if not cursor:         # a lembrada vale a da primeira pagina
                self._consulta_de_canais_que_valeu[tipo] = cw.identidade(
                    consulta, variaveis)
            proximo = cw.proximo_cursor(dados, campo)
            corpo = dados.get(campo)
            log.info("busca de canais: %d resultados (consulta %s; %s, "
                     "categoria %s, lista %s, %s); próxima página: %s%s",
                     len(canais), consulta,
                     "com texto" if tipo == "texto" else "sem texto",
                     categoria or "todas", visao or "recomendados",
                     "página seguinte" if cursor else "primeira página",
                     "sim" if proximo else "não",
                     " (%s; chaves: %s)" % (
                         cw.resumo_da_pagina(dados, campo),
                         ", ".join(sorted(corpo))[:120])
                     if isinstance(corpo, dict) else "")
            return cw.Pagina(canais, proximo)
        raise ultimo or RuntimeError("A busca de canais não deu resultado.")

    def publicacoes_do_canal(self, canal, quantas=15):
        """As ultimas publicacoes de um canal, mesmo sem segui-lo:
        [(id no servidor, tipo, texto, visualizacoes)] da mais nova para a
        mais antiga. Levanta RuntimeError com o motivo."""
        from aurora_social.nucleo import canais_whatsapp as cw
        if self.cliente is None or not self._conectada:
            raise RuntimeError("Sem conexão com o WhatsApp.")
        try:
            chat = _jid_obj(*jid_de_texto(canal.id))
            lidas = self.cliente.get_newsletter_messages(chat, quantas, 0)
        except Exception as e:
            log.warning("ver as publicações do canal falhou: %s: %s",
                        type(e).__name__, str(e)[:160])
            raise RuntimeError(
                "O WhatsApp não mostrou as publicações deste canal (%s)." %
                type(e).__name__)
        itens = []
        for n in lidas:
            tipo, texto = cw.resumo_da_publicacao(n.Message)
            itens.append((int(n.MessageServerID), tipo, texto,
                          int(n.ViewsCount)))
        itens.sort(key=lambda x: x[0], reverse=True)
        log.info("publicações do canal: %d lidas (pedi %d); tipos: %s",
                 len(itens), quantas,
                 ", ".join(sorted({x[1] for x in itens})) or "nenhum")
        return itens

    def seguir_canal_achado(self, canal):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        try:
            chat = _jid_obj(*jid_de_texto(canal.id))
            self.cliente.follow_newsletter(chat)
        except Exception as e:
            log.warning("seguir o canal achado falhou: %s", type(e).__name__)
            return False, "O WhatsApp não deixou seguir o canal."
        # o canal entra na lista sem esperar a primeira mensagem
        conv = self._conversa(canal.id, chat, "", False, time.time())
        if canal.nome:
            conv.nome = canal.nome
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()
        return True, "Você agora segue o canal %s." % (canal.nome or "")

    def entrar_no_grupo(self, msg, acao):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        if acao.get("modo") == "canal":
            return self._seguir_canal(acao)
        try:
            grupo, convidou = self._jid_do_convite(msg, acao)
            if grupo is not None and convidou is not None:
                self.cliente.join_group_with_invite(
                    grupo, convidou, acao["codigo"],
                    int(acao.get("expira") or 0))
            else:
                self.cliente.join_group_with_link(acao["codigo"])
        except Exception as e:
            texto = str(e).lower()
            log.warning("entrar no grupo falhou: %s", type(e).__name__)
            if "already" in texto or "participant" in texto:
                return False, "Você já está neste grupo."
            if "approval" in texto or "request" in texto:
                return True, ("O pedido para entrar foi enviado. Um "
                              "administrador precisa aprovar.")
            return False, ("O WhatsApp não deixou entrar (o convite pode "
                           "ter expirado ou o grupo estar cheio).")
        self._fila.put(self._atualizar_nomes_de_grupos)
        return True, "Você entrou no grupo."

    # ------------------------------ ajustes do grupo que o neonize nao tem
    # No do WhatsApp para quem envia o historico aos novos membros; o nome e
    # os valores seguem o member_add_mode ("admin_add"/"all_member_add"). O
    # no que o grupo realmente traz e achado na leitura (qualquer no com
    # "history" no nome) e o que a DLL devolve fica no registro.
    NO_DO_HISTORICO = "member_share_group_history_mode"
    VALORES_DO_HISTORICO = {"admin": "admin_share", "todos": "all_member_share"}

    def _ajuste_da_dll(self, funcao, *args):
        """Chama uma funcao de ajuste de grupo da DLL do Aurora Social (JSON de
        volta). RuntimeError com o motivo se a DLL nao a tem."""
        dll = getattr(self.cliente, "_NewClient__client", None)
        f = getattr(dll, funcao, None)
        liberar = getattr(dll, "FreeString", None)
        if f is None or liberar is None:
            raise RuntimeError("Esta versão do componente do WhatsApp não "
                               "faz esse ajuste.")
        f.argtypes = [ctypes.c_char_p] * (1 + len(args))
        f.restype = ctypes.c_void_p
        liberar.argtypes = [ctypes.c_void_p]
        liberar.restype = None
        ponteiro = f(self.cliente.uuid, *[str(a).encode() for a in args])
        try:
            bruto = ctypes.string_at(ponteiro).decode("utf-8", "replace")
        finally:
            liberar(ponteiro)
        try:
            return json.loads(bruto)
        except ValueError:
            raise RuntimeError("O WhatsApp devolveu uma resposta ilegível.")

    @staticmethod
    def ler_ajustes(filhos):
        """De os nos do grupo (JSON da DLL) para {"aprovacao": bool,
        "historico": "admin"|"todos"|"", "no_historico": tag ou "",
        "adicionar": "admin"|"todos"|""} (quem pode adicionar membros)."""
        aprovacao, historico, no_historico, adicionar = False, "", "", ""
        for f in filhos or ():
            tag = str(f.get("tag", ""))
            if tag == "member_add_mode":
                texto = str(f.get("texto", "")).lower()
                adicionar = "admin" if "admin" in texto else \
                    "todos" if "all" in texto else ""
            elif tag == "membership_approval_mode":
                aprovacao = True
                for sub in f.get("sub") or ():
                    if sub.get("tag") == "group_join" and \
                            (sub.get("attrs") or {}).get("state") == "off":
                        aprovacao = False
            elif "history" in tag:
                no_historico = tag
                valor = " ".join([f.get("texto", "")] + [
                    str(v) for v in (f.get("attrs") or {}).values()] + [
                    sub.get("texto", "") for sub in f.get("sub") or ()
                ]).lower()
                if "admin" in valor:
                    historico = "admin"
                elif "all" in valor or "todos" in valor:
                    historico = "todos"
        return {"aprovacao": aprovacao, "historico": historico,
                "no_historico": no_historico, "adicionar": adicionar}

    def ajustes_do_grupo(self, conversa_id):
        """A aprovacao de entrada por convite e quem envia o historico, como
        ler_ajustes; None se a DLL nao le ou o WhatsApp recusou."""
        if self.cliente is None or not self._conectada or \
                not conversa_id.endswith("@g.us"):
            return None
        try:
            r = self._ajuste_da_dll("GroupSettings", conversa_id)
        except Exception as e:
            log.info("ajustes do grupo: %s", e)
            return None
        if not r.get("ok"):
            log.info("ajustes do grupo: o WhatsApp recusou a leitura (%s)",
                     str(r.get("erro", ""))[:120])
            return None
        filhos = r.get("filhos") or []
        ajustes = self.ler_ajustes(filhos)
        log.info("ajustes do grupo: nós %s; aprovação=%s; histórico=%s (%s); "
                 "adicionar=%s", ",".join(str(f.get("tag")) for f in filhos),
                 ajustes["aprovacao"], ajustes["historico"] or "?",
                 ajustes["no_historico"] or "sem nó",
                 ajustes["adicionar"] or "?")
        return ajustes

    def administrar_grupo(self, conversa_id, acao, valor=None):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        from neonize.utils.enum import ParticipantChange
        usuario, servidor = jid_de_texto(conversa_id)
        jid = _jid_obj(usuario, servidor)
        try:
            if acao == "nome":
                self.cliente.set_group_name(jid, valor)
                self._renomear_grupo(conversa_id, valor)
                return True, "Nome do grupo mudado."
            if acao == "descricao":
                info = self.cliente.get_group_info(jid)
                self.cliente.set_group_topic(
                    jid, info.GroupTopic.TopicID, uuid.uuid4().hex.upper(),
                    valor)
                return True, "Descrição do grupo mudada."
            if acao == "anuncio":
                self.cliente.set_group_announce(jid, bool(valor))
                self._marcar_escrita_apos_mudanca(conversa_id)
                return True, ("Agora só administradores enviam mensagens."
                              if valor else "Agora todos enviam mensagens.")
            if acao == "trancado":
                self.cliente.set_group_locked(jid, bool(valor))
                return True, ("Agora só administradores editam o grupo."
                              if valor else "Agora todos editam o grupo.")
            if acao == "aprovacao":
                self.cliente.set_group_join_approval_mode(jid, bool(valor))
                return True, ("Agora quem entra pelo convite precisa da "
                              "aprovação de um administrador."
                              if valor else "Agora quem tem o link entra "
                              "direto, sem aprovação.")
            if acao == "quem_adiciona":
                from neonize.utils.enum import GroupMemberAddMode
                if valor not in ("admin", "todos"):
                    return False, "Escolha quem pode adicionar membros."
                self.cliente.set_group_member_add_mode(
                    jid, GroupMemberAddMode.ADMIN_ADD if valor == "admin"
                    else GroupMemberAddMode.ALL_MEMBER_ADD)
                return True, ("Agora só administradores adicionam membros."
                              if valor == "admin" else
                              "Agora todos os membros podem adicionar "
                              "membros.")
            if acao == "historico":
                if valor not in self.VALORES_DO_HISTORICO:
                    return False, "Escolha quem envia o histórico."
                r = self._ajuste_da_dll(
                    "GroupSetNode", conversa_id, self.NO_DO_HISTORICO,
                    self.VALORES_DO_HISTORICO[valor])
                if not r.get("ok"):
                    log.warning("histórico do grupo: o WhatsApp recusou: %s",
                                str(r.get("erro", ""))[:160])
                    return False, ("O WhatsApp não aceitou esse ajuste (%s)."
                                   % (str(r.get("erro", ""))[:80]
                                      or "sem motivo"))
                return True, ("Agora só administradores enviam o histórico "
                              "de mensagens a quem entra."
                              if valor == "admin" else "Agora todos os "
                              "membros podem enviar o histórico de "
                              "mensagens a quem entra.")
            if acao in ("adicionar", "remover", "promover", "rebaixar"):
                if acao == "adicionar" and "@" in str(valor):
                    alvo = _jid_obj(*jid_de_texto(valor))
                elif acao == "adicionar":
                    digitos = "".join(c for c in str(valor) if c.isdigit())
                    if len(digitos) < 8:
                        return False, "Digite o número com DDD e país."
                    alvo = _jid_obj(digitos, "s.whatsapp.net")
                else:
                    alvo = _jid_obj(*jid_de_texto(valor))
                mudanca = {"adicionar": ParticipantChange.ADD,
                           "remover": ParticipantChange.REMOVE,
                           "promover": ParticipantChange.PROMOTE,
                           "rebaixar": ParticipantChange.DEMOTE}[acao]
                resp = self.cliente.update_group_participants(
                    jid, [alvo], mudanca)
                for r in resp:
                    if r.Error:
                        return False, ("O WhatsApp recusou (erro %s)." %
                                       r.Error)
                return True, {"adicionar": "Participante adicionado.",
                              "remover": "Participante removido.",
                              "promover": "Agora é administrador.",
                              "rebaixar": "Deixou de ser administrador."
                              }[acao]
            if acao == "foto":
                self.cliente.set_group_photo(jid, valor)
                return True, "Foto do grupo mudada."
            if acao in ("link", "revogar_link"):
                return True, self.cliente.get_group_invite_link(
                    jid, acao == "revogar_link")
            if acao == "sair":
                self.cliente.leave_group(jid)
                return True, "Você saiu do grupo."
        except Exception as e:
            log.warning("administrar grupo (%s) falhou: %s", acao,
                        type(e).__name__, exc_info=True)
            return False, "O WhatsApp não aceitou (%s)." % type(e).__name__
        return False, "Ação desconhecida."

    def _marcar_escrita_apos_mudanca(self, cid):
        self._fila.put(lambda: self._conferir_escrita(cid, True))

    def administrar_canal(self, conversa_id, acao, valor=None):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        usuario, servidor = jid_de_texto(conversa_id)
        jid = _jid_obj(usuario, servidor)
        try:
            if acao == "silenciar":
                self.cliente.newsletter_toggle_mute(jid, bool(valor))
                return True, ("Canal silenciado." if valor
                              else "Som do canal reativado.")
            if acao == "deixar_de_seguir":
                self.cliente.unfollow_newsletter(jid)
                return True, "Você deixou de seguir o canal."
        except Exception as e:
            log.warning("administrar canal (%s) falhou: %s", acao,
                        type(e).__name__, exc_info=True)
            return False, "O WhatsApp não aceitou (%s)." % type(e).__name__
        return False, "Ação desconhecida."

    CRIA = ("grupo", "canal", "comunidade")

    def criar_conversa(self, tipo, nome, descricao="", participantes=(),
                       topicos=False):
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp.", ""
        try:
            if tipo == "canal":
                meta = self.cliente.create_newsletter(nome, descricao, b"")
                cid, conv_tipo = jid_texto(meta.ID), "canal"
            else:
                cid = self._criar_grupo(tipo, nome, descricao, participantes)
                conv_tipo = "grupo"
        except Exception as e:
            log.warning("criar %s falhou: %s: %s", tipo, type(e).__name__,
                        str(e)[:200])
            return False, ("O WhatsApp não deixou criar (%s)." %
                           (str(e)[:120] or type(e).__name__)), ""
        with self._trava:
            conv = self._conversas.get(cid)
            if conv is None:
                conv = m.Conversa(self.conta.id, cid, nome, self.servico,
                                  conv_tipo, data=time.time())
                self._conversas[cid] = conv
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()
        log.info("%s criado pelo Aurora Social", tipo)
        return True, "", cid

    def _criar_grupo(self, tipo, nome, descricao, participantes):
        """Cria o grupo (ou a comunidade) e devolve o endereco dele."""
        from neonize.proto.Neonize_pb2 import GroupParent
        alvos = []
        for texto in participantes:
            tel = m.normalizar_telefone(str(texto))    # sem + no Brasil: +55
            if tel:
                alvos.append(_jid_obj(tel.lstrip("+"), "s.whatsapp.net"))
        pai = GroupParent(
            IsParent=True,
            DefaultMembershipApprovalMode="request_required") \
            if tipo == "comunidade" else None
        info = self.cliente.create_group(
            nome, [] if pai else alvos, group_parent=pai)
        jid = info.JID
        if descricao:
            try:
                self.cliente.set_group_topic(
                    jid, "", uuid.uuid4().hex.upper(), descricao)
            except Exception:
                log.info("grupo criado, mas sem a descrição")
        return jid_texto(jid)

    JANELA_EDICAO = 15 * 60       # o WhatsApp deixa editar por 15 minutos

    def editar_mensagem(self, msg, texto):
        self._fila.put(lambda: self._editar(msg, texto))

    def _editar(self, msg, texto):
        try:
            if self.cliente is None or not self._conectada:
                raise ConnectionError("sem conexão")
            nova = self._mensagem_de_texto(msg.conversa_id, texto,
                                           msg.resposta_a)
            self.cliente.edit_message(self._jid(msg.conversa_id), msg.id,
                                      nova)
        except Exception as e:
            log.warning("edição falhou: %s: %s", type(e).__name__,
                        str(e)[:200])
            self._avisar("Não consegui editar a mensagem (%s)." % (
                "sem conexão" if isinstance(e, ConnectionError)
                else "o WhatsApp recusou, talvez já tenham passado 15 "
                "minutos"), False)
            return

        def aplicar(x):
            x.texto = texto
            m.atualizar_extras(x, editada=True)
        self._alterar(msg.conversa_id, msg.id, aplicar, "editada")
        log.info("mensagem editada pelo Aurora Social")

    SAI_DE_GRUPO = True

    def sair_do_grupo(self, conversa_id):
        """Sai do grupo (a conta deixa de ser participante). Bloqueia ate o
        WhatsApp responder: chamar fora da thread da interface."""
        if self.cliente is None or not self._conectada:
            return False
        usuario, servidor = jid_de_texto(conversa_id)
        if servidor != "g.us":
            return False
        try:
            self.cliente.leave_group(_jid_obj(usuario, servidor))
            log.info("saiu do grupo a pedido do Aurora Social")
            return True
        except Exception:
            log.exception("não consegui sair do grupo")
            return False

    def _ao_apagar_mensagem(self, cliente, evento):
        """Mensagem apagada so para mim no celular: a interface tira daqui."""
        try:
            if evento.FromFullSync:
                return      # exclusao antiga, de antes: nao apaga daqui
            # o WhatsApp devolve tambem as que o Aurora Social mandou apagar; a
            # forma (sem numeros) mostra se o celular usa a mesma que nos
            daqui = evento.MessageID in self._apagadas_daqui
            manter = m.MANTER["do_celular"]
            log.info("mensagem apagada no celular%s (%s; %s)",
                     ": mantida aqui" if manter else "", "aviso que o "
                     "Aurora Social mandou" if daqui else "feito em outro aparelho",
                     forma_da_exclusao(jid_texto(evento.ChatJID),
                                       bool(evento.IsFromMe),
                                       jid_texto(evento.SenderJID)))
            if manter:
                return
            cid = self._id_da_conversa(evento.ChatJID)
            self.barramento.publicar(ev.MensagemApagadaNoCelular(
                self.conta.id, cid, evento.MessageID))
        except Exception:
            log.exception("erro ao tratar o aviso de apagar mensagem")

    ACEITA_CONTATOS = True

    def pessoa_da_mensagem(self, mensagem):
        """Quem enviou a mensagem (num grupo, o remetente; o endereco LID
        vira o telefone quando o WhatsApp o informa)."""
        if mensagem.minha or not mensagem.remetente or \
                self.cliente is None:
            return None
        usuario, servidor = jid_de_texto(mensagem.remetente)
        alvo = self._numero_do_jid(_jid_obj(usuario, servidor))
        if alvo.Server != "s.whatsapp.net" or not alvo.User:
            return None
        id_ = jid_texto(alvo)
        return id_, "+" + alvo.User, [id_, mensagem.remetente,
                                      "%s@%s" % (usuario, servidor)]

    def salvar_contato(self, conversa_id, nome, telefone="",
                       na_agenda=False):
        """O nome dado no Aurora Social passa a valer no WhatsApp da conta: manda
        o aviso de estado `contact` (o do WhatsApp Web ao adicionar um
        contato). Com `saveOnPrimaryAddressbook` desligado (o padrao), o
        celular reconhece a pessoa sem gravar nada na agenda do aparelho;
        com `na_agenda`, pede ao celular que grave tambem la, como a caixa
        do WhatsApp Web. True se o WhatsApp aceitou."""
        nome = (nome or "").strip()
        if not nome or conversa_id.endswith("@g.us") or "@" not in conversa_id:
            return False
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            ContactAction, SyncActionValue)
        usuario, servidor = jid_de_texto(conversa_id)
        if servidor != "s.whatsapp.net":
            return False
        jid = "%s@%s" % (usuario, servidor)
        acao = ContactAction(fullName=nome, firstName=nome.split()[0],
                             saveOnPrimaryAddressbook=bool(na_agenda),
                             pnJID=jid)
        lid = self._lid_do_pn(_jid_obj(usuario, servidor))
        if lid is not None and lid.User:
            acao.lidJID = "%s@%s" % (lid.User, lid.Server)
        return self._enviar_estado(
            "contact", 2, PatchInfo.CRITICAL_UNBLOCK_LOW,
            SyncActionValue(contactAction=acao), conversa_id)

    FAVORITA_NA_CONTA = True

    def _ao_favoritar_mensagem(self, cliente, evento):
        """Mensagem favoritada (ou nao) no celular."""
        try:
            favorita = bool(evento.Action.starred)
            self._alterar(
                self._id_da_conversa(evento.ChatJID), evento.MessageID,
                lambda x: m.atualizar_extras(x, favorita=favorita),
                "favorita")
        except Exception:
            log.exception("erro ao tratar o aviso de favoritar")

    def favoritar_mensagem(self, mensagem, favoritar):
        """Avisa o WhatsApp (aviso de estado `star`, o do celular) que a
        mensagem foi favoritada ou desfavoritada. True se foi aceito."""
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            StarAction, SyncActionValue)
        remetente = "0"
        if not mensagem.minha and mensagem.conversa_id.endswith("@g.us") \
                and mensagem.remetente:
            remetente = mensagem.remetente
        return self._enviar_estado(
            "star", 2, PatchInfo.REGULAR_HIGH,
            SyncActionValue(starAction=StarAction(starred=bool(favoritar))),
            mensagem.conversa_id,
            extra=(mensagem.id, "1" if mensagem.minha else "0", remetente),
            tambem_lid=True)

    def apagar_mensagem(self, mensagem, para_todos=False):
        """Apaga a mensagem no WhatsApp: para todos (so as minhas, o mesmo
        'apagar para todos' do celular) ou so para mim (aviso de estado
        `deleteMessageForMe`). True se o WhatsApp aceitou; APAGAR_PENDENTE se
        o estado esta fora de sincronia e o pedido ficou guardado para depois."""
        if self.cliente is None or not self._conectada:
            return False
        try:
            if para_todos:
                if not mensagem.minha:
                    return False
                self.cliente.revoke_message(
                    self._jid(mensagem.conversa_id),
                    self.cliente.get_me().JID, mensagem.id)
                return True
            dados = (mensagem.conversa_id, mensagem.id, mensagem.minha,
                     mensagem.data, mensagem.remetente)
            if self._apagar_para_mim(*dados):
                return True
            if "regular_high" not in self._colecoes_fora:
                return False
            self.banco.guardar_apagar_pendente(self.conta.id, *dados)
            log.info("exclusão guardada até o estado voltar a sincronizar")
            return APAGAR_PENDENTE
        except Exception:
            log.exception("não consegui apagar a mensagem no WhatsApp")
            return False

    def apagar_lote(self, mensagens, para_todos=False):
        """Muitas de uma vez: as minhas "para todos" uma a uma; o resto "so
        para mim" pela fila com pausas da limpeza (apagar_varias_mensagens),
        que espera quando o WhatsApp pede calma, em vez de um envio por
        mensagem ao mesmo tempo."""
        revogar = [x for x in mensagens if para_todos and x.minha]
        para_mim = [(x.conversa_id, x.id, bool(x.minha), x.data, x.remetente)
                    for x in mensagens if not (para_todos and x.minha)
                    and not x.id.startswith("local-")]
        aceitas, pendentes, recusadas = super().apagar_lote(revogar, True)
        if para_mim:
            if self.cliente is None or not self._conectada:
                recusadas += len(para_mim)
            else:
                pendentes += self.apagar_varias_mensagens(para_mim)
        return aceitas, pendentes, recusadas

    def _apagar_para_mim(self, conversa_id, mensagem_id, minha, data,
                         remetente):
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            DeleteMessageForMeAction, SyncActionValue)
        if minha or not conversa_id.endswith("@g.us") or not remetente:
            remetente = "0"
        self._apagadas_daqui.add(mensagem_id)
        if len(self._apagadas_daqui) > MAX_GUARDADAS:
            self._apagadas_daqui.clear()
        aceito = self._enviar_estado(
            "deleteMessageForMe", 3, PatchInfo.REGULAR_HIGH,
            SyncActionValue(
                deleteMessageForMeAction=DeleteMessageForMeAction(
                    deleteMedia=True, messageTimestamp=int(data))),
            conversa_id, extra=(mensagem_id, "1" if minha else "0", remetente),
            tambem_lid=True)
        if aceito:
            log.info("apagar para mim enviado (%s)", forma_da_exclusao(
                conversa_id, minha, "" if remetente == "0" else remetente))
        return aceito

    def _ao_apagar_conversa(self, cliente, evento):
        """A conversa foi apagada no celular: sai das conversas do
        provedor e a interface decide se apaga tambem (so se nao ha mensagem
        mais nova que o aviso)."""
        try:
            cid = self._id_da_conversa(evento.JID)
            if evento.FromFullSync:
                log.info("conversa apagada no celular (%s): ignorada, é "
                         "exclusão antiga da sincronização", cid)
                return      # exclusao antiga, de antes: nao apaga daqui
            if m.MANTER["do_celular"]:
                log.info("conversa apagada no celular (%s): mantida aqui "
                         "(opção)", cid)
                return
            with self._trava:
                self._conversas.pop(cid, None)
                # a conversa volta com a proxima mensagem, sem silencio nem
                # fixacao: esquecer o que o celular tinha dito faz a
                # conferencia ler os ajustes de novo (senao "igual ao visto"
                # e nada e devolvido)
                self._arquivada_vista.pop(cid, None)
                for campo in ("fixada", "silenciada_ate"):
                    self._ajustes_vistos.pop((cid, campo), None)
            log.info("conversa apagada no celular (%s): avisando a janela",
                     cid)
            self.barramento.publicar(ev.ConversaApagadaNoCelular(
                self.conta.id, cid, float(evento.Timestamp)))
        except Exception:
            log.exception("erro ao tratar o aviso de apagar conversa")

    def _ao_limpar_conversa(self, cliente, evento):
        """A conversa foi limpa no celular (as mensagens saem, a conversa
        fica): a interface apaga as mensagens daqui ate a data do aviso. O
        celular zera tambem as nao lidas."""
        try:
            if evento.FromFullSync:
                return      # limpeza antiga, de antes: nao apaga daqui
            if m.MANTER["do_celular"]:
                log.info("conversa limpa no celular: mantida aqui")
                return
            cid = self._id_da_conversa(evento.JID)
            ate = float(evento.Timestamp)
            a = evento.Action
            if a is not None and a.HasField("messageRange") and                     a.messageRange.lastMessageTimestamp:
                ate = segundos(a.messageRange.lastMessageTimestamp)
            with self._trava:
                conv = self._conversas.get(cid)
                if conv is not None and not (conv.data > ate + 5):
                    conv.nao_lidas = 0
                    conv.citacoes = 0
                self._nao_lidas.pop(cid, None)
            log.info("conversa limpa no celular")
            self.barramento.publicar(ev.ConversaLimpaNoCelular(
                self.conta.id, cid, ate))
            if conv is not None:
                self.banco.atualizar_conversa(self.conta.id, cid,
                                              nao_lidas=0)
                self._publicar_conversas()
        except Exception:
            log.exception("erro ao tratar o aviso de limpar conversa")

    def _ler_ajustes(self, conv):
        """Poe na conversa a arquivada, a fixada e o silencio que o celular
        tem; so conta o que mudou desde a ultima leitura (o que se muda aqui
        nao e desfeito). True se algo mudou."""
        dados = self._ajustes_no_celular(conv.id)
        if dados is None:
            return False
        valor = bool(dados.Archived)
        visto = self._arquivada_vista.get(conv.id)
        self._arquivada_vista[conv.id] = valor
        alterada = valor != visto and valor != conv.arquivada
        if alterada:
            conv.arquivada = valor
        for campo, novo in (
                ("fixada", bool(dados.Pinned)),
                ("silenciada_ate", silencio_do_armazem(dados.MutedUntil))):
            visto = self._ajustes_vistos.get((conv.id, campo))
            self._ajustes_vistos[(conv.id, campo)] = novo
            if novo != visto and novo != getattr(conv, campo):
                setattr(conv, campo, novo)
                alterada = True
        return alterada

    def _conferir_arquivadas(self):
        """Poe em cada conversa a marca de arquivada que o celular tem. O
        celular manda isso como aviso de estado (nao ha evento no neonize),
        entao e lido do armazem a cada INTERVALO_ARQUIVADAS segundos. A
        primeira leitura de uma conversa vale; depois so conta se o valor
        do celular mudou (assim o que se arquiva aqui nao e desfeito)."""
        if not self._conectada or self.cliente is None:
            return
        self._ultima_conferencia = time.time()
        with self._trava:
            convs = [c for c in self._conversas.values()
                     if c.id not in IGNORAR_CONVERSAS]
        mudou = []
        for conv in convs:
            if self._ler_ajustes(conv):
                mudou.append(conv)
        if mudou:
            log.info("arquivadas conferidas: %d conversas mudaram de lugar",
                     len(mudou))
            self.banco.salvar_conversas(mudou)
            self._publicar_conversas()

    def _atualizar_nomes_de_grupos(self):
        """Pergunta ao WhatsApp o nome atual de todos os grupos e corrige os
        que mudaram (o aviso de mudanca so chega com o app aberto)."""
        if not self._conectada or self.cliente is None:
            return
        try:
            grupos = list(self.cliente.get_joined_groups())
        except Exception:
            log.info("não consegui a lista de grupos para conferir os nomes")
            return
        mudou = []
        criar = bool(config.Config().get("conversas_dos_grupos_da_conta"))
        criadas = 0
        nomes_das_comunidades = {
            jid_texto(g.JID): g.GroupName.Name for g in grupos
            if g.GroupParent.IsParent and g.GroupName.Name}
        with self._trava:
            for g in grupos:
                cid = jid_texto(g.JID)
                conv = self._conversas.get(cid)
                if conv is None and criar and not g.GroupParent.IsParent \
                        and g.GroupName.Name:
                    # grupo da conta sem conversa (o celular nao o mandou no
                    # pareamento e ninguem escreveu ainda): cria vazio
                    conv = m.Conversa(self.conta.id, cid, nome_do_grupo(g),
                                      self.servico, "grupo", data=0)
                    self._conversas[cid] = conv
                    mudou.append(conv)
                    criadas += 1
                nome = nome_do_grupo(g)
                if conv is not None and nome and conv.nome != nome:
                    conv.nome = nome
                    mudou.append(conv)
                if conv is not None and \
                        bool(conv.comunidade) != _de_comunidade(g):
                    conv.comunidade = _de_comunidade(g)
                    if conv not in mudou:
                        mudou.append(conv)
                if conv is not None:
                    pai = jid_texto(g.GroupLinkedParent.LinkedParentJID) \
                        if g.GroupLinkedParent.LinkedParentJID.User else ""
                    nome_pai = nomes_das_comunidades.get(pai, "") if pai \
                        else ""
                    if pai and not nome_pai:
                        nome_pai = conv.comunidade_nome
                    if (conv.comunidade_pai, conv.comunidade_nome) != \
                            (pai, nome_pai):
                        conv.comunidade_pai = pai
                        conv.comunidade_nome = nome_pai
                        if conv not in mudou:
                            mudou.append(conv)
        log.info("conferi o nome de %d grupos: %d mudaram, %d conversas "
                 "criadas", len(grupos), len(mudou), criadas)
        if mudou:
            self.banco.salvar_conversas(mudou)
            self._publicar_conversas()

    def _id_da_conversa(self, chat):
        """JID da conversa -> texto. Conversas individuais com endereco LID
        sao trocadas pelo numero, quando o WhatsApp informa."""
        if chat.Server != "lid":
            return jid_texto(chat)     # grupo ou numero: nada a trocar
        if jid_texto(chat) in self._lid_para_numero:
            return self._lid_para_numero[jid_texto(chat)]
        pn = self._pn_do_lid(chat)
        if pn is not None and pn.User:
            return jid_texto(pn)
        return jid_texto(chat)

    def _numero_do_jid(self, jid):
        """JID de telefone (s.whatsapp.net) de um endereco LID, ou o proprio
        JID. Sem numero conhecido, devolve o JID como veio."""
        if jid.Server != "lid":
            return jid
        outro = self._lid_para_numero.get(jid_texto(jid))
        if outro:
            usuario, servidor = jid_de_texto(outro)
            return _jid_obj(usuario, servidor)
        pn = self._pn_do_lid(jid)
        if pn is not None and pn.User:
            return pn
        return jid

    def _pn_do_lid(self, lid):
        """JID de telefone que o WhatsApp informa para um endereco LID, ou
        None. So pergunta com a conexao de pe: o lado em Go so conhece o
        cliente depois de conectar, e a pergunta antes disso derruba o
        programa inteiro (relato do Jose Gabriel, 28/10/2026)."""
        if self.cliente is None or not self._conectada:
            return None
        try:
            return self.cliente.get_pn_from_lid(lid)
        except Exception:
            log.info("sem número para um endereço LID")
            return None

    def _lid_do_pn(self, pn):
        """O inverso de _pn_do_lid: o endereco LID de um telefone, ou None.
        Mesma regra: so com a conexao de pe."""
        if self.cliente is None or not self._conectada:
            return None
        try:
            return self.cliente.get_lid_from_pn(pn)
        except Exception:
            return None

    def _nome_contato(self, jid, pushname=""):
        """Nome do contato (agenda), senao o nome de registro (perfil da
        pessoa, nome verificado da empresa) e, por ultimo, o telefone. Nunca
        o codigo interno do WhatsApp."""
        alvo = self._numero_do_jid(jid)
        da_agenda = self.banco.nome_de_contato(
            self.conta.id, jid_texto(alvo), jid_texto(jid))
        if da_agenda:
            return da_agenda        # o nome dado no Aurora Social vale mais
        if jid_texto(jid) == MUSE:
            return NOME_DO_MUSE
        pushname = pushname or self._apelidos.get(jid_texto(jid), "")
        empresa = ""
        for tentativa in (alvo, jid) if alvo is not jid else (jid,):
            try:
                info = self._contatos().get_contact(tentativa)
            except Exception:
                continue
            nome = info.FullName or info.FirstName
            if nome and not parece_codigo(nome):
                return nome
            pushname = pushname or info.PushName
            empresa = empresa or info.BusinessName
        for nome in (pushname, empresa):
            if nome and not parece_codigo(nome):
                return nome
        if alvo.Server == "s.whatsapp.net" and alvo.User:
            return "+" + alvo.User
        return SEM_NOME

    def depurar_conversa(self, conversa_id):
        """Como o nome da conversa foi achado (menu Depurar)."""
        dados = {"conversa_id": conversa_id}
        if self.cliente is None or "@" not in (conversa_id or ""):
            return dados
        try:
            usuario, servidor = jid_de_texto(conversa_id)
            jid = _jid_obj(usuario, servidor)
            alvo = self._numero_do_jid(jid)
            dados["servidor"] = servidor
            dados["numero"] = "%s@%s" % (alvo.User, alvo.Server)
            dados["apelido_visto_nas_mensagens"] = self._apelidos.get(
                conversa_id, "")
            for tentativa in (alvo, jid) if alvo is not jid else (jid,):
                try:
                    info = self._contatos().get_contact(tentativa)
                except Exception as e:
                    dados["contato_%s" % tentativa.Server] = \
                        "erro: %s" % type(e).__name__
                    continue
                dados["contato_%s" % tentativa.Server] = {
                    "nome_na_agenda": info.FullName or info.FirstName,
                    "nome_no_perfil": info.PushName,
                    "nome_verificado_da_empresa": info.BusinessName}
            dados["nome_escolhido"] = self._nome_contato(jid)
        except Exception as e:
            dados["erro"] = type(e).__name__
        return dados

    # nomes que o neonize usa para cada valor de privacidade
    _VALORES_PRIVACIDADE = {2: "all", 3: "contacts", 4: "contact_blacklist",
                            5: "match_last_seen", 6: "known", 7: "none"}

    def privacidade(self):
        if self.cliente is None or not self._conectada:
            return None
        try:
            c = self.cliente.get_privacy_settings()
        except Exception:
            log.exception("não consegui ler a privacidade da conta")
            return None
        v = self._VALORES_PRIVACIDADE.get
        return {"last": v(c.LastSeen), "online": v(c.Online),
                "status": v(c.Status), "readreceipts": v(c.ReadReceipts),
                "groupadd": v(c.GroupAdd)}

    # "Manter conversas arquivadas" (Configuracoes do WhatsApp, Conversas) e um
    # ajuste do estado do aplicativo (`setting_unarchiveChats`, colecao
    # regular_low) que o neonize so repassa pelo aviso AppStateMutationEv, a
    # cada mutacao, inclusive no download completo da colecao. O valor visto
    # fica num arquivo da conta; o WhatsApp so guarda o ajuste depois que
    # alguem o muda, e sem ele o padrao e manter arquivadas.
    INDICE_MANTER_ARQUIVADAS = "setting_unarchiveChats"

    def _arquivo_manter_arquivadas(self):
        return os.path.join(self.pasta_sessoes, "%s-manter-arquivadas.json"
                            % self.conta.id)

    def _manter_arquivadas_visto(self):
        """True/False como o aviso do celular disse; None se nunca vimos."""
        try:
            with open(self._arquivo_manter_arquivadas(),
                      encoding="utf-8") as f:
                valor = json.load(f).get("manter")
            return valor if isinstance(valor, bool) else None
        except (OSError, ValueError):
            return None

    def _guardar_manter_arquivadas(self, manter):
        try:
            with open(self._arquivo_manter_arquivadas(), "w",
                      encoding="utf-8") as f:
                json.dump({"manter": bool(manter)}, f)
        except OSError:
            log.warning("não guardei o ajuste de manter arquivadas")

    def _ao_mutacao_de_estado(self, cliente, evento):
        """Todo aviso de mutacao do estado do aplicativo; so interessa o
        ajuste de manter arquivadas (no WhatsApp o campo diz se a conversa
        DESARQUIVA ao chegar mensagem: manter e o contrario) e as listas
        (etiquetas: label_edit cria, muda e apaga; label_jid poe e tira
        conversas)."""
        try:
            indice = list(evento.Index)
            if indice and indice[0] in ("label_edit", "label_jid"):
                self._ao_mutacao_de_lista(evento, indice)
                return
            if indice and indice[0] == "contact":
                self._ao_mutacao_de_contato(evento, indice)
                return
            if str(evento.Name) != "regular_low" or \
                    indice != [self.INDICE_MANTER_ARQUIVADAS]:
                return
            if evento.Remove:
                self._guardar_manter_arquivadas(True)   # volta ao padrao
                manter = True
            else:
                manter = not evento.Action.unarchiveChatsSetting \
                    .unarchiveChats
                self._guardar_manter_arquivadas(manter)
            log.info("manter conversas arquivadas, como o celular diz: %s%s",
                     "sim" if manter else "não",
                     " (baixando a coleção)" if evento.FromFullSync else "")
        except Exception:
            log.exception("erro ao tratar o aviso do estado do aplicativo")

    def _ao_mutacao_de_contato(self, evento, indice):
        """O celular salvou, renomeou ou apagou um contato: o nome da
        conversa muda na hora, sem esperar a proxima leitura da agenda. O
        nome dado aqui no Aurora Social (Contatos) continua valendo mais. Num
        download completo (varios de uma vez) a agenda e lida do armazem, nao
        daqui."""
        log.info("mutação de contato do celular: completa=%s, apagado=%s",
                 evento.FromFullSync, bool(evento.Remove))
        if evento.FromFullSync or len(indice) < 2:
            return
        acao = evento.Action.contactAction
        enderecos = {indice[1], acao.lidJID, acao.pnJID} - {""}
        for e in list(enderecos):
            try:
                usuario, servidor = jid_de_texto(e)
                outro = self._numero_do_jid(_jid_obj(usuario, servidor))                     if servidor == "lid" else self._lid_do_pn(
                        _jid_obj(usuario, servidor))
                if outro is not None and outro.User:
                    enderecos.add(jid_texto(outro))
            except Exception:
                pass
        nome = "" if evento.Remove else (acao.fullName or acao.firstName)
        if nome and parece_codigo(nome):
            nome = ""
        alteradas = []
        with self._trava:
            for e in enderecos:
                conv = self._conversas.get(e)
                if conv is None or conv.tipo != "privada" or                         self.banco.nome_de_contato(self.conta.id, e):
                    continue
                usuario, servidor = jid_de_texto(e)
                novo = nome or self._nome_contato(_jid_obj(usuario, servidor))
                if novo and novo != conv.nome:
                    conv.nome = novo
                    alteradas.append(conv)
        if alteradas:
            self.banco.salvar_conversas(alteradas)
            self._publicar_conversas()
            log.info("nome de contato mudou no celular (%d conversa%s)",
                     len(alteradas), "" if len(alteradas) == 1 else "s")

    # ------------------------------------------------------------ listas
    # As listas do WhatsApp sao etiquetas do estado do aplicativo: label_edit
    # [id] traz nome, tipo (5 = lista criada pela pessoa) e se foi apagada;
    # label_jid [id, conversa] diz se a conversa esta na lista. O neonize so
    # entrega o que muda; a lista inteira vem de um download completo, feito
    # uma vez por conta (e guardado em arquivo) quando a opcao esta ligada.
    TIPO_LISTA_DA_PESSOA = 5

    def _arquivo_listas(self):
        return os.path.join(self.pasta_sessoes, "%s-listas.json"
                            % self.conta.id)

    def _carregar_listas(self):
        if getattr(self, "_listas", None) is not None:
            return
        self._listas, self._listas_conversas = {}, {}
        self._listas_baixadas = False
        try:
            with open(self._arquivo_listas(), encoding="utf-8") as f:
                dado = json.load(f)
            self._listas = {str(k): v for k, v in dado["listas"].items()}
            self._listas_conversas = {
                str(k): set(v) for k, v in dado["conversas"].items()}
            # versao 2: arquivos anteriores podem estar incompletos
            self._listas_baixadas = bool(dado.get("baixadas")) and \
                dado.get("versao") == 2
        except (OSError, ValueError, KeyError, AttributeError):
            pass

    def _guardar_listas(self):
        try:
            with open(self._arquivo_listas(), "w", encoding="utf-8") as f:
                json.dump({"versao": 2, "listas": self._listas, "baixadas":
                           self._listas_baixadas,
                           "conversas": {k: sorted(v) for k, v in
                                         self._listas_conversas.items()}}, f)
        except OSError:
            log.warning("não guardei as listas do WhatsApp")

    def _ao_mutacao_de_lista(self, evento, indice):
        self._carregar_listas()
        id_ = str(indice[1]) if len(indice) > 1 else ""
        if not id_:
            return
        if indice[0] == "label_edit":
            a = evento.Action.labelEditAction
            if evento.Remove or a.deleted:
                self._listas.pop(id_, None)
                self._listas_conversas.pop(id_, None)
            else:
                self._listas[id_] = {"nome": a.name, "tipo": int(a.type),
                                     "ordem": int(a.orderIndex)}
        elif len(indice) > 2:
            conversas = self._listas_conversas.setdefault(id_, set())
            if evento.Remove or not \
                    evento.Action.labelAssociationAction.labeled:
                conversas.discard(indice[2])
            else:
                conversas.add(indice[2])
        if not evento.FromFullSync:
            self._guardar_listas()
        if getattr(self, "_listas_registradas", 0) < 12:
            self._listas_registradas = getattr(
                self, "_listas_registradas", 0) + 1
            log.info("lista do WhatsApp: %s %s%s (coleção %s)", indice[0],
                     "***" if indice[0] == "label_jid" else indice[1:],
                     " (download completo)" if evento.FromFullSync else "",
                     evento.Name)

    def ativar_listas(self, ligado):
        """Liga ou desliga o uso das listas. Ligado e conectado, baixa o
        estado completo uma vez por conta (em outra thread)."""
        self._listas_ativas = bool(ligado)
        if not ligado or not self._conectada or self.cliente is None:
            return
        self._carregar_listas()
        if self._listas_baixadas or getattr(self, "_baixando_listas", False):
            return
        self._baixando_listas = True

        def baixar():
            try:
                # as etiquetas vem na colecao "regular"; a regular_low deste
                # celular nao fecha o hash e nao e necessaria aqui
                self.cliente.fetch_app_state("regular", full_sync=True)
                time.sleep(2)           # os avisos chegam em outra thread
                self._listas_baixadas = True
                self._guardar_listas()
                log.info("listas do WhatsApp: %s", [
                    (d.get("nome"), d.get("tipo"), self._resumo_de_enderecos(
                        self._listas_conversas.get(i, ())))
                    for i, d in sorted((self._listas or {}).items())])
            except Exception as e:
                # nao tenta de novo ate a proxima sessao
                self._listas_baixadas = True
                log.warning("não baixei as listas do WhatsApp: %s: %s",
                            type(e).__name__, str(e)[:200])
            finally:
                self._baixando_listas = False
        threading.Thread(target=baixar, daemon=True,
                         name="baixar-listas").start()

    def _listas_da_pessoa(self):
        return sorted(
            ((i, d) for i, d in (self._listas or {}).items()
             if d.get("tipo") == self.TIPO_LISTA_DA_PESSOA and d.get("nome")),
            key=lambda x: (x[1].get("ordem", 0), x[1]["nome"].lower()))

    @staticmethod
    def _resumo_de_enderecos(enderecos):
        """Quantos enderecos de cada tipo (s.whatsapp.net, lid, g.us)."""
        contagem = {}
        for e in enderecos:
            servidor = e.split("@", 1)[-1]
            contagem[servidor] = contagem.get(servidor, 0) + 1
        return contagem

    def _com_o_outro_endereco(self, enderecos):
        """A conversa pode estar guardada aqui pelo telefone ou pelo endereco
        LID, e a lista pode dizer o outro: leva os dois."""
        mapa = getattr(self, "_enderecos_alternativos", None)
        if mapa is None:
            mapa = self._enderecos_alternativos = {}
        saida = set(enderecos)
        for e in enderecos:
            if e not in mapa:
                alt = ""
                try:
                    usuario, servidor = jid_de_texto(e)
                    if servidor == "lid":
                        pn = self._pn_do_lid(_jid_obj(usuario, servidor))
                        alt = jid_texto(pn) if pn is not None else ""
                    elif servidor == "s.whatsapp.net":
                        lid = self._lid_do_pn(_jid_obj(usuario, servidor))
                        alt = jid_texto(lid) if lid is not None else ""
                except Exception:
                    alt = ""
                if alt or self._conectada:
                    mapa[e] = alt         # sem conexao, tenta de novo depois
            if mapa.get(e):
                saida.add(mapa[e])
        return saida

    def pode_editar_pastas(self):
        return bool(getattr(self, "_listas_ativas", False))

    def definir_pasta(self, conversa_id, pasta_id, incluir):
        """Poe ou tira a conversa de uma lista: o aviso de estado label_jid
        [lista, conversa], colecao regular, versao 3, como o celular. Sem
        teste no celular ate o responsavel conferir."""
        if self.cliente is None or not self._conectada:
            return False, "Sem conexão com o WhatsApp."
        self._carregar_listas()
        pasta_id = str(pasta_id)
        usuario, servidor = jid_de_texto(conversa_id)
        formas = {conversa_id}
        if servidor == "s.whatsapp.net":
            lid = self._lid_do_pn(_jid_obj(usuario, servidor))
            if lid is not None and lid.User:
                formas.add("%s@%s" % (lid.User, lid.Server))
        elif servidor == "lid":
            pn = self._pn_do_lid(_jid_obj(usuario, servidor))
            if pn is not None and pn.User:
                formas.add("%s@%s" % (pn.User, pn.Server))
        # a forma que as listas ja usam para esta conversa (o iPhone guarda
        # a pessoa pelo LID); sem rastro, o LID se conhecido, senao o numero
        usadas = {e for v in self._listas_conversas.values() for e in v
                  if e in formas}
        if incluir:
            alvo = usadas or {next((f for f in sorted(formas)
                                    if f.endswith("@lid")),
                                   conversa_id)}
        else:
            alvo = (self._listas_conversas.get(pasta_id, set()) & formas) \
                or usadas or {conversa_id}
        try:
            from neonize.proto.Neonize_pb2 import MutationInfo, PatchInfo
            from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
                LabelAssociationAction, SyncActionValue)
            valor = SyncActionValue(
                labelAssociationAction=LabelAssociationAction(
                    labeled=bool(incluir)))
            patch = PatchInfo(
                Timestamp=time.time_ns(), Type=PatchInfo.REGULAR,
                Mutations=[MutationInfo(
                    Index=["label_jid", pasta_id, e], Version=3, Value=valor)
                    for e in sorted(alvo)])
            self._mandar_estado(patch)
        except ColecaoFora:
            return False, ("O WhatsApp não aceitou agora: o estado das "
                           "listas está fora de sincronia.")
        except Exception as e:
            log.warning("lista do WhatsApp não mudou: %s: %s",
                        type(e).__name__, str(e)[:120])
            return False, "O WhatsApp não aceitou a mudança da lista."
        conjunto = self._listas_conversas.setdefault(pasta_id, set())
        if incluir:
            conjunto |= alvo
        else:
            conjunto -= formas
        self._guardar_listas()
        log.info("lista do WhatsApp %s: conversa %s (%s)", pasta_id,
                 "incluída" if incluir else "tirada",
                 ", ".join(sorted({a.split("@")[1] for a in alvo})))
        return True, "Conversa %s a lista." % (
            "colocada na" if incluir else "tirada da")

    def pastas(self):
        if not getattr(self, "_listas_ativas", False):
            return []
        self._carregar_listas()
        return [(i, d["nome"], self._com_o_outro_endereco(
                    self._listas_conversas.get(i, ())))
                for i, d in self._listas_da_pessoa()]

    def _manter_arquivadas(self):
        """"keep"/"unarchive" para a caixa da privacidade, ou None. Sem ter
        visto o ajuste, baixa a coleção regular_low uma vez nesta sessao: se
        o baixou e o ajuste nao existe, vale o padrao do WhatsApp (manter)."""
        visto = self._manter_arquivadas_visto()
        if visto is None and not getattr(self, "_semeou_manter", False):
            self._semeou_manter = True
            try:
                self.cliente.fetch_app_state("regular_low", full_sync=True)
            except Exception as e:
                log.info("manter arquivadas: não baixei regular_low (%s: %s)",
                         type(e).__name__, e)
                return None
            for _ in range(20):          # o aviso chega em outra thread
                visto = self._manter_arquivadas_visto()
                if visto is not None:
                    break
                time.sleep(0.25)
            if visto is None:
                self._guardar_manter_arquivadas(True)     # nao existe: padrao
                visto = True
        if visto is None:
            return None
        return "keep" if visto else "unarchive"

    def _definir_manter_arquivadas(self, manter):
        """Manda o ajuste ao celular (REGULAR_LOW, versao 4, o mesmo do
        WhatsApp Web e do WinZapp). O envio roda sob o lock da sincronizacao
        da DLL; sem isso a colecao ficava fora de sincronia."""
        from neonize.proto.Neonize_pb2 import MutationInfo, PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            SyncActionValue, UnarchiveChatsSetting)
        patch = PatchInfo(
            Timestamp=time.time_ns(), Type=PatchInfo.REGULAR_LOW,
            Mutations=[MutationInfo(
                Index=[self.INDICE_MANTER_ARQUIVADAS], Version=4,
                Value=SyncActionValue(
                    unarchiveChatsSetting=UnarchiveChatsSetting(
                        unarchiveChats=not manter)))])
        self._mandar_estado(patch)
        self._guardar_manter_arquivadas(manter)
        log.info("manter conversas arquivadas enviado ao celular: %s",
                 "sim" if manter else "não")

    def definir_privacidade(self, campo, valor):
        if campo == "keeparchived":
            self._definir_manter_arquivadas(valor == "keep")
            return
        from neonize.utils.enum import PrivacySetting, PrivacySettingType
        self.cliente.set_privacy_setting(PrivacySettingType(campo),
                                         PrivacySetting(valor))

    def privacidade_status(self):
        if self.cliente is None or not self._conectada:
            return None
        try:
            itens = list(self.cliente.get_status_privacy())
        except Exception:
            log.info("não consegui ler quem vê o status")
            return None
        if not itens:
            return None
        padrao = next((i for i in itens if i.IsDefault), itens[0])
        tipo = {1: "contacts", 2: "blacklist", 3: "whitelist"}.get(
            padrao.Type, "contacts")
        return tipo, len(padrao.List)

    # ------------------------------------------------------------ perfil
    PODE_EDITAR_PERFIL = True

    def meu_perfil(self):
        if self.cliente is None or not self._conectada:
            raise ErroPerfil("A conta do WhatsApp não está conectada.")
        try:
            eu = self.cliente.get_me()
            perfil = {"nome": eu.PushName or ""}
        except Exception as e:
            log.exception("não consegui ler o perfil")
            raise ErroPerfil("Não consegui ler o seu perfil no WhatsApp.") \
                from e
        try:
            for u in self.cliente.get_user_info(eu.JID):
                perfil["recado"] = u.UserInfo.Status or ""
                break
        except Exception:
            # o recado nao veio: o campo aparece vazio e so muda se a pessoa
            # escrever algo
            log.info("sem o recado do próprio perfil")
            perfil["recado"] = ""
        return perfil

    def salvar_perfil(self, mudancas, foto=None):
        if self.cliente is None or not self._conectada:
            raise ErroPerfil("A conta do WhatsApp não está conectada.")
        passos = []
        if "nome" in mudancas:
            passos.append(("nome", lambda: self.cliente.set_profile_name(
                mudancas["nome"])))
        if "recado" in mudancas:
            passos.append(("recado", lambda: self.cliente.set_status_message(
                mudancas["recado"])))
        if foto:
            passos.append(("foto", lambda: self.cliente.set_profile_photo(
                foto)))
        feitos, erros = [], []
        for campo, fazer in passos:
            try:
                fazer()
                feitos.append(campo)
            except Exception as e:
                log.warning("perfil, %s: %s: %s", campo, type(e).__name__,
                            str(e)[:200])
                erros.append((campo, "o WhatsApp não aceitou (%s)."
                              % type(e).__name__))
        return feitos, erros

    # ------------------------------------------------------- bloqueados
    PODE_BLOQUEAR = True

    def _lista_de_bloqueio(self):
        """Os JIDs da lista de bloqueio da conta, como o servico os guarda."""
        if self.cliente is None or not self._conectada:
            raise ErroBloqueio("A conta do WhatsApp não está conectada.")
        try:
            return list(self.cliente.get_blocklist().JIDs)
        except Exception as e:
            log.exception("não consegui ler a lista de bloqueados")
            raise ErroBloqueio("Não consegui ler a lista de bloqueados do "
                               "WhatsApp.") from e

    def bloqueados(self):
        achados, vistos = [], set()
        for jid in self._lista_de_bloqueio():
            alvo = self._numero_do_jid(jid)
            id_ = jid_texto(alvo)
            if id_ in vistos:
                continue
            vistos.add(id_)
            telefone = "+" + alvo.User if alvo.Server == "s.whatsapp.net" \
                and alvo.User else ""
            achados.append((id_, self._nome_contato(jid), telefone))
        return achados

    def _jid_da_pessoa(self, conversa_id):
        if "@" not in conversa_id or conversa_id.endswith("@g.us"):
            raise ErroBloqueio("Só dá para bloquear pessoas.")
        usuario, servidor = jid_de_texto(conversa_id)
        return _jid_obj(usuario, servidor)

    def _entrada_da_lista(self, conversa_id):
        """O JID da lista de bloqueio que e dessa pessoa (o WhatsApp pode
        guardar o telefone ou o endereco LID), ou None."""
        alvo = jid_texto(self._numero_do_jid(self._jid_da_pessoa(conversa_id)))
        for jid in self._lista_de_bloqueio():
            if jid_texto(self._numero_do_jid(jid)) == alvo or \
                    jid_texto(jid) == conversa_id:
                return jid
        return None

    def esta_bloqueado(self, conversa_id):
        return self._entrada_da_lista(conversa_id) is not None

    def bloquear(self, conversa_id, bloquear=True):
        from neonize.utils.enum import BlocklistAction
        if bloquear:
            if self.cliente is None or not self._conectada:
                raise ErroBloqueio("A conta do WhatsApp não está conectada.")
            jid = self._numero_do_jid(self._jid_da_pessoa(conversa_id))
        else:
            # desbloqueia pelo endereco que consta na lista
            jid = self._entrada_da_lista(conversa_id)
            if jid is None:
                return
        try:
            self.cliente.update_blocklist(
                jid, BlocklistAction.BLOCK if bloquear
                else BlocklistAction.UNBLOCK)
        except Exception as e:
            log.exception("não consegui %s", "bloquear" if bloquear
                          else "desbloquear")
            raise ErroBloqueio(
                "O WhatsApp não aceitou %s a pessoa."
                % ("bloquear" if bloquear else "desbloquear")) from e

    def id_do_telefone(self, telefone):
        digitos = re.sub(r"\D", "", telefone or "")
        return digitos + "@s.whatsapp.net" if digitos else ""

    def confirmar_telefone(self, telefone):
        """(id, motivo) do telefone digitado, conferindo no WhatsApp quais
        formas estao registradas: no Brasil, muitos contatos antigos ficam
        sem o 9 depois do DDD e o envio para a forma errada falha com "no
        LID found". Com resposta clara: (id da forma registrada, "") ou
        ("", "nao esta no WhatsApp"). Sem conexao ou com erro na consulta,
        vale o que foi digitado, como antes."""
        digitos = re.sub(r"\D", "", telefone or "")
        formas = m.formas_do_telefone(digitos)
        if not formas or self.cliente is None or not self._conectada:
            return self.id_do_telefone(telefone), ""
        try:
            respostas = self.cliente.is_on_whatsapp(
                *["+" + f for f in formas])
        except Exception as e:
            log.info("não consegui conferir o telefone no WhatsApp: %s",
                     type(e).__name__)
            return self.id_do_telefone(telefone), ""
        registrados = {}
        for r in respostas:
            if r.IsIn and r.JID.User:
                consulta = re.sub(r"\D", "", r.Query)
                # a resposta pode trazer o endereco interno (LID), que nao e
                # telefone: nesse caso vale o telefone consultado (23/11: o
                # Aurora Social abriu a conversa como "+<LID de 15 digitos>")
                if getattr(r.JID, "Server", "s.whatsapp.net")                         != "s.whatsapp.net" and consulta:
                    # o LID nao diz qual forma (com ou sem o 9) esta
                    # registrada: o mapa LID -> telefone do WhatsApp diz
                    # (24/11: o Aurora Social abriu a conversa com os 13 digitos
                    # e o envio foi recusado, a conta era a de 12)
                    pn = self._pn_do_lid(r.JID)
                    real = getattr(pn, "User", "") if pn is not None and                         getattr(pn, "Server", "") == "s.whatsapp.net" else ""
                    if real.isdigit():
                        registrados[consulta] = real
                        log.info("a consulta do telefone (%d dígitos) voltou "
                                 "com endereço interno; o telefone "
                                 "registrado tem %d dígitos", len(consulta),
                                 len(real))
                    else:
                        registrados[consulta] = consulta
                        log.info("a consulta do telefone voltou com endereço "
                                 "interno (%s, %d dígitos) sem telefone "
                                 "correspondente; vale o telefone consultado "
                                 "(%d dígitos)", r.JID.Server,
                                 len(r.JID.User), len(consulta))
                    # 27/11: o envio a "<telefone>@s.whatsapp.net" de quem
                    # nao esta salvo falha com "no LID found"; o endereco
                    # interno que a consulta devolveu serve de destino
                    for chave in {consulta, registrados[consulta]}:
                        self.__dict__.setdefault("_lids_consultados", {})[
                            chave] = (r.JID.User, r.JID.Server)
                else:
                    registrados[consulta] = r.JID.User
        for f in formas:                      # a digitada vale primeiro
            if f in registrados:
                if f != digitos:
                    log.info("telefone registrado na outra forma "
                             "(com ou sem o 9 depois do DDD)")
                return registrados[f] + "@s.whatsapp.net", ""
        if registrados:                       # a Query veio em outra forma
            return next(iter(registrados.values())) + "@s.whatsapp.net", ""
        return "", "Este número não está registrado no WhatsApp."

    def contatos_da_conta(self):
        """[(id, nome, telefone)] da agenda sincronizada com a conta (os
        contatos salvos no celular ou so no WhatsApp). Leitura local."""
        achados = []
        for c in self._contatos().get_all_contacts():
            nome = c.Info.FullName or c.Info.FirstName
            if not nome or parece_codigo(nome):
                continue
            alvo = self._numero_do_jid(c.JID)
            if alvo.Server != "s.whatsapp.net" or not alvo.User:
                continue
            achados.append((jid_texto(alvo), nome, "+" + alvo.User))
        return achados

    def nome_de_participante(self, participante_id):
        """Nome de quem recebeu, abriu ou reproduziu uma mensagem, para os
        detalhes: agenda, nome de perfil visto nas mensagens (por qualquer
        endereco da pessoa) e mensagens guardadas, sem consultar a rede (a
        lista pode ter centenas de pessoas). Telefone se nada acha; vazio se
        so ha o codigo interno."""
        if self.cliente is None or "@" not in (participante_id or ""):
            return ""
        try:
            nome = self._dados_mencao(participante_id, rede=False).get(
                "nome") or ""
        except Exception:
            return ""
        usuario = jid_de_texto(participante_id)[0]
        return "" if nome in (SEM_NOME, usuario) else nome

    def _lembrar_apelido(self, jid, pushname, alternativo=None):
        """Guarda o nome de perfil que veio numa mensagem, sob o endereco
        original (LID ou telefone), sob o telefone e sob o segundo endereco
        que a propria mensagem informa (`alternativo`: o telefone de quem
        aparece como LID, ou o contrario), para as mencoes."""
        try:
            self._apelidos[jid_texto(jid)] = pushname
            if alternativo is not None and alternativo.User:
                self._aprender_par(jid, alternativo)
                self._apelidos[jid_texto(alternativo)] = pushname
            alvo = self._numero_do_jid(jid)
            if alvo is not jid:
                self._apelidos.setdefault(jid_texto(alvo), pushname)
        except Exception:
            log.info("não consegui guardar um nome de perfil")

    def _aprender_par(self, a, b):
        """Dois enderecos da mesma pessoa (LID e telefone), na ordem que for:
        vale para as proximas buscas, mesmo sem a consulta ao WhatsApp."""
        lid = a if a.Server == "lid" else b if b.Server == "lid" else None
        pn = a if a.Server == "s.whatsapp.net" else \
            b if b.Server == "s.whatsapp.net" else None
        if lid is not None and pn is not None and lid.User and pn.User:
            self._lid_para_numero.setdefault(jid_texto(lid), jid_texto(pn))

    def formas_do_endereco(self, id_):
        try:
            return self._formas_do_endereco(id_)
        except Exception:
            log.info("não consegui ler os endereços de um participante")
            return {id_}

    def _formas_do_endereco(self, jid_txt):
        """Todos os enderecos conhecidos da mesma pessoa: o dado, o telefone
        e os LIDs. As mensagens de grupo guardam quem enviou por um deles e a
        mencao vem por outro."""
        formas = {jid_txt}
        usuario, servidor = jid_de_texto(jid_txt)
        jid = _jid_obj(usuario, servidor)
        try:
            alvo = self._numero_do_jid(jid)
            formas.add(jid_texto(alvo))
        except Exception:
            alvo = jid
        for lid, pn in list(self._lid_para_numero.items()):
            if lid in formas or pn in formas:
                formas.update((lid, pn))
        if alvo.Server == "s.whatsapp.net":
            lid = self._lid_do_pn(alvo)
            if lid is not None and lid.User:
                formas.add(jid_texto(lid))
        return {f for f in formas if f and not f.startswith("@")}

    def _aprender_do_grupo(self, grupo):
        """Le a lista de participantes do grupo: o WhatsApp informa o
        telefone de quem aparece so como LID e, em alguns grupos, o nome.
        No maximo uma consulta por grupo a cada 10 minutos."""
        agora = time.time()
        if agora - self._grupos_lidos.get(grupo, 0) < 600:
            return
        self._grupos_lidos[grupo] = agora
        usuario, servidor = jid_de_texto(grupo)
        info = self.cliente.get_group_info(_jid_obj(usuario, servidor))
        for p in info.Participants:
            lid, pn = jid_texto(p.LID), jid_texto(p.PhoneNumber)
            if p.LID.User and p.PhoneNumber.User:
                self._lid_para_numero.setdefault(lid, pn)
            if p.DisplayName and not parece_codigo(p.DisplayName):
                for chave in (lid, pn, jid_texto(p.JID)):
                    if chave and chave != "@":
                        self._apelidos.setdefault(chave, p.DisplayName)

    def _nome_verificado_de(self, jid):
        """Nome verificado de uma empresa, pela consulta de usuario."""
        try:
            for u in self.cliente.get_user_info(jid):
                nome = u.UserInfo.VerifiedName.Details.verifiedName
                if nome:
                    return nome
        except Exception:
            log.info("sem nome verificado para uma menção")
        return ""

    def _dados_mencao(self, jid_txt, grupo="", rede=True):
        """{'nome', 'id', 'telefone'} de quem foi mencionado (com cache).
        Um resultado so com o telefone nao fica no cache: o nome de perfil
        pode chegar depois, numa mensagem da pessoa.

        Fontes, em ordem: agenda, nome de perfil visto nas mensagens e no
        historico, lista de participantes do grupo, mensagens guardadas e
        nome verificado de empresa."""
        achado = self._cache_mencoes.get(jid_txt)
        if achado is not None:
            return achado
        usuario, servidor = jid_de_texto(jid_txt)

        formas = []

        def apelido():
            for f in (formas or [jid_txt]):
                if self._apelidos.get(f):
                    return self._apelidos[f]
            return ""

        def resolver():
            jid = self._numero_do_jid(_jid_obj(usuario, servidor))
            tel = "+" + jid.User if jid.Server == "s.whatsapp.net" else ""
            nome = self._nome_contato(jid, apelido()) or usuario
            return jid, tel, nome

        def sem_nome(nome, tel):
            return nome in (tel, SEM_NOME, usuario)
        jid, telefone, nome = resolver()
        if sem_nome(nome, telefone):
            # a pessoa pode ter falado por outro endereco dela (LID ou
            # telefone): procura o nome por todos
            formas.extend(sorted(self._formas_do_endereco(jid_txt)))
            jid, telefone, nome = resolver()
        if sem_nome(nome, telefone) and grupo and rede:
            try:
                self._aprender_do_grupo(grupo)
                jid, telefone, nome = resolver()
            except Exception:
                log.info("não consegui ler os participantes do grupo")
        if sem_nome(nome, telefone):
            try:
                guardado = self.banco.nome_do_remetente(
                    self.conta.id, set(formas) | {jid_txt, jid_texto(jid)})
            except Exception:
                guardado = ""
            nome = guardado or nome
        if rede and sem_nome(nome, telefone):
            nome = self._nome_verificado_de(jid) or nome
        achado = {"nome": nome, "id": jid_texto(jid), "telefone": telefone}
        if not sem_nome(nome, telefone):
            self._cache_mencoes[jid_txt] = achado
        return achado

    def _enriquecer_mencoes(self, msg, rede=True):
        """Poe nome, telefone e id em cada @ e troca '@numero' por '@nome'
        no texto da mensagem. `rede=False` (historico) nao consulta o
        WhatsApp: um pacote de 5000 mensagens levou 413 s por isso."""
        extras = m.extras_de(msg)
        if not extras["mencoes"]:
            return
        texto = msg.texto
        for men in extras["mencoes"]:
            if not men.get("jid") or men.get("nome"):
                continue
            try:
                men.update(self._dados_mencao(men["jid"], msg.conversa_id,
                                              rede=rede))
            except Exception:
                log.exception("erro ao achar o nome de uma menção")
                continue
            usuario = jid_de_texto(men["jid"])[0]
            nome = men["nome"]
            texto = re.sub(r"@%s(?!\d)" % re.escape(usuario),
                           lambda _: "@" + nome, texto)
        msg.texto = texto
        m.guardar_extras(msg, extras["links"], extras["botoes"],
                         extras["mencoes"], extras["acoes"],
                         extras["original"])

    def meus_ids(self):
        """Telefone e LID desta conta; vazio sem conexao."""
        if self.cliente is None:
            return ()
        try:
            eu = self.cliente.get_me()
            return tuple({eu.JID.User, eu.LID.User} - {""})
        except Exception:
            return ()

    def _cita_voce(self, msg):
        """A mensagem menciona (@) esta conta, pelo telefone ou pelo LID, ou
        menciona todos do grupo ("@all")?"""
        if nucleo_mencoes.menciona_todos(msg.texto):
            return True
        mencoes = m.extras_de(msg)["mencoes"]
        meus = self.meus_ids() if mencoes else ()
        if not meus:
            return False
        return any(jid_de_texto(men.get("jid") or "")[0] in meus
                   for men in mencoes)

    def _responde_a_mim(self, msg):
        """A mensagem de grupo responde a uma mensagem minha?"""
        if not msg.resposta_a:
            return False
        try:
            return any(x.minha for x in self.banco.mensagens_por_id(
                msg.conta_id, [msg.resposta_a], msg.conversa_id))
        except Exception:
            return False

    @staticmethod
    def _mencao_sem_nome(men):
        nome = men.get("nome") or ""
        return not nome or nome.startswith("+") or nome == SEM_NOME or \
            nome == jid_de_texto(men.get("jid") or "")[0]

    def _reavaliar_mencoes(self, msgs, maximo=300):
        """Mensagens guardadas cuja mencao ficou so com o telefone: o nome
        pode ter sido aprendido depois (a pessoa falou, o grupo foi lido).
        Tenta de novo e regrava o que mudou. Devolve as que mudaram. Quem
        continua sem nome so e procurado de novo depois de 10 minutos (cada
        procura pode ir a rede)."""
        mudaram, tentativas = [], 0
        agora = time.time()
        for x in msgs:
            extras = m.extras_de(x)
            pendentes = [
                men for men in extras["mencoes"] if men.get("jid") and (
                    self._mencao_sem_nome(men) or re.search(
                        r"@%s(?!\d)" % re.escape(jid_de_texto(men["jid"])[0]),
                        x.texto))]
            if not pendentes:
                continue
            texto, alterou = x.texto, False
            for men in pendentes:
                if tentativas >= maximo:
                    break
                if agora - self._mencoes_tentadas.get(men["jid"], 0) < 600:
                    continue
                tentativas += 1
                antigo = men.get("nome") or ""
                try:
                    achado = self._dados_mencao(men["jid"], x.conversa_id)
                except Exception:
                    log.exception("erro ao achar o nome de uma menção")
                    continue
                novo = achado.get("nome") or ""
                if not novo or self._mencao_sem_nome({**men, **achado}):
                    self._mencoes_tentadas[men["jid"]] = agora
                    continue
                self._mencoes_tentadas.pop(men["jid"], None)
                men.update(achado)
                usuario = jid_de_texto(men["jid"])[0]
                for velho in {antigo, "+" + usuario, usuario}:
                    if velho:
                        texto = re.sub(r"@%s(?!\d)" % re.escape(velho),
                                       lambda _: "@" + novo, texto)
                alterou = True
            if alterou:
                x.texto = texto
                m.guardar_extras(x, extras["links"], extras["botoes"],
                                 extras["mencoes"], extras["acoes"],
                                 extras["original"])
                mudaram.append(x)
        if mudaram:
            self.banco.salvar_mensagens(mudaram)
        return mudaram

    def _rever_mencoes_do_grupo(self, conversa_id):
        """Em segundo plano, depois de abrir um grupo: corrige as mencoes
        que ficaram so com o telefone e avisa a tela de cada mensagem que
        mudou."""
        try:
            if self.cliente is None or not self._conectada:
                return
            msgs = self.banco.mensagens(self.conta.id, conversa_id, 1000)
            for x in self._reavaliar_mencoes(msgs):
                self.barramento.publicar(ev.MensagemAtualizada(
                    self.conta.id, conversa_id, x, "mencao"))
        except Exception:
            log.exception("erro ao rever as menções")

    def _conversa(self, conversa_id, chat, pushname, grupo, data):
        canal = chat.Server == "newsletter"
        criada = False
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None:
                if grupo:
                    nome = "Grupo"
                elif canal:
                    nome = CANAL_SEM_NOME
                else:
                    nome = self._nome_contato(chat, pushname)
                conv = m.Conversa(self.conta.id, conversa_id, nome,
                                  self.servico,
                                  "grupo" if grupo else (
                                      "canal" if canal else "privada"),
                                  data=data,
                                  # seguro por padrao: _buscar_nome_canal
                                  # libera se a conta administra ou e dona
                                  somente_leitura=canal)
                self._conversas[conversa_id] = conv
                criada = True
            elif not grupo and not canal and (
                    parece_codigo(conv.nome) or conv.nome == SEM_NOME or
                    conv.nome.startswith("+") or
                    (self.conta.nome and conv.nome == self.conta.nome)):
                # so com codigo, sem nome ou so com o telefone: tenta de novo
                conv.nome = self._nome_contato(chat, pushname)
            elif conversa_id == MUSE and conv.nome != NOME_DO_MUSE and \
                    not self.banco.nome_de_contato(self.conta.id, MUSE,
                                                   MUSE):
                # conversa que ja existia com o nome "Meta AI"
                conv.nome = NOME_DO_MUSE
                self.banco.salvar_conversas([conv])
            if grupo and conv.nome == "Grupo" and \
                    conversa_id not in self._nomes_grupo_pedidos:
                self._nomes_grupo_pedidos.add(conversa_id)
                self._fila.put(lambda: self._buscar_nome_grupo(conversa_id,
                                                               chat))
            if not grupo and not canal and (
                    conv.nome.startswith("+") or conv.nome == SEM_NOME) and \
                    conversa_id not in self._nomes_empresa_pedidos:
                # so o telefone: pergunta ao WhatsApp se e uma empresa
                self._nomes_empresa_pedidos.add(conversa_id)
                self._fila.put(lambda: self._buscar_nome_empresa(
                    conversa_id, chat))
            if canal and (conv.nome == CANAL_SEM_NOME or
                          parece_codigo(conv.nome)) and \
                    conversa_id not in self._nomes_grupo_pedidos:
                self._nomes_grupo_pedidos.add(conversa_id)
                self._fila.put(lambda: self._buscar_nome_canal(conversa_id,
                                                               chat))
        if criada and not canal and self._conectada:
            # conversa recriada (por exemplo depois de apagada no celular):
            # ja nasce com o silencio, a fixacao e o arquivamento do celular,
            # sem esperar a conferencia periodica
            try:
                self._ler_ajustes(conv)
            except Exception:
                log.debug("ajustes da conversa nova nao lidos", exc_info=True)
        return conv

    def _buscar_nome_empresa(self, conversa_id, chat):
        self._consultar_empresas([conversa_id])

    def _consultar_empresas(self, ids):
        """Nome verificado de empresa, pedido ao WhatsApp em lotes (roda na
        fila). So para conversas que ainda tem apenas o telefone."""
        for inicio in range(0, len(ids), 40):
            lote = ids[inicio:inicio + 40]
            jids = {}
            for cid in lote:
                usuario, servidor = jid_de_texto(cid)
                jids[cid] = self._numero_do_jid(_jid_obj(usuario, servidor))
            try:
                achados = self.cliente.get_user_info(*jids.values())
            except Exception:
                log.info("não consegui consultar o nome de %d conversas",
                         len(lote))
                continue
            # A whatsmeow guarda o nome verificado no cadastro de contatos
            # (BusinessName) ao receber a resposta, mas nao o devolve em
            # UserInfo: por isso o nome e lido do cadastro depois da consulta.
            por_usuario = {}
            for x in achados:
                try:
                    por_usuario[x.JID.User] = \
                        x.UserInfo.VerifiedName.Details.verifiedName
                except Exception:
                    pass
            for cid, jid in jids.items():
                if por_usuario.get(jid.User):
                    continue
                usuario, servidor = jid_de_texto(cid)
                for tentativa in (jid, _jid_obj(usuario, servidor)):
                    try:
                        info = self._contatos().get_contact(tentativa)
                    except Exception:
                        continue
                    if info.BusinessName:
                        por_usuario[jid.User] = info.BusinessName
                        break
            log.info("consulta de empresa: %d conversas, %d com nome "
                     "verificado", len(lote),
                     sum(1 for n in por_usuario.values() if n))
            mudou = []
            with self._trava:
                for cid, jid in jids.items():
                    nome = por_usuario.get(jid.User, "")
                    conv = self._conversas.get(cid)
                    if not nome or parece_codigo(nome) or conv is None or \
                            not (conv.nome.startswith("+") or
                                 conv.nome == SEM_NOME):
                        continue
                    conv.nome = nome
                    mudou.append(conv)
            if mudou:
                self.banco.salvar_conversas(mudou)
                self._publicar_conversas()

    def _buscar_nome_canal(self, conversa_id, chat):
        try:
            info = self.cliente.get_newsletter_info(chat)
        except Exception:
            log.info("não consegui os dados de um canal")
            return
        nome = info.ThreadMeta.Name.Text
        # 3=administrador, 4=dono: so esses escrevem no canal
        sou_admin = int(info.ViewerMeta.Role) in (3, 4)
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None:
                return
            mudou = False
            if nome and conv.nome != nome:
                conv.nome = nome
                mudou = True
            if conv.somente_leitura == sou_admin:
                conv.somente_leitura = not sou_admin
                mudou = True
        if not mudou:
            return
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()

    # ------------------------------------------------------------ presenca
    def observar_presenca(self, conversa_id):
        """Online, visto por ultimo e "digitando": o WhatsApp so manda isso
        a quem esta disponivel (e quem esconde o proprio status tambem nao
        ve o dos outros). A conta fica disponivel so enquanto uma conversa
        esta aberta; por isso fechar a conversa volta ao normal."""
        if conversa_id.endswith(("@newsletter", "@broadcast")) or \
                conversa_id.startswith(PREFIXO_STATUS):
            return
        self._fila.put(lambda: self._assinar_presenca(conversa_id))

    def parar_presenca(self, conversa_id):
        self._fila.put(lambda: self._largar_presenca(conversa_id))

    def _assinar_presenca(self, cid):
        if self.cliente is None or not self._conectada:
            return
        from neonize.utils.enum import Presence
        self._observadas = {}       # so uma conversa aberta por vez
        self._presenca_cid = cid
        try:
            self._ficar_disponivel()
            self._membros_do_grupo = {}
            self._online_do_grupo = set()
            if not cid.endswith("@g.us"):
                jid = self._jid(cid)
                for forma in self._formas_da_pessoa(jid):
                    self._observadas[forma] = cid
                self.cliente.subscribe_presence(jid)
            else:
                threading.Thread(target=self._assinar_membros, args=(cid,),
                                 daemon=True, name="online-do-grupo").start()
        except Exception as e:
            log.warning("não consegui observar a presença: %r", e)

    LIMITE_ONLINE_DO_GRUPO = 300

    def _assinar_membros(self, cid):
        """Grupo aberto: o WhatsApp nao diz quantos estao online; so manda a
        presenca de quem a gente assina. Assina os membros (ate o limite),
        aos poucos, e cada resposta atualiza a contagem do titulo."""
        try:
            usuario, servidor = jid_de_texto(cid)
            info = self.cliente.get_group_info(_jid_obj(usuario, servidor))
            eu = self.cliente.get_me()
            meus = {eu.JID.User, eu.LID.User} - {""}
            membros = {}
            alvos = []
            for p in info.Participants:
                formas = [x for x in (p.JID, p.PhoneNumber, p.LID) if x.User]
                if not formas or meus & {x.User for x in formas}:
                    continue
                pessoa = jid_texto(formas[0])
                for x in formas:
                    membros[jid_texto(x)] = pessoa
                alvos.append(next((x for x in formas
                                   if x.Server == "s.whatsapp.net"),
                                  formas[0]))
            if self._presenca_cid != cid:
                return
            self._membros_do_grupo = membros
            for jid in alvos[:self.LIMITE_ONLINE_DO_GRUPO]:
                if self._presenca_cid != cid or self._parar.is_set() or \
                        not self._conectada:
                    return
                try:
                    self.cliente.subscribe_presence(jid)
                except Exception as e:
                    log.info("não consegui assinar um membro do grupo: %r", e)
                time.sleep(online.PAUSA_ENTRE_PESSOAS_S)
        except Exception as e:
            log.info("não consegui ler os membros online do grupo: %r", e)

    def _presenca_de_membro(self, jid, online_agora):
        """A presenca e de um membro do grupo aberto? Atualiza a contagem e
        avisa a tela. Devolve True se era."""
        pessoa = self._membros_do_grupo.get(jid_texto(jid))
        cid = self._presenca_cid
        if pessoa is None or not cid:
            return False
        antes = len(self._online_do_grupo)
        if online_agora:
            self._online_do_grupo.add(pessoa)
        else:
            self._online_do_grupo.discard(pessoa)
        if len(self._online_do_grupo) != antes or not online_agora:
            self.barramento.publicar(ev.OnlineDoGrupo(
                self.conta.id, cid, len(self._online_do_grupo)))
        return True

    def _ficar_disponivel(self):
        """Marca a conta como disponivel (o servidor so manda a presenca dos
        outros a quem esta disponivel)."""
        from neonize.utils.enum import Presence
        if not self._disponivel:
            self.cliente.send_presence(Presence.AVAILABLE)
            self._disponivel = True

    def _formas_da_pessoa(self, jid):
        """O endereco assinado e o outro da mesma pessoa (telefone <-> LID):
        o servidor responde a presenca com o endereco que quiser, e sem casar
        os dois o titulo da janela e a lista de contatos online nunca
        recebiam a resposta (logs de 05/12/2026: 100% sem par)."""
        formas = [jid_texto(jid)]
        try:
            if jid.Server == "s.whatsapp.net":
                outro = self._lid_do_pn(jid)
                if outro is not None and outro.User:
                    formas.append(jid_texto(outro))
            elif jid.Server == "lid":
                outro = self._pn_do_lid(jid)
                if outro is not None and outro.User:
                    formas.append(jid_texto(outro))
        except Exception:
            pass
        return formas

    def _largar_presenca(self, cid):
        if self._presenca_cid != cid:
            return                  # ja abriram outra conversa
        self._presenca_cid = None
        self._observadas = {}
        self._membros_do_grupo = {}
        self._online_do_grupo = set()
        self._reavaliar_disponibilidade()

    def _precisa_disponivel(self):
        """A conta precisa aparecer online? Com uma conversa aberta, durante a
        verificacao de contatos online ou, com o aviso de "ficou online"
        ligado, enquanto a janela esta em uso."""
        return bool(self._presenca_cid) or self._varrendo or \
            self._janela_usada

    def _reavaliar_disponibilidade(self):
        """Volta a conta ao normal quando nada mais pede presenca (o celular
        so toca se o computador nao aparece online)."""
        if self.cliente is None or not self._conectada or \
                not self._disponivel or self._precisa_disponivel():
            return
        from neonize.utils.enum import Presence
        try:
            self.cliente.send_presence(Presence.UNAVAILABLE)
        except Exception as e:
            log.warning("não consegui voltar a presença ao normal: %r", e)
        self._disponivel = False

    def _id_observado(self, jid):
        return self._observadas.get(jid_texto(jid)) or \
            self._varridas.get(jid_texto(jid)) or self._id_da_conversa(jid)

    # ---- contatos online
    PRESENCA_DE_CONTATOS = True

    def contatos_salvos_ids(self):
        try:
            return {i for i, _, _ in self.contatos_da_conta()}
        except Exception as e:
            log.warning("não consegui ler os contatos salvos: %r", e)
            return set()

    def pessoas_dos_grupos(self):
        """[(id, nome, nome do grupo)]: as pessoas dos grupos de que participo
        (com telefone conhecido), menos eu. Leitura local; pode demorar com
        muitos grupos, por isso a janela chama fora da tela."""
        if self.cliente is None or not self._conectada:
            return []
        meu = {re.sub(r"\D", "", self.conta.telefone or "")} - {""}
        try:
            eu = self.cliente.get_me()
            meu |= {eu.JID.User, eu.LID.User} - {""}
        except Exception:
            pass
        achadas, vistas = [], set()
        for g in self.cliente.get_joined_groups():
            grupo = g.GroupName.Name or "Grupo"
            for p in g.Participants:
                alvo = self._numero_do_jid(p.JID)
                if alvo.Server != "s.whatsapp.net" or not alvo.User or \
                        alvo.User in meu or p.JID.User in meu:
                    continue
                id_ = jid_texto(alvo)
                if id_ in vistas:
                    continue
                vistas.add(id_)
                nome = self.nome_de_participante(id_) or "+" + alvo.User
                achadas.append((id_, nome, grupo))
        return achadas

    def verificar_presenca(self, ids):
        self.cancelar_verificacao()
        ids = [i for i in dict.fromkeys(ids) if i.endswith("@s.whatsapp.net")]
        if not ids or self.cliente is None or not self._conectada:
            self.barramento.publicar(ev.ProgressoPresenca(
                self.conta.id, 0, 0, True))
            return
        parar = threading.Event()
        self._cancelar_varredura = parar
        self._varrendo = True
        threading.Thread(target=self._verificar, args=(ids, parar),
                         daemon=True, name="presenca-whatsapp").start()

    def cancelar_verificacao(self):
        self._cancelar_varredura.set()

    def _verificar(self, ids, parar):
        from neonize.utils.enum import Presence
        total, feitas = len(ids), 0
        self._presencas_recebidas = self._presencas_sem_par = 0
        disponivel_antes = self._disponivel
        try:
            try:
                self._ficar_disponivel()
            except Exception as e:
                log.warning("não consegui ficar disponível: %r", e)
            for cid in ids:
                if parar.is_set() or self._parar.is_set() or \
                        not self._conectada:
                    break
                try:
                    jid = self._jid(cid)
                    for forma in self._formas_da_pessoa(jid):
                        self._varridas[forma] = cid
                    self.cliente.subscribe_presence(jid)
                except Exception as e:
                    log.warning("não consegui verificar uma pessoa: %r", e)
                feitas += 1
                if feitas % 5 == 0 or feitas == total:
                    self.barramento.publicar(ev.ProgressoPresenca(
                        self.conta.id, feitas, total))
                parar.wait(online.PAUSA_ENTRE_PESSOAS_S)
            # as ultimas respostas ainda estao a caminho
            parar.wait(online.ESPERA_FINAL_S)
        finally:
            log.info("verificação de presença: %d pessoas assinadas, %d "
                     "respostas recebidas (%d de endereço não reconhecido); "
                     "disponível antes=%s, conversa aberta=%s, janela em uso=%s",
                     feitas, self._presencas_recebidas,
                     self._presencas_sem_par, disponivel_antes,
                     bool(self._presenca_cid), self._janela_usada)
            if self._cancelar_varredura is parar:
                self._varrendo = False
            self.barramento.publicar(ev.ProgressoPresenca(
                self.conta.id, feitas, total, True))
            self._reavaliar_disponibilidade()
            self._reassinar_conversa_aberta()

    def _reassinar_conversa_aberta(self):
        """A verificacao assina dezenas de pessoas; o servidor pode deixar de
        mandar o "visto por ultimo" da conversa aberta. Assina de novo."""
        cid = self._presenca_cid
        if not cid or cid.endswith("@g.us") or self.cliente is None or \
                not self._conectada:
            return
        try:
            self.cliente.subscribe_presence(self._jid(cid))
        except Exception as e:
            log.warning("não consegui reassinar a presença: %r", e)

    def janela_em_uso(self, em_uso):
        """Com o aviso de "ficou online" ligado, a conta aparece online so
        enquanto a janela esta em uso; ao sair dela, 20 segundos depois volta
        ao normal para o celular tocar."""
        self._janela_gen += 1
        gen = self._janela_gen
        if em_uso:
            self._janela_usada = True
            return
        def largar():
            if gen == self._janela_gen:
                self._janela_usada = False
                self._reavaliar_disponibilidade()
        t = threading.Timer(20, lambda: self._fila.put(largar))
        t.daemon = True
        t.start()

    def _ao_presenca(self, cliente, e):
        """Online ou visto por ultimo da pessoa da conversa aberta."""
        try:
            if self._membros_do_grupo and self._presenca_de_membro(
                    e.From, not e.Unavailable) and \
                    jid_texto(e.From) not in self._varridas:
                return
            cid = self._id_observado(e.From)
            self._presencas_recebidas += 1
            if jid_texto(e.From) not in self._varridas and                     jid_texto(e.From) not in self._observadas:
                self._presencas_sem_par += 1
                if self._presencas_sem_par <= 3:
                    log.info("presença de endereço não reconhecido: "
                             "servidor=%s, %d dígitos, resolvido=%s",
                             e.From.Server, len(e.From.User),
                             cid.endswith("@s.whatsapp.net"))
            if e.Unavailable:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "offline",
                    quando=_ultima_vez(e.LastSeen)))
            else:
                self.barramento.publicar(ev.Presenca(
                    self.conta.id, cid, "online"))
        except Exception:
            log.exception("erro ao tratar a presença")

    def _ao_digitando(self, cliente, e):
        try:
            origem = e.MessageSource
            cid = self._id_observado(origem.Chat)
            grupo = origem.Chat.Server == "g.us"
            quem = ""
            if grupo:
                quem = self._apelidos.get(jid_texto(origem.Sender), "")
            if e.State == 1:     # COMPOSING
                estado = "gravando" if e.Media == 2 else "digitando"
            else:
                estado = "parou"
            self.barramento.publicar(ev.Presenca(
                self.conta.id, cid, estado, quem=quem))
        except Exception:
            log.exception("erro ao tratar o aviso de digitando")

    def adotar_conversa(self, conv):
        """Uma conversa criada pela tela (grupo irmao de uma comunidade, grupo
        em comum) passa a ser conhecida do provedor: sem isso a conferencia
        de quem pode escrever nela nao tinha onde gravar o resultado."""
        with self._trava:
            self._conversas.setdefault(conv.id, conv)

    def conversa_aberta(self, conversa_id):
        if conversa_id.endswith("@g.us"):
            self._fila.put(lambda: self._conferir_escrita(conversa_id))
            self._fila.put(lambda: self._completar_autores(conversa_id))

    def _completar_autores(self, cid):
        """Mensagens de grupo (do historico, sobretudo) de gente que so
        aparece como LID ficam sem autor: acha o nome pela agenda, pelos
        nomes vistos e pela lista de participantes do grupo, grava e avisa a
        tela."""
        try:
            if self.cliente is None or not self._conectada:
                return
            sem = {x.remetente for x in self.banco.mensagens(
                self.conta.id, cid, 3000)
                if not x.minha and not x.autor and x.remetente}
            if not sem:
                return
            try:
                self._aprender_do_grupo(cid)
            except Exception:
                log.info("não consegui ler os participantes do grupo")
            nomes = {}
            for rem in sem:
                nome = self.nome_de_participante(rem)
                if not nome:
                    continue
                formas = {rem} | set(self._formas_do_endereco(rem))
                if self.banco.renomear_autor(self.conta.id, formas, nome):
                    nomes[rem] = nome
            if nomes:
                log.info("autores achados para %d participantes de um grupo",
                         len(nomes))
                self.barramento.publicar(ev.AutoresAtualizados(
                    self.conta.id, cid, nomes))
        except Exception:
            log.exception("erro ao completar os autores do grupo")

    def _conferir_escrita(self, cid, forcar=False):
        """Grupo so de administradores em que nao sou admin, ou grupo de que
        saí ou fui removido: a conversa passa a ser so de leitura."""
        agora = time.time()
        if self.cliente is None or not self._conectada or (
                not forcar and agora - self._escrita_conferida.get(cid, 0)
                < 300):
            return
        self._escrita_conferida[cid] = agora
        usuario, servidor = jid_de_texto(cid)
        try:
            info = self.cliente.get_group_info(_jid_obj(usuario, servidor))
        except Exception as e:
            texto = str(e).lower()
            if "403" in texto or "not-authorized" in texto or \
                    "forbidden" in texto or "not in" in texto:
                self._marcar_escrita(cid, False)       # nao participo mais
            return
        pode = True
        da_comunidade = _de_comunidade(info)
        if info.GroupAnnounce.IsAnnounce or da_comunidade:
            eu = self.cliente.get_me()
            meus = {eu.JID.User, eu.LID.User} - {""}
            achei = False
            for p in info.Participants:
                if meus & {p.JID.User, p.LID.User, p.PhoneNumber.User}:
                    achei = True
                    pode = (not info.GroupAnnounce.IsAnnounce) or bool(
                        p.IsAdmin or p.IsSuperAdmin)
                    break
            # nao achar a conta na lista NAO prova que nao participo (a lista
            # pode vir incompleta ou so com LID): so registra no log; quem
            # decide e o servidor, que recusa o envio de quem nao participa
            if not achei and da_comunidade and len(info.Participants):
                log.info("grupo de comunidade: não achei minha conta entre "
                         "%d participantes", len(info.Participants))
        self._marcar_escrita(cid, pode)

    def _marcar_escrita(self, cid, pode):
        with self._trava:
            conv = self._conversas.get(cid)
            if conv is None or conv.somente_leitura == (not pode):
                return
            conv.somente_leitura = not pode
        log.info("conversa de grupo: %s", "pode escrever" if pode else
                 "somente leitura")
        self.banco.atualizar_conversa(self.conta.id, cid,
                                      somente_leitura=int(not pode))
        self._publicar_conversas()

    def _ao_grupo_mudou(self, cliente, evento):
        """Alguem mudou os dados do grupo: o nome, e quem pode escrever."""
        try:
            if evento.HasField("Announce") or evento.Promote or \
                    evento.Demote or evento.Leave:
                cid = jid_texto(evento.JID)
                self._fila.put(lambda: self._conferir_escrita(cid, True))
            if evento.HasField("Name"):
                self._renomear_grupo(jid_texto(evento.JID), evento.Name.Name)
        except Exception:
            log.exception("erro ao tratar mudança no grupo")
        try:
            self._guardar_aviso_de_membros(evento)
        except Exception:
            log.exception("erro ao guardar o aviso de entrada ou saída")

    def _sou_admin_do_grupo(self, jid):
        """Esta conta e administradora do grupo? Na duvida, sim (melhor um
        aviso a mais do que perder um)."""
        try:
            eu = self._eu(self.cliente.get_group_info(jid))
            return eu is None or bool(eu.IsAdmin or eu.IsSuperAdmin)
        except Exception:
            return True

    def _guardar_aviso_de_membros(self, evento):
        """Quem entrou, saiu, foi adicionado ou removido: vira um aviso na
        lista de mensagens do grupo, como no Telegram (sem som nem fala)."""
        entraram, sairam = list(evento.Join), list(evento.Leave)
        if not entraram and not sairam:
            return
        cid = jid_texto(evento.JID)
        with self._trava:
            conv = self._conversas.get(cid)
        if conv is None:
            return
        meus = set()
        try:
            eu = self.cliente.get_me()
            meus = {x for x in (eu.JID.User, getattr(eu.LID, "User", ""))
                    if x}
        except Exception:
            pass

        def nome(jid):
            if jid.User in meus:
                return "Você"
            achado = self.nome_de_participante(jid_texto(jid))
            if achado:
                return achado
            alvo = self._numero_do_jid(jid)
            if alvo.Server == "s.whatsapp.net" and alvo.User:
                return "+" + alvo.User
            return "Alguém"

        def lista(jids):
            nomes = [nome(j) for j in jids]
            return nomes[0] if len(nomes) == 1 else \
                ", ".join(nomes[:-1]) + " e " + nomes[-1]

        quem = evento.Sender if evento.HasField("Sender") and \
            evento.Sender.User else None
        frases = []
        for jids, entrou in ((entraram, True), (sairam, False)):
            if not jids:
                continue
            por_conta = quem is None or all(j.User == quem.User
                                            for j in jids)
            if por_conta:
                if entrou:
                    razao = (evento.JoinReason or "").lower()
                    por = " por um convite" if "invite" in razao or \
                        "link" in razao else ""
                    frases.append(("%s entrou no grupo%s." % (
                        lista(jids), por), entrou, jids))
                elif any(j.User in meus for j in jids) or                         self._sou_admin_do_grupo(evento.JID):
                    frases.append(("%s saiu do grupo." % lista(jids),
                                   entrou, jids))
                # quem sai por conta propria so e avisado aos admins (o
                # WhatsApp faz o mesmo desde 2022): nos outros, nada
            else:
                frases.append(("%s %s %s %s." % (
                    nome(quem), "adicionou" if entrou else "removeu",
                    lista(jids), "ao grupo" if entrou else "do grupo"),
                    entrou, jids))
        data = float(evento.Timestamp or time.time())
        for frase, entrou, jids in frases:
            # id fixo: o mesmo aviso reenviado ao reconectar nao duplica
            alvo = ",".join(sorted(j.User for j in jids))
            msg = m.Mensagem(self.conta.id, cid, "aviso-%d-%s-%s" % (
                int(data), "e" if entrou else "s", alvo), autor="",
                data=data, tipo=m.AVISO_MEMBROS, texto=frase)
            with self._trava:
                conv.data = max(conv.data, msg.data)
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
            self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                     silenciosa=True))

    def _ao_entrou_no_grupo(self, cliente, evento):
        """O WhatsApp reenvia os dados do grupo (nome atual) ao entrar nele
        ou ao reconectar depois de ficar fora."""
        try:
            info = evento.GroupInfo
            self._renomear_grupo(jid_texto(info.JID), nome_do_grupo(info))
            cid = jid_texto(info.JID)
            pai = jid_texto(info.GroupLinkedParent.LinkedParentJID) \
                if info.GroupLinkedParent.LinkedParentJID.User else ""
            with self._trava:
                conv = self._conversas.get(cid)
                if conv is None or (
                        bool(conv.comunidade) == _de_comunidade(info)
                        and conv.comunidade_pai == pai):
                    return
                conv.comunidade = _de_comunidade(info)
                conv.comunidade_pai = pai
                if not pai:
                    conv.comunidade_nome = ""
            self.banco.atualizar_conversa(
                self.conta.id, cid, comunidade=int(conv.comunidade),
                comunidade_pai=conv.comunidade_pai,
                comunidade_nome=conv.comunidade_nome)
        except Exception:
            log.exception("erro ao tratar entrada no grupo")

    def _renomear_grupo(self, conversa_id, nome):
        """Troca o nome de um grupo ja conhecido; so avisa se mudou."""
        if not conversa_id or not nome:
            return
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None or conv.nome == nome:
                return
            conv.nome = nome
        log.info("grupo renomeado")
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()

    def _buscar_nome_grupo(self, conversa_id, chat):
        self._fila_nomes.put((conversa_id, chat, 0))

    def _ler_nome_grupo(self, conversa_id, chat):
        info = self.cliente.get_group_info(chat)
        nome = nome_do_grupo(info)
        if not nome:
            return
        with self._trava:
            conv = self._conversas.get(conversa_id)
            if conv is None:
                return
            conv.nome = nome
        self.banco.salvar_conversas([conv])
        self._publicar_conversas()

    # ------------------------------------------------- mensagens agendadas
    # O WhatsApp manda o pacote cifrado na hora do AGENDAMENTO e a chave so
    # na hora marcada (aviso ScheduledMessageRevealEv). Ate la o pacote fica
    # num arquivo da conta, sem aparecer na lista nem avisar; com a chave, a
    # mensagem real entra como se tivesse chegado agora.
    PRAZO_AGENDADAS = 120 * 86400
    MAX_AGENDADAS = 300

    def _arquivo_agendadas(self):
        return os.path.join(self.pasta_sessoes, "%s-agendadas.json"
                            % self.conta.id)

    def _agendadas_lidas(self):
        try:
            with open(self._arquivo_agendadas(), encoding="utf-8") as f:
                dados = json.load(f)
            return dados if isinstance(dados, dict) else {}
        except (OSError, ValueError):
            return {}

    def _agendadas_gravar(self, dados):
        try:
            with open(self._arquivo_agendadas(), "w", encoding="utf-8") as f:
                json.dump(dados, f)
        except OSError:
            log.warning("não guardei as mensagens agendadas")

    def _guardar_agendada(self, evento):
        """True se o evento e o pacote cifrado de uma mensagem agendada (e
        entao ele fica guardado, invisivel, ate a chave chegar)."""
        try:
            interna = desembrulhar(evento.Message)
            if not interna.HasField("conditionalRevealMessage"):
                return False
            if getattr(eventos_do_neonize(), "ScheduledMessageRevealEv",
                       None) is None:
                # neonize antigo: sem o aviso da chave nao ha como abrir,
                # entao o aviso de mensagem agendada aparece como antes
                return False
            chave_id = interna.conditionalRevealMessage.revealKeyID
            if not chave_id:
                return False
            agora = time.time()
            with _TRAVA_AGENDADAS:
                dados = self._agendadas_lidas()
                dados[chave_id] = {
                    "em": agora,
                    "evento": base64.b64encode(
                        evento.SerializePartialToString()).decode("ascii")}
                for velha in [k for k, v in dados.items()
                              if agora - float(v.get("em") or 0) >
                              self.PRAZO_AGENDADAS]:
                    dados.pop(velha, None)
                while len(dados) > self.MAX_AGENDADAS:
                    dados.pop(min(dados, key=lambda k: dados[k].get("em", 0)))
                self._agendadas_gravar(dados)
            log.info("mensagem agendada guardada até a hora marcada: "
                     "id=%s chave=%s", evento.Info.ID, chave_id)
            return True
        except Exception:
            log.warning("não guardei a mensagem agendada", exc_info=True)
            return False

    def _descartar_agendada(self, id_msg):
        """Outro aparelho apagou uma agendada: some o pacote guardado."""
        try:
            nev = eventos_do_neonize()
            with _TRAVA_AGENDADAS:
                dados = self._agendadas_lidas()
                for chave, g in list(dados.items()):
                    ev = nev.MessageEv()
                    ev.MergeFromString(base64.b64decode(g["evento"]))
                    if ev.Info.ID == id_msg:
                        dados.pop(chave, None)
                        self._agendadas_gravar(dados)
                        log.info("agendada apagada em outro aparelho: id=%s",
                                 id_msg)
                        return True
        except Exception:
            log.warning("não descartei a agendada", exc_info=True)
        return False

    def _ao_agendada_revelada(self, cliente, evento):
        """Chegou a hora marcada: a chave abre o pacote guardado e a
        mensagem entra como nova."""
        try:
            with _TRAVA_AGENDADAS:
                dados = self._agendadas_lidas()
                guardada = dados.pop(evento.RevealKeyID, None)
                if guardada is not None:
                    self._agendadas_gravar(dados)
            if guardada is None:
                log.info("chave de mensagem agendada sem pacote guardado: "
                         "chave=%s", evento.RevealKeyID)
                return
            nev = eventos_do_neonize()
            from neonize.proto.waE2E import WAWebProtobufsE2E_pb2 as E
            original = nev.MessageEv()
            original.MergeFromString(base64.b64decode(guardada["evento"]))
            x = desembrulhar(original.Message).conditionalRevealMessage
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            aberto = AESGCM(base64.b64decode(evento.RevealKey)).decrypt(
                bytes(x.encIV), bytes(x.encPayload), None)
            conteudo = E.Message.FromString(aberto)
            novo = nev.MessageEv()
            novo.CopyFrom(original)
            novo.Message.CopyFrom(conteudo)
            novo.Info.Timestamp = int(time.time() * 1000)                 if original.Info.Timestamp > 1e11 else int(time.time())
            log.info("mensagem agendada aberta: id=%s chave=%s campos=%s",
                     original.Info.ID, evento.RevealKeyID,
                     ", ".join(sorted(set(campos(desembrulhar(
                         novo.Message))))) or "(nenhum)")
            self._ao_receber(cliente, novo)
        except Exception:
            log.warning("não abri a mensagem agendada (chave=%s)",
                        getattr(evento, "RevealKeyID", "?"), exc_info=True)

    # ----------------------------------------------------------- mensagens
    def _registrar_localizacao_ao_vivo(self, evento, repetida):
        """Para saber como o WhatsApp entrega o movimento de uma localizacao
        em tempo real. So a distancia vai para o log, nunca as coordenadas."""
        try:
            interna = desembrulhar(evento.Message)
            presentes = set(campos(interna))
            if "liveLocationMessage" in presentes:
                x = interna.liveLocationMessage
                extra = "seq=%s offset=%s " % (x.sequenceNumber, x.timeOffset)
            elif "locationMessage" in presentes and \
                    interna.locationMessage.isLive:
                x = interna.locationMessage
                extra = ""
            else:
                return
            info = evento.Info
            origem = info.MessageSource
            cid = self._id_da_conversa(origem.Chat)
            chave = (cid, jid_texto(origem.Sender))
            agora = time.monotonic()
            anterior = self._ultimas_posicoes.get(chave)
            lat, lon = x.degreesLatitude, x.degreesLongitude
            self._ultimas_posicoes[chave] = (lat, lon, agora)
            movimento = "primeira" if anterior is None else "%.0f m em %.0f s" % (
                localizacao.metros_entre(anterior[0], anterior[1], lat, lon),
                agora - anterior[2])
            log.info(
                "localização ao vivo: id=%s conversa=%s minha=%s repetida=%s "
                "campo=%s %stipo=%s edit=%s movimento=%s precisão=%s "
                "velocidade=%s", info.ID, cid, bool(origem.IsFromMe), repetida,
                x.DESCRIPTOR.name, extra, info.Type, info.Edit, movimento,
                x.accuracyInMeters, x.speedInMps)
        except Exception:
            log.warning("não consegui registrar a localização ao vivo",
                        exc_info=True)

    def _ao_receber(self, cliente, evento):
        try:
            info = evento.Info
            if self._guardar_agendada(evento):
                return
            with self._trava:
                repetida = info.ID in self._vistas
            if info.MessageSource.IsFromMe:
                # diagnostico: mensagem que eu mandei de outro aparelho
                log.info("chegou mensagem minha de outro aparelho: id=%s "
                         "chat=@%s repetida=%s campos=%s", info.ID,
                         info.MessageSource.Chat.Server, repetida,
                         ", ".join(sorted(set(campos(
                             desembrulhar(evento.Message))))) or "(nenhum)")
            self._registrar_localizacao_ao_vivo(evento, repetida)
            if repetida:
                log.info("mensagem repetida ignorada: id=%s", info.ID)
                return
            origem = info.MessageSource
            grupo = bool(origem.IsGroup)
            cid = self._id_da_conversa(origem.Chat)
            chat_da_msg = origem.Chat
            if origem.Chat.Server == "broadcast" and \
                    cid not in IGNORAR_CONVERSAS:
                # Lista de transmissao: o WhatsApp nao deixa responder nela.
                # A mensagem recebida vai para a conversa com quem a enviou
                # (como no celular); a que eu mandei pela lista e ignorada.
                if origem.IsFromMe:
                    return
                cid = self._id_da_conversa(origem.Sender)
                chat_da_msg = origem.Sender
                grupo = False
            autor = ""
            if not origem.IsFromMe:
                self._aprender_par(origem.Sender, origem.SenderAlt)
            if not origem.IsFromMe and info.Pushname:
                self._lembrar_apelido(origem.Sender, info.Pushname,
                                      origem.SenderAlt)
            if grupo and not origem.IsFromMe:
                autor = self._nome_contato(
                    origem.Sender, info.Pushname or nome_verificado(info))
            if self._tratar_alteracao(evento, cid, info, origem):
                return
            msg, remetente = converter(evento, self.conta.id, cid, autor)
            if msg is None:
                # So controle (chave de grupo, reacao...). O ID NAO entra em
                # _vistas: num grupo, quem troca a chave de envio manda a
                # chave e o texto no mesmo pacote, e o whatsmeow entrega dois
                # eventos com o mesmo ID; o do texto vem depois.
                if e_conversa_de_robo_meta(cid) and \
                        self._permissao_do_muse(evento, info, cid, origem):
                    return
                ignorados = sorted(set(campos(desembrulhar(evento.Message)))
                                   - {"senderKeyDistributionMessage",
                                      "messageContextInfo"})
                log.info("evento sem conteúdo para mostrar: id=%s conversa=%s "
                         "grupo=%s campos=%s", info.ID, cid, grupo,
                         ", ".join(ignorados) or "(nenhum)")
                if e_conversa_de_robo_meta(cid):
                    # a Meta AI/Muse: so o formato (sem textos), para saber
                    # como a resposta chega quando nao vira mensagem
                    try:
                        from google.protobuf.json_format import MessageToDict
                        log.info("forma do evento da Meta AI: %s",
                                 json.dumps(forma_sem_textos(
                                     MessageToDict(evento.Message)),
                                     ensure_ascii=False)[:1500])
                    except Exception:
                        log.exception("forma do evento da Meta AI")
                    if self.banco.depuracao:
                        # conteudo bruto (hatchMetadataSync etc.), so no
                        # modo de depuracao, para estudar os pedidos de
                        # permissao do Muse
                        try:
                            self.banco.guardar_depuracao(
                                self.conta.id, cid, info.ID,
                                estrutura_bruta(evento.Message, info))
                        except Exception:
                            log.exception("depuração do evento da Meta AI")
                return
            with self._trava:
                if info.ID in self._vistas:      # outro evento ja tratou
                    log.info("mensagem repetida ignorada: id=%s", info.ID)
                    return
                self._vistas.add(info.ID)
                if len(self._vistas) > MAX_GUARDADAS:
                    self._vistas = set(list(self._vistas)[-MAX_GUARDADAS // 2:])
            self._enriquecer_mencoes(msg)
            if (e_conversa_de_robo_meta(cid) or self._e_bot_esperado(cid)) \
                    and not msg.minha:
                self._resposta_da_meta_ai(msg, cid)
            if grupo and not msg.minha and (
                    self._cita_voce(msg) or self._responde_a_mim(msg)):
                m.atualizar_extras(msg, citou_voce=True)
            if self.banco.depuracao:
                self.banco.guardar_depuracao(
                    self.conta.id, cid, msg.id,
                    estrutura_bruta(evento.Message, info))
            if cid in IGNORAR_CONVERSAS:
                self._guardar_status(msg, evento, origem, info)
                return
            if msg.tipo in armazem.BAIXAVEIS:
                ficha = ficha_de(desembrulhar(evento.Message))
                if ficha:
                    self.banco.salvar_fichas(
                        [(self.conta.id, cid, msg.id, ficha)])
            anexos = fichas_dos_anexos(desembrulhar(evento.Message), msg.id)
            if anexos:
                self.banco.salvar_fichas(
                    [(self.conta.id, cid, i, f) for i, f in anexos])
            # numa mensagem minha o nome de perfil e o meu, nao o da conversa
            conv = self._conversa(
                cid, chat_da_msg,
                "" if origem.IsFromMe else (
                    info.Pushname or nome_verificado(info)),
                grupo, msg.data)
            if not grupo and conv.nome.startswith("+") and \
                    cid not in self._sem_nome_registrados:
                self._sem_nome_registrados.add(cid)
                log.info("mensagem ao vivo de conversa só com telefone: "
                         "perfil=%s, nome verificado=%s",
                         "veio" if info.Pushname else "não veio",
                         "veio" if nome_verificado(info) else "não veio")
            if not grupo and not msg.minha:
                # conversa privada: quem fala e o nome da conversa (o do
                # contato salvo, senao o do perfil), igual em todas
                msg.autor = m.nome_para_autor(conv) or msg.autor or conv.nome
            prazo = _prazo(_contexto(desembrulhar(evento.Message)))
            with self._trava:
                conv.data = max(conv.data, msg.data)
                self._remetentes[msg.id] = (remetente, msg.texto)
                silenciosa = self._sincronizando
                if silenciosa:
                    self._sincronia_ultima = time.monotonic()
                    ancora_s = (msg.id, msg.minha,
                                "" if msg.minha else remetente, msg.data)
                    antiga = self._ancoras_da_sincronia.get(cid)
                    if antiga is None or ancora_s[3] < antiga[3]:
                        self._ancoras_da_sincronia[cid] = ancora_s
                if conv.temporaria_s != prazo:
                    conv.temporaria_s = prazo
                if not msg.minha:
                    conv.contar_nova(grupo and
                                     m.extras_de(msg)["citou_voce"])
                    self._nao_lidas.setdefault(cid, []).append(
                        (msg.id, origem.Sender))
                    if silenciosa:
                        self._recebidas_na_sincronia += 1
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
            log.info("mensagem guardada: id=%s conversa=%s grupo=%s tipo=%s "
                     "minha=%s sincronizando=%s", msg.id, cid, grupo, msg.tipo,
                     msg.minha, silenciosa)
            self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                     silenciosa=silenciosa))
        except Exception:
            log.exception("erro ao tratar mensagem recebida")
            # sem isto um reenvio da mesma mensagem seria ignorado como
            # "repetida" mesmo sem ela ter sido guardada
            with self._trava:
                self._vistas.discard(getattr(evento.Info, "ID", None))

    def _permissao_do_muse(self, evento, info, cid, origem):
        """Pedido de permissao do Muse (hitl.approval_record dentro de um
        hatchMetadataSync): vira uma mensagem com os botoes Permitir/Negar;
        quando e resolvido (aqui ou no celular) a mensagem perde os botoes e
        mostra a resposta. True se o evento era desse tipo."""
        pedido = m.pedido_de_permissao(
            evento_do_hatch(desembrulhar(evento.Message)))
        if pedido is None:
            return False
        mid = pedido["mensagem_id"]
        atual = self.banco.mensagem(self.conta.id, cid, mid)
        if atual is not None:
            if pedido["estado"] != "pending":
                def aplicar(x):
                    x.texto = pedido["texto"]
                    m.atualizar_extras(x, acoes=[])
                self._alterar(cid, mid, aplicar, "editada")
                log.info("permissão do Muse resolvida: %s", pedido["texto"]
                         .splitlines()[-1])
            return True
        if pedido["estado"] != "pending":
            return True
        msg = m.Mensagem(
            conta_id=self.conta.id, conversa_id=cid, id=mid,
            minha=False, data=segundos(info.Timestamp) or time.time(),
            tipo=m.TEXTO, texto=pedido["texto"],
            remetente=jid_texto(origem.Sender))
        m.guardar_extras(msg, acoes=pedido["acoes"])
        conv = self._conversa(cid, origem.Chat,
                              info.Pushname or nome_verificado(info), False,
                              msg.data)
        msg.autor = m.nome_para_autor(conv) or conv.nome
        with self._trava:
            conv.data = max(conv.data, msg.data)
            silenciosa = self._sincronizando
        self.banco.salvar_conversas([conv])
        self.banco.salvar_mensagens([msg])
        log.info("pedido de permissão do Muse guardado: id=%s", mid)
        self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                 silenciosa=silenciosa))
        return True

    def _decidir_permissao(self, msg, acao):
        """Manda ao Muse a resposta ao pedido de permissao (Permitir/Negar)."""
        cid = msg.conversa_id
        try:
            if not self._conectada:
                raise ConnectionError("sem conexão")
            mensagem = self._marcar_para_robo(decisao_de_permissao(
                acao.get("approval_id", ""), acao.get("decisao", "")))
            self.cliente.send_message(self._jid(cid), mensagem)
        except Exception as e:
            log.warning("resposta à permissão do Muse falhou: %s: %s",
                        type(e).__name__, str(e)[:300], exc_info=True)
            motivo = "sem conexão" if isinstance(e, ConnectionError) else \
                "erro do WhatsApp (%s)" % type(e).__name__
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, cid, acao.get("rotulo", ""), motivo,
                devolver_texto=False))
            return
        log.info("resposta à permissão do Muse enviada: %s",
                 acao.get("decisao"))

        def aplicar(x):
            x.texto = x.texto.split("\nResposta:")[0] + \
                "\nVocê escolheu: %s." % acao.get("rotulo", "")
            m.atualizar_extras(x, acoes=[])
        self._alterar(cid, msg.id, aplicar, "editada")

    def _ao_indecifravel(self, cliente, evento):
        """O WhatsApp entregou uma mensagem que nao deu para decifrar (chave
        do grupo que ainda nao chegou, por exemplo). O whatsmeow pede de novo
        ao remetente e, se der certo, a mensagem chega depois, com o mesmo
        id. Enquanto isso fica uma marca no lugar dela, para a conversa nao
        parecer faltar uma mensagem."""
        try:
            info = evento.Info
            origem = info.MessageSource
            cid = self._id_da_conversa(origem.Chat)
            log.warning(
                "mensagem não decifrada: id=%s conversa=%s remetente=%s "
                "indisponível=%s modo=%s", info.ID, cid,
                jid_texto(origem.Sender), bool(evento.IsUnavailable),
                int(evento.DecryptFailMode))
            if origem.Chat.Server == "broadcast" or cid in IGNORAR_CONVERSAS \
                    or int(evento.DecryptFailMode) == 2:   # DECRYPT_FAIL_HIDE
                return
            with self._trava:
                if info.ID in self._vistas:
                    return
            grupo = bool(origem.IsGroup)
            minha = bool(origem.IsFromMe)
            nome = "" if minha else (info.Pushname or nome_verificado(info))
            autor = ""
            if grupo and not minha:
                autor = self._nome_contato(origem.Sender, nome)
            msg = m.Mensagem(
                conta_id=self.conta.id, conversa_id=cid, id=info.ID,
                autor=autor, minha=minha,
                data=segundos(info.Timestamp) or time.time(),
                tipo=m.AGUARDANDO, estado=m.ENVIADA if minha else "",
                remetente="" if minha else jid_texto(origem.Sender))
            conv = self._conversa(cid, origem.Chat, nome, grupo, msg.data)
            if not grupo and not minha:
                msg.autor = m.nome_para_autor(conv) or msg.autor or conv.nome
            with self._trava:
                conv.data = max(conv.data, msg.data)
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
            self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                     silenciosa=True))
            if not minha and ESPERAS_REENVIO:
                self._agendar_reenvio(origem.Chat, origem.Sender, info.ID,
                                      cid, 0)
        except Exception:
            log.exception("erro ao tratar mensagem não decifrada")

    def _agendar_reenvio(self, chat, remetente, id_, cid, tentativa):
        relogio = threading.Timer(
            ESPERAS_REENVIO[tentativa], self._pedir_reenvio,
            (chat, remetente, id_, cid, tentativa))
        relogio.daemon = True
        relogio.start()

    def _pedir_reenvio(self, chat, remetente, id_, cid, tentativa):
        """Pede ao celular a mensagem que ficou "aguardando". O whatsmeow nao
        faz isso sozinho; a resposta chega como uma mensagem normal e
        substitui a marca."""
        try:
            atual = self.banco.mensagem(self.conta.id, cid, id_)
            pedir = getattr(self.cliente, "request_unavailable_message", None)
            if atual is None or atual.tipo != m.AGUARDANDO or not self._conectada:
                return
            if pedir is None:
                log.info("reenvio de %s: esta DLL não sabe pedir", id_)
                return
            pedir(chat, remetente, id_)
            log.info("reenvio pedido ao celular: id=%s conversa=%s "
                     "tentativa=%d", id_, cid, tentativa + 1)
            if tentativa + 1 < len(ESPERAS_REENVIO):
                self._agendar_reenvio(chat, remetente, id_, cid, tentativa + 1)
        except Exception:
            log.warning("não consegui pedir o reenvio de %s", id_,
                        exc_info=True)

    def _tratar_alteracao(self, evento, cid, info, origem):
        """Reacao, edicao ou 'apagar para todos' de uma mensagem que ja
        conhecemos. True se o evento era disso (nao e uma mensagem nova)."""
        interna = desembrulhar(evento.Message)
        presentes = set(campos(interna))
        if "reactionMessage" in presentes:
            r = interna.reactionMessage
            self._aplicar_reacao(cid, r.key.ID, r.text, info, origem)
            return True
        if "encReactionMessage" in presentes:
            self._tratar_reacao_cifrada(
                interna.encReactionMessage, cid, info, origem)
            return True
        if "pinInChatMessage" in presentes:
            p = interna.pinInChatMessage
            contexto = interna if interna.HasField("messageContextInfo") \
                else evento.Message
            quem = "Você" if origem.IsFromMe else self._nome_contato(
                origem.Sender, info.Pushname or nome_verificado(info))
            self._marcar_fixada(
                cid, p.key.ID, p.type == p.PIN_FOR_ALL,
                contexto.messageContextInfo.messageAddOnDurationInSecs,
                p.senderTimestampMS / 1000 or time.time(), quem)
            return True
        if "pollUpdateMessage" in presentes:
            self._tratar_voto(evento, cid, info, origem, interna)
            return True
        if "pollAddOptionMessage" in presentes:
            self._tratar_opcao_nova(cid, info, origem, interna)
            return True
        if "protocolMessage" in presentes:
            p = interna.protocolMessage
            if p.HasField("type") and p.type == p.EPHEMERAL_SETTING:
                self._temporaria_mudou(cid, int(p.ephemeralExpiration or 0),
                                       bool(origem.IsFromMe))
                return True
            if not p.HasField("type") or not p.key.ID:
                return False
            alvo = p.key.ID
            log.info("mensagem de protocolo: tipo=%s alvo=%s dono=%s",
                     p.type, alvo, "eu" if origem.IsFromMe else "outro")
            if p.type == p.MESSAGE_UNSCHEDULE:
                if not self._descartar_agendada(alvo):
                    self._descartar_minha(alvo)
                return True
            if p.type == p.REVOKE:
                def apagar(x):
                    if m.MANTER["do_celular" if x.minha else "apagadas"]:
                        # opcoes de manter: o conteudo fica, so marcado como
                        # apagado pelo autor
                        m.atualizar_extras(x, apagada_pelo_autor=True)
                        return
                    x.texto = ""
                    m.atualizar_extras(x, apagada=True, links=[], botoes=[],
                                       acoes=[], original="", previa=None,
                                       ia=None)
                self._alterar(cid, alvo, apagar, "apagada")
                return True
            if p.type == p.MESSAGE_EDIT:
                novo = conteudo_de(desembrulhar(p.editedMessage))
                if novo is None:
                    return True

                def editar(x):
                    # o texto novo traz as suas proprias mencoes (@): sem
                    # elas ficaria o numero no lugar do nome
                    x.texto = novo[1] or ""
                    editada = desembrulhar(p.editedMessage)
                    # a Meta AI/Muse escreve a resposta aos poucos, por
                    # edicoes da mesma mensagem: nao e uma edicao de verdade
                    m.atualizar_extras(
                        x, editada=not cid.endswith("@bot"),
                        mencoes=mencoes_do_contexto(_contexto(editada)))
                    opcoes = opcoes_da_meta_ai(editada, x.texto)
                    anexos = anexos_da_meta_ai(editada, x.id)
                    if opcoes or anexos:
                        antigas = [a for a in m.extras_de(x)["acoes"]
                                   if a.get("tipo") not in
                                   ("opcao_texto", ACAO_ANEXOS)]
                        m.atualizar_extras(x, acoes=antigas + opcoes + anexos)
                    # os arquivos tambem chegam na edicao final do Muse
                    if cid.endswith("@bot"):
                        if novo[0] == m.DOCUMENTO and x.tipo == m.TEXTO:
                            x.tipo, x.nome_arquivo, x.tamanho = \
                                m.DOCUMENTO, novo[3], novo[4]
                            ficha = ficha_de(editada)
                            if ficha:
                                self.banco.salvar_fichas(
                                    [(self.conta.id, cid, x.id, ficha)])
                        fichas = fichas_dos_anexos(editada, x.id)
                        if fichas:
                            self.banco.salvar_fichas(
                                [(self.conta.id, cid, i, f)
                                 for i, f in fichas])
                    self._enriquecer_mencoes(x)
                self._alterar(cid, alvo, editar, "editada")
                return True
        return False

    PODE_REAGIR = True
    MENCIONA_TODOS = True

    def reagir(self, mensagem, emoji):
        self._fila.put(lambda: self._reagir(mensagem, emoji))

    def _reagir(self, msg, emoji):
        cid = msg.conversa_id
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            eu = self.cliente.get_me().JID
            if msg.minha:
                autor = eu
            else:
                individual = not cid.endswith("@g.us")
                rem = msg.remetente or (cid if individual else "")
                if not rem:
                    raise ValueError("sem o remetente da mensagem")
                autor = _jid_obj(*jid_de_texto(rem))
            if cid.startswith(PREFIXO_STATUS):
                # curtir um status: a reacao vai para a conversa com quem o
                # publicou e cita o status
                if msg.minha:
                    raise ValueError("status proprio")
                from neonize.proto.waCommon import WACommon_pb2 as C
                from neonize.proto.waE2E import WAWebProtobufsE2E_pb2 as E
                chave = C.MessageKey(remoteJID="status@broadcast",
                                     fromMe=False, ID=msg.id,
                                     participant=jid_texto(autor))
                self.cliente.send_message(autor, E.Message(
                    reactionMessage=E.ReactionMessage(
                        key=chave, text=emoji,
                        senderTimestampMS=int(time.time() * 1000))))
            else:
                chat = self._jid(cid)
                self.cliente.send_message(
                    chat, self.cliente.build_reaction(chat, autor, msg.id,
                                                      emoji))
        except Exception as e:
            log.warning("reação falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar a reação (%s)." %
                         type(e).__name__, False)
            return
        quem_id = jid_texto(eu)

        def aplicar(x):
            reacoes = [y for y in m.extras_de(x)["reacoes"]
                       if y.get("id") != quem_id]
            if emoji:
                reacoes.append({"id": quem_id, "quem": "Você",
                                "emoji": emoji, "minha": True})
            m.atualizar_extras(x, reacoes=reacoes)
        self._alterar(cid, msg.id, aplicar, "reacao", "Você", emoji)

    def _aplicar_reacao(self, cid, alvo, emoji, info, origem):
        """A reacao de quem enviou o evento a mensagem `alvo` ("" tira)."""
        quem_id = jid_texto(origem.Sender)
        quem = "Você" if origem.IsFromMe else self._nome_contato(
            origem.Sender, info.Pushname or nome_verificado(info))

        def aplicar(x):
            reacoes = [y for y in m.extras_de(x)["reacoes"]
                       if y.get("id") != quem_id]
            if emoji:
                reacoes.append({"id": quem_id, "quem": quem,
                                "emoji": emoji,
                                "minha": bool(origem.IsFromMe)})
            m.atualizar_extras(x, reacoes=reacoes)
        self._alterar(cid, alvo, aplicar, "reacao", quem, emoji)

    def _tratar_reacao_cifrada(self, enc, cid, info, origem):
        """Reacao cifrada (comunidades): decifra com o segredo da mensagem
        original, que a sessao guarda, e aplica como uma reacao comum. Sem o
        segredo (mensagem de antes do pareamento) ou se falhar, so ignora."""
        from aurora_social.nucleo import reacao_cifrada as rc
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import ReactionMessage
        chave = enc.targetMessageKey
        alvo = chave.ID
        segredo, guardado = rc.segredo_guardado(
            caminho_sessao(self.pasta_sessoes, self.conta.id), alvo)
        if segredo is None:
            log.info("reação cifrada sem o segredo da mensagem (%s)", alvo)
            return
        autores = []
        if chave.fromMe:
            autores.append(jid_texto(origem.Sender))
        autores += [chave.participant, chave.remoteJID, guardado]
        reagiu = [jid_texto(origem.Sender), jid_texto(origem.SenderAlt)]
        claro = rc.decifrar(segredo, alvo, [a for a in autores if a],
                            [q for q in reagiu if q], enc.encIV,
                            enc.encPayload)
        if claro is None:
            log.info("reação cifrada que não consegui decifrar (%s)", alvo)
            return
        try:
            r = ReactionMessage.FromString(claro)
        except Exception:
            log.info("reação cifrada ilegível (%s)", alvo)
            return
        self._aplicar_reacao(cid, alvo, r.text, info, origem)

    def _tratar_voto(self, evento, cid, info, origem, interna):
        """Voto numa enquete: o WhatsApp o manda cifrado com o segredo da
        enquete, que o neonize guarda quando recebe a pergunta. Votos de
        enquetes de antes do Aurora Social (sem o segredo) nao dá para ler."""
        alvo = interna.pollUpdateMessage.pollCreationMessageKey.ID
        try:
            consertar_decifrar_voto(self.cliente)
            voto = self.cliente.decrypt_poll_vote(evento)
        except Exception as e:
            log.info("voto em enquete que não consegui decifrar (%s: %s)",
                     type(e).__name__, str(e)[:120])
            return
        quem_id = jid_texto(origem.Sender)
        quem = "Você" if origem.IsFromMe else self._nome_contato(
            origem.Sender, info.Pushname or nome_verificado(info))

        def aplicar(x):
            enq = m.enquete_de(x)
            if not enq:
                return
            escolhas = indices_do_voto(enq["opcoes"], voto.selectedOptions)
            votos = dict(enq["votos"])
            votos[quem_id] = {"nome": quem, "escolhas": escolhas}
            atual = dict(m.extras_de(x)["enquete"])
            atual["votos"] = votos
            if origem.IsFromMe:
                atual["meus"] = escolhas
            m.atualizar_extras(x, enquete=atual)
        self._alterar(cid, alvo, aplicar, "enquete", quem)

    def _tratar_opcao_nova(self, cid, info, origem, interna):
        """Alguem acrescentou uma opcao a uma enquete que permite isso: ela
        entra no fim da lista (os votos ja guardados seguem valendo)."""
        p = interna.pollAddOptionMessage
        alvo = p.pollCreationMessageKey.ID
        nova = p.addOption.optionName
        if not alvo or not nova:
            return
        quem = "Você" if origem.IsFromMe else self._nome_contato(
            origem.Sender, info.Pushname or nome_verificado(info))

        def aplicar(x):
            enq = m.enquete_de(x)
            if not enq or nova in enq["opcoes"]:
                return
            atual = dict(m.extras_de(x)["enquete"])
            atual["opcoes"] = list(enq["opcoes"]) + [nova]
            m.atualizar_extras(x, enquete=atual)
        self._alterar(cid, alvo, aplicar, "enquete", quem)

    PODE_ENVIAR_LOCALIZACAO = True

    def enviar_localizacao(self, conversa_id, latitude, longitude):
        self._fila.put(lambda: self._enviar_localizacao(conversa_id, latitude,
                                                        longitude))

    def _enviar_localizacao(self, cid, latitude, longitude):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            mensagem = Message()
            mensagem.locationMessage.degreesLatitude = latitude
            mensagem.locationMessage.degreesLongitude = longitude
            resp = self.cliente.send_message(self._jid(cid), com_expiracao(
                mensagem, self._prazo_da_conversa(cid)))
        except Exception as e:
            log.warning("enviar localização falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar a localização (%s)." % (
                "sem conexão" if isinstance(e, ConnectionError)
                else type(e).__name__), False)
            return
        self._registrar_enviada(
            resp, cid, localizacao.descrever(latitude, longitude),
            tipo=m.OUTRO)

    PODE_FIXAR = True
    # os prazos do aplicativo oficial: no WhatsApp a fixacao sempre vence
    DURACOES_FIXAR = ((86400, "24 horas"), (604800, "7 dias"),
                      (2592000, "30 dias"))
    MAX_FIXADAS = 3

    def fixar_mensagem(self, mensagem, fixar, segundos=0):
        self._fila.put(lambda: self._fixar_mensagem(mensagem, fixar, segundos))

    def _fixar_mensagem(self, msg, fixar, segundos):
        from neonize.proto.waCommon import WACommon_pb2 as C
        from neonize.proto.waE2E import WAWebProtobufsE2E_pb2 as E
        cid = msg.conversa_id
        agora = time.time()
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            if cid.startswith(PREFIXO_STATUS) or cid.endswith("@newsletter"):
                raise ValueError("não dá para fixar aqui")
            chat = self._jid(cid)
            chave = C.MessageKey(remoteJID=jid_texto(chat),
                                 fromMe=bool(msg.minha), ID=msg.id)
            if cid.endswith("@g.us"):
                eu = self.cliente.get_me().JID
                rem = msg.remetente
                if msg.minha:
                    rem = "%s@%s" % (eu.User, eu.Server)
                if not rem:
                    raise ValueError("sem o remetente da mensagem")
                chave.participant = rem
            tipo = E.PinInChatMessage.PIN_FOR_ALL if fixar \
                else E.PinInChatMessage.UNPIN_FOR_ALL
            self.cliente.send_message(chat, E.Message(
                pinInChatMessage=E.PinInChatMessage(
                    key=chave, type=tipo,
                    senderTimestampMS=int(agora * 1000)),
                messageContextInfo=E.MessageContextInfo(
                    messageAddOnDurationInSecs=int(segundos)
                    if fixar else 0)))
        except Exception as e:
            log.warning("fixar mensagem falhou: %s", type(e).__name__)
            self._avisar("Não consegui %s a mensagem (%s)." % (
                "fixar" if fixar else "desafixar",
                "sem conexão" if isinstance(e, ConnectionError)
                else type(e).__name__), False)
            return
        self._marcar_fixada(cid, msg.id, fixar, segundos, agora, "Você")

    def _marcar_fixada(self, cid, alvo, fixar, segundos, quando, quem):
        """Guarda a fixacao. O WhatsApp deixa so MAX_FIXADAS por conversa: a
        mais antiga da lugar a nova, como no celular."""
        def aplicar(x):
            m.atualizar_extras(
                x, fixada=bool(fixar),
                fixada_em=quando if fixar else 0,
                fixada_ate=quando + segundos if fixar and segundos else 0)
        self._alterar(cid, alvo, aplicar, "fixada", quem)
        if not fixar:
            return
        ativas = [x for x in self.banco.mensagens_fixadas(self.conta.id, cid)
                  if m.fixada_agora(x)]
        ativas.sort(key=lambda x: m.extras_de(x)["fixada_em"], reverse=True)
        for x in ativas[self.MAX_FIXADAS:]:
            m.atualizar_extras(x, fixada=False, fixada_em=0, fixada_ate=0)
            self.banco.salvar_mensagens([x])
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, cid, x, "fixada"))

    PODE_ENVIAR_CONTATOS = True

    # -------------------------------------------- mensagens agendadas
    # O WhatsApp nao guarda mensagem agendada: o Aurora Social guarda no banco e
    # envia na hora marcada, com o programa aberto e a conta conectada.
    PODE_AGENDAR = True
    AGENDA_LOCAL = True

    # Agendamento nativo do WhatsApp: o servidor guarda a mensagem (cifrada
    # com uma chave so dele e do destino) e a entrega na hora marcada, mesmo
    # com o Aurora Social fechado. Vale de 10 minutos a 14 dias, so para texto;
    # o resto continua sendo agendado aqui, no banco.
    MIN_NATIVA = 10 * 60
    MAX_NATIVA = 14 * 86400 - 600

    def _arquivo_minhas(self):
        return os.path.join(self.pasta_sessoes, "%s-agendadas-minhas.json"
                            % self.conta.id)

    def _minhas_lidas(self):
        try:
            with open(self._arquivo_minhas(), encoding="utf-8") as f:
                dados = json.load(f)
            return dados if isinstance(dados, dict) else {}
        except (OSError, ValueError):
            return {}

    def _minhas_gravar(self, dados):
        try:
            with open(self._arquivo_minhas(), "w", encoding="utf-8") as f:
                json.dump(dados, f)
        except OSError:
            log.warning("não guardei a lista das agendadas no WhatsApp")

    def agenda_nativa(self, quando):
        """True se `quando` pode ser agendado no servidor do WhatsApp."""
        try:
            if self.cliente is None or not self._conectada or not hasattr(
                    self.cliente, "send_scheduled_message"):
                return False
            alvo = int(quando.timestamp()) // 60 * 60
            espera = alvo - int(time.time()) // 60 * 60
            return self.MIN_NATIVA <= espera <= self.MAX_NATIVA
        except Exception:
            return False

    def agendamento_local(self, quando, com_arquivo=False):
        """True se esta agendada depende do Aurora Social aberto na hora."""
        return not self.agenda_nativa(quando)

    def _nativa_para(self, conversa_id, quando):
        """Vale o agendamento do servidor para esta conversa e este horario
        (canal e status nao recebem agendada)."""
        return (self.agenda_nativa(quando)
                and not conversa_id.endswith("@newsletter")
                and not conversa_id.startswith(PREFIXO_STATUS))

    def _enviar_agendada(self, conversa_id, interna, quando, ficha):
        """Cifra a mensagem `interna` e a entrega agendada ao servidor;
        guarda a `ficha` (o que a lista e a hora marcada precisam)."""
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ConditionalRevealMessage, Message)
        chave = os.urandom(32)
        vetor = os.urandom(12)
        chave_id = uuid.uuid4().hex.upper()
        corpo = interna.SerializePartialToString()
        pacote = AESGCM(chave).encrypt(vetor, corpo, None)
        externa = Message(conditionalRevealMessage=ConditionalRevealMessage(
            encPayload=pacote, encIV=vetor,
            conditionalRevealMessageType=ConditionalRevealMessage
            .SCHEDULED_MESSAGE, revealKeyID=chave_id))
        alvo = int(quando.timestamp()) // 60 * 60
        resp = self.cliente.send_scheduled_message(
            self._jid(conversa_id), externa, chave_id, chave, alvo)
        ficha = dict(ficha, conversa=conversa_id, quando=alvo,
                     interna=base64.b64encode(corpo).decode("ascii"))
        with _TRAVA_AGENDADAS:
            dados = self._minhas_lidas()
            dados[resp.ID] = ficha
            self._minhas_gravar(dados)
        log.info("mensagem agendada no WhatsApp: id=%s chave=%s para %s",
                 resp.ID, chave_id, quando)
        return resp

    def _agendar_nativa(self, conversa_id, texto, quando, resposta_a,
                        mencoes):
        interna = self._mensagem_de_texto(conversa_id, texto, resposta_a,
                                          mencoes=mencoes)
        self._enviar_agendada(
            conversa_id, interna, quando,
            {"texto": texto, "resposta_a": resposta_a or "",
             "mencoes": mencoes or None})

    def _agendar_arquivo_nativa(self, conversa_id, anexo, legenda, quando,
                                resposta_a, mencoes):
        """O arquivo sobe agora, como num envio comum; a mensagem de midia
        pronta e que fica agendada no servidor."""
        import shutil
        from aurora_social.nucleo import agendamento as ag
        anexo = self._anexo_que_o_whatsapp_toca(anexo)
        legenda_final, ctx = self._contexto_da_midia(
            conversa_id, legenda, resposta_a, mencoes)
        if anexo.tamanho >= LIMITE_ENVIO_POR_ARQUIVO and \
                self._tem_transferencias():
            msg = self._enviar_por_arquivo(conversa_id, anexo, legenda_final)
        else:
            msg = self._mensagem_de_midia(anexo, legenda_final)
        interna = com_expiracao(self._com_contexto(msg, ctx),
                                self._prazo_da_conversa(conversa_id))
        # copia para mostrar a midia na conversa quando a hora chegar
        copia = os.path.join(config.pasta("agendadas"), "%s-%s" % (
            uuid.uuid4().hex[:12], os.path.basename(anexo.caminho)))
        shutil.copyfile(anexo.caminho, copia)
        ficha = {"texto": ag.com_midia(m.NOMES_TIPOS.get(anexo.tipo, "mídia"),
                                       legenda, anexo.nome),
                 "legenda": legenda or "", "resposta_a": resposta_a or "",
                 "mencoes": mencoes or None,
                 "anexo": {"tipo": anexo.tipo, "nome": anexo.nome,
                           "tamanho": anexo.tamanho,
                           "segundos": anexo.segundos, "copia": copia}}
        try:
            self._enviar_agendada(conversa_id, interna, quando, ficha)
        except Exception:
            self._apagar_copia_nativa(ficha)
            raise

    @staticmethod
    def _apagar_copia_nativa(ficha):
        copia = (ficha.get("anexo") or {}).get("copia")
        if copia:
            try:
                os.remove(copia)
            except OSError:
                pass

    def _descartar_minha(self, id_msg):
        """Outro aparelho apagou uma agendada que o Aurora Social tinha feito."""
        with _TRAVA_AGENDADAS:
            dados = self._minhas_lidas()
            ficha = dados.pop(id_msg, None)
            if ficha is not None:
                self._minhas_gravar(dados)
        if ficha is None:
            return False
        self._apagar_copia_nativa(ficha)
        log.info("agendada do Aurora Social apagada em outro aparelho: id=%s",
                 id_msg)
        return True

    def agendar_texto(self, conversa_id, texto, quando, resposta_a="",
                      mencoes=None):
        if self._nativa_para(conversa_id, quando):
            try:
                self._agendar_nativa(conversa_id, texto, quando, resposta_a,
                                     mencoes)
                return True, ""
            except Exception as e:
                log.warning("agendar no WhatsApp falhou: %r", e)
                return False, ("o WhatsApp não aceitou o agendamento (%s)"
                               % type(e).__name__)
        self.banco.guardar_agendada(
            self.conta.id, conversa_id, texto, quando.timestamp(),
            resposta_a or "", json.dumps(mencoes) if mencoes else "")
        log.info("mensagem agendada para enviar daqui (%d caracteres)",
                 len(texto))
        return True, ""

    def agendar_arquivo(self, conversa_id, anexo, legenda, quando,
                        resposta_a="", mencoes=None):
        """Guarda uma copia do arquivo (o original pode sumir) e o anexo
        no banco; na hora, sai pelo caminho de um arquivo comum."""
        import dataclasses
        import shutil
        if self._nativa_para(conversa_id, quando):
            try:
                self._agendar_arquivo_nativa(conversa_id, anexo, legenda,
                                             quando, resposta_a, mencoes)
                return True, ""
            except OSError as e:
                log.warning("agendar arquivo no WhatsApp: %r", e)
                return False, "não consegui ler o arquivo"
            except Exception as e:
                log.warning("agendar arquivo no WhatsApp falhou: %r", e,
                            exc_info=True)
                return False, ("o WhatsApp não aceitou o agendamento (%s)"
                               % type(e).__name__)
        try:
            pasta = config.pasta("agendadas")
            destino = os.path.join(pasta, "%s-%s" % (
                uuid.uuid4().hex[:12], os.path.basename(anexo.caminho)))
            shutil.copyfile(anexo.caminho, destino)
        except OSError as e:
            log.warning("agendar arquivo: copia falhou: %r", e)
            return False, "não consegui guardar uma cópia do arquivo"
        copia = dataclasses.replace(anexo, caminho=destino, temporario=True)
        self.banco.guardar_agendada(
            self.conta.id, conversa_id, legenda or "", quando.timestamp(),
            resposta_a or "", json.dumps(mencoes) if mencoes else "",
            json.dumps(envio.anexo_em_dicionario(copia)))
        log.info("%s agendado para enviar daqui (%d bytes)", anexo.tipo,
                 anexo.tamanho)
        return True, ""

    def _anexo_da_agendada(self, x):
        """O Anexo guardado na agendada, ou None se ela e so texto."""
        if not x.get("anexo"):
            return None
        try:
            return envio.anexo_de_dicionario(json.loads(x["anexo"]))
        except (ValueError, TypeError):
            return None

    def _apagar_copias(self, ids):
        """Apaga as copias dos arquivos de agendadas que nao vao mais sair."""
        for id_ in ids:
            x = self.banco.agendada(id_)
            anexo = self._anexo_da_agendada(x) if x else None
            if anexo is not None:
                try:
                    os.remove(anexo.caminho)
                except OSError:
                    pass

    def agendadas(self, conversa_id):
        from datetime import datetime
        from aurora_social.nucleo import agendamento as ag
        itens = []
        agora = time.time()
        for id_, x in self._minhas_lidas().items():
            if x.get("conversa") == conversa_id and \
                    float(x.get("quando") or 0) > agora - 60:
                itens.append({"id": "n:" + id_, "texto": x.get("texto", ""),
                              "atrasada": False,
                              "quando": datetime.fromtimestamp(x["quando"])})
        for x in self.banco.agendadas(self.conta.id, conversa_id):
            texto = x["texto"]
            anexo = self._anexo_da_agendada(x)
            if anexo is not None:
                texto = ag.com_midia(m.NOMES_TIPOS.get(anexo.tipo, "mídia"),
                                     texto, anexo.nome)
            itens.append({"id": x["id"], "texto": texto,
                          "atrasada": x["atrasada"],
                          "quando": datetime.fromtimestamp(x["quando"])})
        itens.sort(key=lambda i: i["quando"])
        return itens

    def _desagendar_nativa(self, conversa_id, id_, apagar_copia=True):
        """Pede ao WhatsApp para desfazer uma agendada. (True, "") ou
        (False, motivo)."""
        from neonize.proto.waCommon.WACommon_pb2 import MessageKey
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            Message, ProtocolMessage)
        if self.cliente is None or not self._conectada:
            return False, "sem conexão com o WhatsApp"
        try:
            self.cliente.send_message(self._jid(conversa_id), Message(
                protocolMessage=ProtocolMessage(
                    key=MessageKey(remoteJID=conversa_id, fromMe=True,
                                   ID=id_),
                    type=ProtocolMessage.MESSAGE_UNSCHEDULE)))
        except Exception as e:
            log.warning("cancelar agendada no WhatsApp falhou: %r", e)
            return False, "o WhatsApp não aceitou o cancelamento"
        with _TRAVA_AGENDADAS:
            dados = self._minhas_lidas()
            ficha = dados.pop(id_, None)
            if ficha is not None:
                self._minhas_gravar(dados)
        if ficha is not None and apagar_copia:
            self._apagar_copia_nativa(ficha)
        log.info("agendada do WhatsApp cancelada: id=%s", id_)
        return True, ""

    def cancelar_agendadas(self, conversa_id, ids):
        locais = [i for i in ids if not str(i).startswith("n:")]
        for i in ids:
            if str(i).startswith("n:"):
                ok, motivo = self._desagendar_nativa(conversa_id, i[2:])
                if not ok:
                    return False, motivo
        if locais:
            self._apagar_copias(locais)
            self.banco.tirar_agendadas(locais, self.conta.id)
        return True, ""

    def mudar_horario_agendada(self, conversa_id, id_, quando):
        if str(id_).startswith("n:"):
            antiga = self._minhas_lidas().get(id_[2:])
            if antiga is None:
                return False, "essa mensagem já foi entregue"
            if not self.agenda_nativa(quando):
                return False, ("o horário precisa ficar de 10 minutos a "
                               "14 dias à frente")
            if antiga.get("anexo") and antiga.get("interna"):
                from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
                interna = Message()
                interna.MergeFromString(base64.b64decode(antiga["interna"]))
                ficha = {k: antiga[k] for k in (
                    "texto", "legenda", "resposta_a", "mencoes", "anexo")
                    if k in antiga}
                try:
                    self._enviar_agendada(conversa_id, interna, quando, ficha)
                except Exception as e:
                    log.warning("reagendar no WhatsApp falhou: %r", e)
                    return False, ("o WhatsApp não aceitou o agendamento "
                                   "(%s)" % type(e).__name__)
                return self._desagendar_nativa(conversa_id, id_[2:],
                                               apagar_copia=False)
            ok, motivo = self.agendar_texto(
                conversa_id, antiga.get("texto", ""), quando,
                antiga.get("resposta_a", ""), antiga.get("mencoes"))
            if not ok:
                return False, motivo
            return self._desagendar_nativa(conversa_id, id_[2:])
        self.banco.mudar_agendada(id_, quando.timestamp(), self.conta.id)
        return True, ""

    def _fechar_nativas(self, agora):
        """As agendadas no WhatsApp cuja hora chegou: o servidor ja entregou;
        aqui entram na conversa como enviadas (se ainda nao entraram)."""
        with _TRAVA_AGENDADAS:
            dados = self._minhas_lidas()
            prontas = [(k, v) for k, v in dados.items()
                       if float(v.get("quando") or 0) <= agora]
            if not prontas:
                return
            for k, _ in prontas:
                dados.pop(k, None)
            self._minhas_gravar(dados)
        for id_, x in prontas:
            try:
                resp = types.SimpleNamespace(
                    ID=id_, Timestamp=int(x["quando"] * 1000))
                a = x.get("anexo")
                if a:
                    copia = a.get("copia") or ""
                    self._registrar_enviada(
                        resp, x["conversa"], x.get("legenda", ""),
                        x.get("resposta_a", ""), tipo=a.get("tipo"),
                        segundos=a.get("segundos", 0),
                        nome_arquivo=a.get("nome", ""),
                        tamanho=a.get("tamanho", 0),
                        arquivo=(copia, True) if copia and
                        os.path.isfile(copia) else None)
                    continue
                self._registrar_enviada(
                    resp, x["conversa"], x.get("texto", ""),
                    x.get("resposta_a", ""))
            except Exception:
                log.warning("não registrei a agendada entregue",
                            exc_info=True)

    def vencidas_da_agenda(self, agora, tolerancia):
        """(prontas, atrasadas) das que chegaram na hora. As que passaram da
        hora por mais que `tolerancia` segundos (o programa estava fechado ou
        sem conexao) ficam marcadas como atrasadas: a pessoa decide."""
        prontas, atrasadas = [], []
        self._fechar_nativas(agora)
        for x in self.banco.agendadas_vencidas(self.conta.id, agora):
            (prontas if agora - x["quando"] <= tolerancia
             else atrasadas).append(x)
        if atrasadas:
            self.banco.marcar_agendadas_atrasadas(
                [x["id"] for x in atrasadas], self.conta.id)
        return prontas, atrasadas

    def enviar_agendada(self, id_):
        """Envia a agendada agora, pelo caminho de um texto comum, e a tira
        da agenda. False se ela ja nao existe."""
        x = self.banco.agendada(id_, self.conta.id)
        if x is None:
            return False
        try:
            mencoes = json.loads(x["mencoes"]) if x["mencoes"] else None
        except ValueError:
            mencoes = None
        self.banco.tirar_agendadas([id_], self.conta.id)
        anexo = self._anexo_da_agendada(x)
        if anexo is not None:
            if not os.path.isfile(anexo.caminho):
                log.warning("agendada com arquivo que sumiu: %s", anexo.nome)
                self.barramento.publicar(ev.EnvioFalhou(
                    self.conta.id, x["conversa_id"], x["texto"],
                    "o arquivo agendado não existe mais",
                    devolver_texto=False, tipo=anexo.tipo,
                    nome_arquivo=anexo.nome))
                return True
            self.enviar_arquivo(x["conversa_id"], anexo, x["texto"],
                                x["resposta_a"], mencoes)
            log.info("%s agendado enviado (%d bytes)", anexo.tipo,
                     anexo.tamanho)
            return True
        self.enviar_texto(x["conversa_id"], x["texto"], x["resposta_a"],
                          mencoes)
        log.info("mensagem agendada enviada (%d caracteres)", len(x["texto"]))
        return True

    def descartar_agendadas(self, ids):
        self._apagar_copias(ids)
        self.banco.tirar_agendadas(ids, self.conta.id)

    def enviar_contatos(self, conversa_id, contatos):
        contatos = list(contatos)
        self._fila.put(lambda: self._enviar_contatos(conversa_id, contatos))

    def _enviar_contatos(self, cid, contatos):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
        mensagem = Message()
        if len(contatos) == 1:
            mensagem.contactMessage.displayName = contatos[0][0]
            mensagem.contactMessage.vcard = cartoes.vcard(*contatos[0])
        else:
            mensagem.contactsArrayMessage.displayName = \
                "%d contatos" % len(contatos)
            for nome, telefone in contatos:
                mensagem.contactsArrayMessage.contacts.add(
                    displayName=nome,
                    vcard=cartoes.vcard(nome, telefone))
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            resp = self.cliente.send_message(self._jid(cid), com_expiracao(
                mensagem, self._prazo_da_conversa(cid)))
        except Exception as e:
            log.warning("enviar contatos falhou: %s", type(e).__name__)
            self._avisar("Não consegui enviar %s (%s)." % (
                "o contato" if len(contatos) == 1 else "os contatos",
                "sem conexão" if isinstance(e, ConnectionError)
                else type(e).__name__), False)
            return
        self._registrar_enviada(
            resp, cid, conteudo_de(mensagem)[1], tipo=m.OUTRO,
            pessoas=contatos_da_mensagem(mensagem))

    PODE_CRIAR_ENQUETE = True

    PODE_ENQUETE_AVANCADA = True

    def criar_enquete(self, conversa_id, pergunta, opcoes, multipla,
                      anonima=True, avancada=None):
        self._fila.put(lambda: self._criar_enquete(
            conversa_id, pergunta, list(opcoes), multipla, avancada))

    @staticmethod
    def tornar_enquete_avancada(criada, opcoes, avancada):
        """Poe na enquete montada pela DLL as caracteristicas novas (quiz,
        ocultar quem votou, aceitar opcoes, prazo) e a move para o campo
        `pollCreationMessageV6`, que e o que o aplicativo do celular usa
        para esses tipos. Devolve o dicionario das extras guardadas."""
        nome = next((n for n in CRIACAO_DE_ENQUETE
                     if criada.HasField(n)), None)
        if nome is None:
            raise ValueError("a DLL não devolveu uma enquete")
        enquete = getattr(criada, nome)
        extras = {}
        pos = avancada.get("quiz")
        if isinstance(pos, int) and 0 <= pos < len(opcoes):
            enquete.pollType = 1
            enquete.selectableOptionsCount = 1
            enquete.correctAnswer.optionName = opcoes[pos]
            extras.update(quiz=True, correta=pos, maximo=1)
        if avancada.get("oculta"):
            enquete.hideParticipantName = True
            extras["anonima"] = True
        if avancada.get("permite_adicionar"):
            enquete.allowAddOption = True
            extras["permite_adicionar"] = True
        if avancada.get("encerra_em"):
            enquete.endTime = int(avancada["encerra_em"])
            extras["encerra_em"] = int(avancada["encerra_em"])
        enquete.pollContentType = 1             # PollContentType.TEXT
        if nome != "pollCreationMessageV6":
            copia = type(enquete)()
            copia.CopyFrom(enquete)
            criada.ClearField(nome)
            criada.pollCreationMessageV6.CopyFrom(copia)
        return extras

    def _criar_enquete(self, cid, pergunta, opcoes, multipla,
                       avancada=None):
        extras = {}
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            from neonize.utils.enum import VoteType
            jid = self._jid(cid)
            criada = self.cliente.build_poll_vote_creation(
                pergunta, opcoes,
                VoteType.MULTIPLE if multipla else VoteType.SINGLE)
            if avancada:
                extras = self.tornar_enquete_avancada(
                    criada, opcoes, avancada)
            resp = self.cliente.send_message(
                jid, com_expiracao(criada, self._prazo_da_conversa(cid)))
        except Exception as e:
            log.warning("criar enquete falhou: %s: %s", type(e).__name__,
                        str(e)[:200])
            self._avisar("Não consegui criar a enquete (%s)." %
                         ("sem conexão" if isinstance(e, ConnectionError)
                          else type(e).__name__), False)
            return
        enquete = {"pergunta": pergunta, "opcoes": opcoes,
                   "maximo": len(opcoes) if multipla else 1}
        enquete.update(extras)
        self._registrar_enviada(
            resp, cid, ("quiz: " if extras.get("quiz") else "enquete: ")
            + pergunta, tipo=m.OUTRO, enquete=enquete)

    PODE_VOTAR = True

    def votar_enquete(self, mensagem, escolhas):
        self._fila.put(lambda: self._votar_enquete(mensagem, escolhas))

    def _votar_enquete(self, msg, escolhas):
        cid = msg.conversa_id
        enq = m.enquete_de(msg)
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            if not enq:
                raise ValueError("não é uma enquete")
            eu = self.cliente.get_me().JID
            if cid.endswith("@newsletter"):
                # canal: sem a chave secreta das enquetes comuns ("original
                # message secret key not found" no log de 23/10/2026); o voto
                # vai em claro, pela funcao da DLL do Aurora Social
                self._votar_em_canal(cid, enq, escolhas)
            else:
                if msg.minha:
                    autor = eu
                else:
                    individual = not cid.endswith("@g.us")
                    rem = msg.remetente or (cid if individual else "")
                    if not rem:
                        raise ValueError("sem o remetente da enquete")
                    autor = _jid_obj(*jid_de_texto(rem))
                chat = self._jid(cid)
                enquete_info = info_da_mensagem(
                    chat, autor, msg.id, bool(msg.minha),
                    cid.endswith("@g.us"))
                nomes = [enq["opcoes"][i] for i in escolhas]
                self.cliente.send_message(
                    chat, self.cliente.build_poll_vote(enquete_info, nomes))
        except _VotoSemSuporte as e:
            self._avisar(str(e), False)
            return
        except Exception as e:
            log.warning("voto em enquete falhou: %s: %s", type(e).__name__,
                        str(e)[:200])
            self._avisar("Não consegui enviar o voto (%s)." %
                         type(e).__name__, False)
            return
        quem_id = jid_texto(eu)

        def aplicar(x):
            atual = dict(m.extras_de(x)["enquete"])
            votos = dict(m.enquete_de(x)["votos"])
            votos[quem_id] = {"nome": "Você", "escolhas": list(escolhas)}
            atual["votos"] = votos
            atual["meus"] = list(escolhas)
            m.atualizar_extras(x, enquete=atual)
        self._alterar(cid, msg.id, aplicar, "enquete", "Você")

    def _votar_em_canal(self, cid, enq, escolhas):
        """Voto em enquete de canal: o canal nao e cifrado, entao o voto vai
        em claro (SHA-256 do texto de cada opcao marcada), com o id que o
        servidor deu a enquete. Funcao VotarEmEnqueteDeCanal da DLL do
        Aurora Social; ela so envia, nao espera o ack do servidor."""
        dll = getattr(self.cliente, "_NewClient__client", None)
        funcao = getattr(dll, "VotarEmEnqueteDeCanal", None)
        if funcao is None:
            raise _VotoSemSuporte(
                "Esta versão do componente do WhatsApp ainda não vota em "
                "enquetes de canais. Vote pelo celular.")
        servidor_id = int(enq.get("servidor_id") or 0)
        if servidor_id <= 0:
            raise _VotoSemSuporte(
                "Esta enquete chegou antes do Aurora Social guardar o número que "
                "o WhatsApp precisa para o voto. Vote pelo celular; as "
                "próximas enquetes do canal já funcionam.")
        hashes = ",".join(
            hashlib.sha256(enq["opcoes"][i].encode("utf-8")).hexdigest()
            for i in escolhas)
        texto = ctypes.c_char_p
        funcao.argtypes = [texto, texto, ctypes.c_longlong, texto]
        funcao.restype = texto
        uuid_ = self.cliente.uuid
        r = funcao(uuid_ if isinstance(uuid_, bytes) else str(uuid_).encode(),
                   cid.encode(), servidor_id, hashes.encode()).decode()
        if not r.startswith("ok:"):
            raise RuntimeError(r[5:] if r.startswith("erro:") else r)

    def _alterar(self, cid, alvo, aplicar, motivo, quem="", emoji=""):
        """Aplica `aplicar` a mensagem guardada, grava e avisa a interface.
        Se a mensagem e de antes do Aurora Social guardar, nao faz nada."""
        x = self.banco.mensagem(self.conta.id, cid, alvo)
        if x is None:
            log.info("%s de uma mensagem que não está guardada: id=%s "
                     "conversa=%s", motivo, alvo, cid)
            return
        aplicar(x)
        self.banco.salvar_mensagens([x])
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, cid, x, motivo, quem, emoji))

    def baixar_arquivo(self, msg, base, progresso, cancelado):
        dados = self.banco.ficha(msg.conta_id, msg.conversa_id, msg.id)
        if dados is None:
            raise ErroMidia(
                "Esta mídia chegou antes do Aurora Social guardar os dados para "
                "baixá-la. Só as mídias recebidas daqui para a frente, ou do "
                "histórico de um novo pareamento, podem ser baixadas.")
        if not self._conectada or self.cliente is None:
            raise ErroMidia("Sem conexão com o WhatsApp.")
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
        caminho = armazem.com_extensao(base, armazem.extensao(
            mime_da_ficha(dados), msg.tipo, msg.nome_arquivo))
        parcial = caminho + ".parte"
        if cancelado():
            raise DownloadCancelado()
        progresso(0)
        try:
            mensagem = Message.FromString(dados)
            try:
                self._baixar_para(mensagem, parcial, msg, progresso, cancelado)
            except Exception as e:
                if cancelado():
                    raise
                if not midia_expirou(e):
                    # arquivo do Muse (chega como documento): a chave pode
                    # ser a de outro tipo de midia ("invalid media hmac",
                    # relato de 19/12/2026); tenta os outros tipos
                    if not self._baixar_como_outro_tipo(
                            mensagem, parcial, msg, progresso, cancelado):
                        raise
                else:
                    log.info("mídia expirou no servidor (%s)", msg.tipo)
                    self._pedir_midia_ao_celular(msg, mensagem, cancelado)
                    self._baixar_para(mensagem, parcial, msg, progresso,
                                      cancelado)
            if cancelado():
                raise DownloadCancelado()
            if not os.path.splitext(caminho)[1]:
                # sem nome nem tipo (anexo do Muse): o conteudo diz o que e,
                # para o arquivo abrir no programa certo
                caminho += armazem.extensao_pelo_conteudo(parcial)
            os.replace(parcial, caminho)
        except (DownloadCancelado, ErroMidia):
            raise
        except Exception as e:
            if cancelado():
                raise DownloadCancelado()
            log.warning("download falhou: %s", type(e).__name__)
            raise ErroMidia("O WhatsApp não entregou a mídia (%s). Ela pode "
                            "ter expirado no servidor." % type(e).__name__)
        finally:
            if os.path.exists(parcial):
                os.remove(parcial)
        progresso(100)
        return caminho

    def _baixar_como_outro_tipo(self, mensagem, parcial, msg, progresso,
                                cancelado):
        """True se algum outro tipo de midia (a chave de cifra muda com o
        tipo) baixou o arquivo de um documento."""
        for outra in variantes_de_documento(mensagem):
            if cancelado():
                return False
            try:
                self._baixar_para(outra, parcial, msg, progresso, cancelado)
                log.info("arquivo baixado como outro tipo de mídia (%s)",
                         [f.name for f, _ in outra.ListFields()][0])
                return True
            except Exception as e:
                log.info("tentativa como outro tipo falhou: %s",
                         type(e).__name__)
                if os.path.exists(parcial):
                    os.remove(parcial)
        return False

    def _baixar_para(self, mensagem, parcial, msg, progresso, cancelado):
        if self._tem_transferencias():
            self._baixar_por_arquivo(mensagem, parcial, msg, progresso,
                                     cancelado)
        else:
            self.cliente.download_any(mensagem, parcial)

    def baixar_audio_da_figurinha(self, msg, cancelado):
        """Baixa o audio embutido numa figurinha com som (separado da
        imagem, que `baixar_arquivo` ja baixa): o `stickerMessage` traz um
        `audioMessage` com chave e URL proprias. Levanta ErroMidia se a
        figurinha nao tiver audio ou os dados nao estiverem mais guardados."""
        guardado = armazem.audio_baixado(msg)      # tambem o das enviadas
        if guardado:
            return guardado
        dados = self.banco.ficha(msg.conta_id, msg.conversa_id, msg.id)
        if dados is None:
            raise ErroMidia(
                "Esta mídia chegou antes do Aurora Social guardar os dados para "
                "baixá-la. Só as mídias recebidas daqui para a frente, ou do "
                "histórico de um novo pareamento, podem ser baixadas.")
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
        mensagem = Message.FromString(dados)
        if not mensagem.HasField("stickerMessage") or not \
                mensagem.stickerMessage.HasField("audioMessage"):
            raise ErroMidia("Esta figurinha não tem áudio.")
        audio = mensagem.stickerMessage.audioMessage
        caminho = armazem.com_extensao(
            armazem.caminho_base_audio(msg),
            armazem.extensao(audio.mimetype, m.AUDIO))
        if os.path.isfile(caminho):
            return caminho
        if not self._conectada or self.cliente is None:
            raise ErroMidia("Sem conexão com o WhatsApp.")
        if cancelado():
            raise DownloadCancelado()
        parcial = caminho + ".parte"
        try:
            self.cliente.download_any(Message(audioMessage=audio), parcial)
            if cancelado():
                raise DownloadCancelado()
            os.replace(parcial, caminho)
        except DownloadCancelado:
            raise
        except Exception as e:
            if cancelado():
                raise DownloadCancelado()
            log.warning("download do áudio da figurinha falhou: %s",
                       type(e).__name__)
            raise ErroMidia("O WhatsApp não entregou o áudio da figurinha. "
                            "Ele pode ter expirado no servidor.")
        finally:
            if os.path.exists(parcial):
                os.remove(parcial)
        return caminho

    def _funcoes_de_pedir_midia(self):
        """As funcoes da DLL que pedem a midia ao celular, com os tipos que o
        ctypes precisa; None numa DLL sem elas."""
        dll = self.cliente._NewClient__client
        try:
            inicio, espera, cancela = (dll.MediaRetryStart, dll.MediaRetryWait,
                                       dll.MediaRetryCancel)
        except AttributeError:
            return None
        texto = ctypes.c_char_p
        inicio.argtypes = [texto, texto, texto, texto, ctypes.c_int, texto,
                           ctypes.c_int]
        inicio.restype = texto
        espera.argtypes = [texto, texto, ctypes.c_int]
        espera.restype = texto
        cancela.argtypes = [texto, texto]
        cancela.restype = None
        return inicio, espera, cancela

    def _pedir_midia_ao_celular(self, msg, mensagem, cancelado):
        """A midia expirou no servidor: pede ao celular que a envie de novo e
        poe em `mensagem` (e na ficha guardada) o caminho novo."""
        cid = msg.conversa_id
        sub = next((getattr(mensagem, c) for c in CAMPOS_MIDIA
                    if mensagem.HasField(c)), None)
        funcoes = self._funcoes_de_pedir_midia()
        servidor = jid_de_texto(cid)[1]
        if sub is None or not sub.mediaKey or funcoes is None or                 servidor not in ("s.whatsapp.net", "lid", "g.us"):
            raise ErroMidia("A mídia expirou no WhatsApp.")
        if time.time() < self._celular_mudo_ate:
            raise CelularSemResposta(TEXTO_CELULAR_MUDO)
        agora = time.time()
        if agora - self._midia_avisada_em >= 60:
            self._midia_avisada_em = agora
            self._avisar("A mídia expirou no WhatsApp. Pedindo ao celular, "
                         "pode levar alguns segundos.")
        if msg.minha:
            eu = self.cliente.get_me().JID
            remetente = "%s@%s" % (eu.User, eu.Server)
        else:
            remetente = _sem_aparelho(msg.remetente or cid)
        inicio, espera, cancela = funcoes
        uuid_, idm = self.cliente.uuid, msg.id.encode()
        erro = inicio(uuid_, cid.encode(), remetente.encode(), idm,
                      1 if msg.minha else 0, sub.mediaKey, len(sub.mediaKey))
        if erro:
            log.warning("pedido de mídia ao celular falhou: %s",
                        erro.decode(errors="replace")[:200])
            raise ErroMidia("Não consegui pedir a mídia ao celular.")
        limite = time.monotonic() + ESPERA_DO_CELULAR
        while True:
            if cancelado():
                cancela(uuid_, idm)
                raise DownloadCancelado()
            resposta = (espera(uuid_, idm, 500) or b"").decode(errors="replace")
            if resposta:
                break
            if time.monotonic() >= limite:
                cancela(uuid_, idm)
                self._celular_mudo_ate = time.time() + PAUSA_SEM_CELULAR
                log.info("o celular não respondeu ao pedido de mídia")
                raise CelularSemResposta(TEXTO_CELULAR_MUDO)
        if resposta == "sem_midia":
            log.info("o celular não tem mais a mídia")
            raise MidiaForaDoCelular("A mídia expirou no WhatsApp e o celular "
                                     "também não a tem mais.")
        if not resposta.startswith("ok:"):
            log.warning("pedido de mídia ao celular: %s", resposta[:200])
            raise ErroMidia("O celular não conseguiu enviar a mídia de novo.")
        log.info("o celular enviou a mídia de novo")
        sub.directPath = resposta[3:]
        sub.ClearField("URL")          # senao o download insiste no endereco velho
        self.banco.salvar_fichas([(self.conta.id, cid, msg.id,
                                   mensagem.SerializeToString())])

    def _tem_transferencias(self):
        """A DLL baixa e envia por arquivo, com progresso e cancelamento?"""
        funcao = getattr(self.cliente, "tem_transferencias", None)
        try:
            return bool(funcao and funcao())
        except Exception:
            return False

    def _baixar_por_arquivo(self, mensagem, parcial, msg, progresso,
                            cancelado):
        """Baixa direto para o arquivo; o avanco vem do tamanho dele em
        relacao ao tamanho da midia (so nao ha porcentagem se a mensagem nao
        traz o tamanho)."""
        chave = "dl-" + uuid.uuid4().hex
        fim = threading.Event()

        def vigiar():
            ultimo = 0
            while not fim.wait(0.3):
                if cancelado():
                    self.cliente.transfer_cancel(chave)
                    return
                if msg.tamanho and os.path.exists(parcial):
                    pct = min(99, int(os.path.getsize(parcial) * 100 /
                                      msg.tamanho))
                    if pct > ultimo:
                        ultimo = pct
                        progresso(pct)
        vigia = threading.Thread(target=vigiar, daemon=True,
                                 name="whatsapp-vigia-download")
        vigia.start()
        try:
            self.cliente.download_any_to_file(mensagem, parcial, chave)
        finally:
            fim.set()
            vigia.join(2)

    def _guardar_status(self, msg, evento, origem, info):
        """Um status (story): vira uma mensagem na "conversa" de status de
        quem o publicou, para ver, ouvir, responder e curtir como numa
        conversa. A midia fica baixavel (a ficha vai junto)."""
        autor_id = self._id_da_conversa(origem.Sender)
        sid = PREFIXO_STATUS + autor_id
        meu = bool(origem.IsFromMe)
        nome = "Você" if meu else self._nome_contato(
            origem.Sender, info.Pushname or nome_verificado(info))
        msg.conversa_id, msg.autor, msg.remetente = sid, nome, autor_id
        if msg.tipo in armazem.BAIXAVEIS:
            ficha = ficha_de(desembrulhar(evento.Message))
            if ficha:
                self.banco.salvar_fichas([(self.conta.id, sid, msg.id,
                                           ficha)])
        titulo = "Meu status" if meu else "Status de " + nome
        with self._trava:
            conv = self._conversas.get(sid)
            if conv is None:
                conv = m.Conversa(self.conta.id, sid, titulo, self.servico,
                                  "status", data=msg.data)
                self._conversas[sid] = conv
            conv.nome = titulo
            conv.data = max(conv.data, msg.data)
            if not meu:
                conv.nao_lidas += 1
                self._nao_lidas.setdefault(sid, []).append(
                    (msg.id, origem.Sender))
        self.banco.salvar_conversas([conv])
        self.banco.salvar_mensagens([msg])
        self.barramento.publicar(ev.MensagemNova(msg, conv, silenciosa=True))
        log.info("status guardado (%s)", msg.tipo)
        self._fila.put(self._limpar_status_antigos)

    PODE_PUBLICAR_STATUS = True
    PODE_ENVIAR_FIGURINHA = True

    def publicar_status(self, texto, anexo=None, publico="contatos",
                        mencoes=()):
        """Publica o status de texto, foto, video ou voz. Quem ve e o que a
        conta escolheu para o status no celular (contatos, exceto ou so
        alguns), mais as pessoas de `mencoes`, que tambem recebem um aviso."""
        threading.Thread(target=self._publicar_status,
                         args=(texto, anexo, False, tuple(mencoes)),
                         daemon=True, name="whatsapp-status").start()

    def _enviar_status_com_mencoes(self, mensagem, mencoes):
        """-> (resposta, quantos avisos nao sairam). Na DLL, porque o neonize
        nao deixa acrescentar ao envio o que a mencao precisa."""
        funcao = self.cliente._NewClient__client.StatusComMencoes
        texto = ctypes.c_char_p
        funcao.argtypes = [texto, texto, ctypes.c_int, texto]
        funcao.restype = texto
        dados = mensagem.SerializeToString()
        uuid = self.cliente.uuid
        r = funcao(uuid if isinstance(uuid, bytes) else str(uuid).encode(),
                   dados, len(dados), ",".join(mencoes).encode()).decode()
        if not r.startswith("ok:"):
            raise RuntimeError(r)
        _, id_, quando, falhas = r.split(":")
        return types.SimpleNamespace(ID=id_, Timestamp=int(quando)), int(falhas)

    PODE_RECOMPARTILHAR_STATUS = True

    def recompartilhar_status(self, texto, anexo=None):
        """O conteudo do status de outra pessoa sai como status meu, com a
        marca de recompartilhado."""
        threading.Thread(target=self._publicar_status,
                         args=(texto, anexo, True), daemon=True,
                         name="whatsapp-status").start()

    @staticmethod
    def _contexto_de_recompartilhado():
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import ContextInfo
        ctx = ContextInfo(statusAttributionType=ContextInfo.RESHARED_FROM_POST)
        marca = ctx.statusAttributions.add()
        marca.type = marca.RESHARE
        marca.statusReshare.source = marca.statusReshare.INTERNAL_RESHARE
        return ctx

    def _publicar_status(self, texto, anexo, recompartilhado=False,
                         mencoes=()):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ExtendedTextMessage, Message)
        ctx = self._contexto_de_recompartilhado() if recompartilhado else None
        avisos_perdidos = 0
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            destino = _jid_obj("status", "broadcast")
            if anexo is None:
                mensagem = Message(extendedTextMessage=ExtendedTextMessage(
                    text=texto, textArgb=0xFFFFFFFF,
                    backgroundArgb=0xFF1B8755, font=0))
                if ctx is not None:
                    mensagem.extendedTextMessage.contextInfo.MergeFrom(ctx)
                if mencoes:
                    resp, avisos_perdidos = self._enviar_status_com_mencoes(
                        mensagem, mencoes)
                else:
                    resp = self.cliente.send_message(destino, mensagem)
            elif anexo.tipo == m.FOTO and ctx is None and not mencoes:
                resp = self.cliente.send_image(destino, anexo.caminho,
                                               caption=texto or None)
            else:
                mensagem = self._com_contexto(
                    self._mensagem_de_midia(anexo, texto), ctx)
                if mensagem.HasField("audioMessage"):
                    mensagem.audioMessage.backgroundArgb = 0xFF1B8755
                if mencoes:
                    resp, avisos_perdidos = self._enviar_status_com_mencoes(
                        mensagem, mencoes)
                else:
                    resp = self.cliente.send_message(destino, mensagem)
        except Exception as e:
            log.warning("publicar status falhou: %s: %s", type(e).__name__,
                        str(e)[:300], exc_info=True)
            motivo = "sem conexão" if isinstance(e, ConnectionError) else \
                "erro do WhatsApp (%s)" % type(e).__name__
            self._avisar("Não consegui publicar o status: %s." % motivo)
            return
        log.info("status publicado (recompartilhado: %s, %s)", recompartilhado,
                 anexo.tipo if anexo is not None else "texto")
        self._guardar_meu_status(resp, texto, anexo)
        if avisos_perdidos:
            self._avisar("Status publicado, mas o aviso não chegou a %d das "
                         "pessoas mencionadas." % avisos_perdidos)
        elif mencoes:
            self._avisar("Status publicado, com %d %s." % (
                len(mencoes), "pessoa mencionada" if len(mencoes) == 1
                else "pessoas mencionadas"))
        else:
            self._avisar("Status recompartilhado." if recompartilhado
                         else "Status publicado.")

    def _guardar_meu_status(self, resp, texto, anexo):
        """O status que acabei de publicar entra em "Meu status"."""
        eu = jid_texto(self.cliente.get_me().JID)
        sid = PREFIXO_STATUS + eu
        with self._trava:
            if sid not in self._conversas:
                self._conversas[sid] = m.Conversa(
                    self.conta.id, sid, "Meu status", self.servico, "status",
                    data=time.time())
        campos = {}
        if anexo is not None:
            campos = dict(tipo=anexo.tipo, segundos=anexo.segundos,
                          nome_arquivo=anexo.nome, tamanho=anexo.tamanho)
        msg = self._registrar_enviada(
            resp, sid, texto, remetente=eu,
            arquivo=(anexo.caminho, anexo.temporario) if anexo else None,
            **campos)
        return msg

    def _limpar_status_antigos(self):
        """Apaga os status com mais de um dia (o WhatsApp tambem os tira) e
        as "conversas" que ficaram vazias."""
        limite = time.time() - VALIDADE_STATUS
        mudou = False
        for sid in [c.id for c in list(self._conversas.values())
                    if c.tipo == "status"]:
            msgs = self.banco.mensagens(self.conta.id, sid, 10 ** 6)
            velhas = [(self.conta.id, sid, x.id) for x in msgs
                      if x.data < limite]
            if velhas:
                # apaga tambem os arquivos baixados (so o banco deixava a
                # midia orfa no disco)
                limpeza.apagar_mensagens(self.banco, velhas)
                mudou = True
            if len(velhas) == len(msgs):
                self.banco.apagar_conversa(self.conta.id, sid, 0)
                armazem.apagar_conversa(self.conta.id, sid)
                with self._trava:
                    self._conversas.pop(sid, None)
                    self._nao_lidas.pop(sid, None)
        if mudou:
            self._publicar_conversas()

    def responder_status(self, mensagem, texto):
        """Resposta em particular ao status: vai para a conversa com quem o
        publicou, citando o status."""
        autor = mensagem.remetente
        if not autor or mensagem.minha:
            return
        self._fila.put(lambda: self._enviar(
            autor, texto, RESPOSTA_A_STATUS + mensagem.id))

    def carregar_mensagens(self, conversa_id, limite=50):
        msgs = self.banco.mensagens(self.conta.id, conversa_id,
                                    max(limite, 100))
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, msgs))
        if conversa_id.endswith("@g.us"):
            # pode ir a rede: nunca na abertura da conversa
            self._fila.put(lambda: self._rever_mencoes_do_grupo(conversa_id))

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        self._fila.put(lambda: self._enviar(conversa_id, texto, resposta_a,
                                            mencoes=mencoes,
                                            encaminhada=encaminhada))

    @staticmethod
    def _como_encaminhada(mensagem):
        """Poe o rotulo de encaminhada (ContextInfo.isForwarded) na mensagem
        de texto ja montada; texto simples vira texto estendido, que e o que
        leva contexto."""
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ExtendedTextMessage)
        if mensagem.HasField("conversation"):
            texto = mensagem.conversation
            mensagem.ClearField("conversation")
            mensagem.extendedTextMessage.CopyFrom(
                ExtendedTextMessage(text=texto))
        if mensagem.HasField("extendedTextMessage"):
            ctx = mensagem.extendedTextMessage.contextInfo
            ctx.isForwarded = True
            ctx.forwardingScore = max(1, ctx.forwardingScore)
        return mensagem

    @staticmethod
    def _marcar_para_robo(mensagem):
        """O app oficial anexa, em toda mensagem para a Meta AI/Muse
        (conversa @bot), o fuso e as respostas ricas que ele entende
        (messageContextInfo.botMetadata); o Muse nao respondia ao texto sem
        isso (relato da Tamara, visto ao vivo em 14/12/2026)."""
        try:
            from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
                MessageContextInfo)
            try:
                from tzlocal import get_localzone_name
                fuso = get_localzone_name() or "America/Sao_Paulo"
            except Exception:
                fuso = "America/Sao_Paulo"
            if not mensagem.HasField("messageContextInfo"):
                mensagem.messageContextInfo.CopyFrom(MessageContextInfo())
            # o WhatsApp Web manda o segredo da mensagem (dele sai o
            # reporting_token do stanza); o Muse ignorava o texto sem ele
            import os
            mensagem.messageContextInfo.messageSecret = os.urandom(32)
            bot = mensagem.messageContextInfo.botMetadata
            bot.timezone = fuso
            # igual ao WhatsApp Web: so fuso e capacidades (sem metricas nem
            # thread, que so o celular manda)
            # lista exata (26 capacidades, na ordem) capturada do WhatsApp Web
            # (valores novos nao existem no enum da biblioteca: entram pelos bytes)
            _caps = bytes([8, 2, 21, 6, 26, 34, 24, 31, 7, 3, 37, 41, 39, 42,
                           43, 49, 48, 65, 61, 72, 76, 78, 81, 77, 79, 83])
            bot.capabilityMetadata.ParseFromString(
                bytes([0x0a, len(_caps)]) + _caps)
            # o Web tambem manda limitSharingV2 (todos os campos no padrao)
            ls = mensagem.messageContextInfo.limitSharingV2
            ls.sharingLimited = False
            ls.trigger = 0
            ls.initiatedByMe = False
            ls.limitSharingSettingTimestamp = 0
            log.info("texto para a Meta AI/Muse no formato do Web "
                     "(fuso %s)", fuso)
        except Exception:
            log.exception("marcar a mensagem para a Meta AI/Muse")
        return mensagem

    def _jid(self, conversa_id):
        from neonize.utils.jid import build_jid
        usuario, servidor = conversa_id.split("@", 1)
        if servidor == "s.whatsapp.net":
            lid = self.__dict__.get("_lids_consultados", {}).get(usuario)
            if lid is not None:
                return build_jid(*lid)
        return build_jid(usuario, servidor)

    def _mencoes_no_texto(self, texto, mencoes):
        """(texto, [JID de quem foi mencionado]): cada '@Nome' escolhido na
        caixa vira '@numero', que e como o WhatsApp mostra a mencao."""
        if not mencoes:
            return texto, []
        jids = []

        def trocar(men):
            usuario, servidor = jid_de_texto(men.get("id", ""))
            jids.append(jid_texto(_jid_obj(usuario, servidor)))
            return "@" + usuario
        novo, _ = nucleo_mencoes.aplicar(texto, mencoes, trocar)
        return novo, jids

    @staticmethod
    def _todos_no_texto(conversa_id, texto):
        """(texto, True) quando "@all" ou "@todos" menciona todos do grupo:
        o WhatsApp pede o texto com "@all" e nonJIDMentions = 1 no ContextInfo (o mesmo
        que o mentionAll do Baileys). Em grupo com mais de 32 membros so
        administradores podem; quem decide e o WhatsApp."""
        if not conversa_id.endswith("@g.us") or \
                not nucleo_mencoes.menciona_todos(texto):
            return texto, False
        return nucleo_mencoes.todos_para_enviar(texto), True

    def _mensagem_de_texto(self, conversa_id, texto, resposta_a, previa=None,
                           mencoes=None):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ContextInfo, ExtendedTextMessage, Message)
        campos = {}
        if previa:
            campos = {"matchedText": previa.get("url", ""),
                      "title": previa.get("titulo", ""),
                      "description": previa.get("descricao", "")}
        texto, jids = self._mencoes_no_texto(texto, mencoes)
        texto, todos = self._todos_no_texto(conversa_id, texto)
        if not resposta_a:
            if campos or jids or todos:
                ctx = ContextInfo(mentionedJID=jids) if jids or todos \
                    else None
                if todos:
                    ctx.nonJIDMentions = 1
                return Message(extendedTextMessage=ExtendedTextMessage(
                    text=texto, contextInfo=ctx, **campos))
            return Message(conversation=texto)
        if resposta_a.startswith(RESPOSTA_A_STATUS):
            return self._resposta_a_status(
                conversa_id, texto, resposta_a[len(RESPOSTA_A_STATUS):])
        ctx = self._contexto_da_resposta(conversa_id, resposta_a)
        if jids:
            ctx.mentionedJID.extend(jids)
        if todos:
            ctx.nonJIDMentions = 1
        return Message(extendedTextMessage=ExtendedTextMessage(
            text=texto, contextInfo=ctx, **campos))

    def _contexto_da_resposta(self, conversa_id, resposta_a):
        """O ContextInfo que cita a mensagem `resposta_a` da conversa."""
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ContextInfo, Message)
        remetente, citado = self._remetentes.get(resposta_a, ("", ""))
        if not remetente or not citado:
            # mensagem de antes desta abertura do app: busca no banco
            for x in self.banco.mensagens(self.conta.id, conversa_id, 1000):
                if x.id == resposta_a:
                    citado = citado or x.texto or m.conteudo(x)
                    if not remetente:
                        remetente = (self.conta.telefone.lstrip("+") +
                                     "@s.whatsapp.net") if x.minha else (
                            x.remetente or ("" if conversa_id.endswith(
                                "@g.us") else conversa_id))
                    break
        # resposta em particular a uma mensagem de grupo: a citada esta em
        # outra conversa; o WhatsApp quer saber qual, e o texto e o autor
        # vem de la
        grupo_de_origem = ""
        if not self.banco.mensagens_por_id(self.conta.id, [resposta_a],
                                           conversa_id):
            for x in self.banco.mensagens_por_id(self.conta.id,
                                                 [resposta_a]):
                grupo_de_origem = x.conversa_id
                citado = citado or x.texto or m.conteudo(x)
                remetente = remetente or x.remetente
                break
        ctx = ContextInfo(stanzaID=resposta_a,
                          quotedMessage=Message(conversation=citado or ""))
        if remetente:
            ctx.participant = remetente
        if grupo_de_origem:
            ctx.remoteJID = grupo_de_origem
        return ctx

    def _resposta_a_status(self, autor_id, texto, status_id):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ContextInfo, ExtendedTextMessage, Message)
        sid = PREFIXO_STATUS + autor_id
        citado = ""
        for x in self.banco.mensagens_por_id(self.conta.id, [status_id], sid):
            citado = x.texto or m.conteudo(x)
        ctx = ContextInfo(stanzaID=status_id, participant=autor_id,
                          remoteJID="status@broadcast",
                          quotedMessage=Message(conversation=citado))
        return Message(extendedTextMessage=ExtendedTextMessage(
            text=texto, contextInfo=ctx))

    def responder_acao(self, msg, acao):
        """Toca um botao de resposta (ou escolhe uma opcao de lista) de uma
        mensagem de empresa: manda a resposta citando a mensagem."""
        if acao.get("tipo") == "opcao_texto":
            # opcao numerada da Meta AI/Muse: e so uma mensagem de texto
            log.info("opção da Meta AI escolhida: %s",
                     acao.get("rotulo", "")[:80])
            self.enviar_texto(msg.conversa_id, acao.get("texto", ""))
            return
        if acao.get("tipo") == "aprovar_muse":
            log.info("permissão do Muse: %s", acao.get("rotulo", ""))
            self._fila.put(lambda: self._decidir_permissao(msg, acao))
            return
        descricao = "tipo=%s id=%r indice=%s" % (
            acao.get("tipo"), acao.get("id"), acao.get("indice"))
        log.info("resposta de botão: %s", descricao)
        self._fila.put(lambda: self._enviar(
            msg.conversa_id, acao.get("rotulo", ""), msg.id,
            lambda: self._variantes_da_acao(msg, acao), descricao))

    # ------------------------------------------- formularios (Flow)
    def buscar_formulario(self, msg, acao):
        """O `responseData` que a pagina do formulario pede (ver
        nucleo/ponte_flows): o JSON do formulario (publico, pelo id).
        Levanta RuntimeError com o motivo, ja em portugues."""
        import urllib.error
        import urllib.request
        from aurora_social import VERSAO
        from aurora_social.nucleo import ponte_flows as pf
        params = pf.parametros_do_botao(acao.get("params"))
        flow_id = str(params.get("flow_id") or acao.get("id") or "")
        if not flow_id.isdigit():
            raise RuntimeError("O botão não traz o número do formulário.")
        usuario, servidor = jid_de_texto(msg.conversa_id)
        if pf.formulario_consulta_a_empresa(params):
            # a pagina criptografa os pedidos a empresa com a chave publica
            # dela, que a Meta so entrega a quem apresenta o token do
            # aplicativo do WhatsApp Web; obter esse token exigiria acessar
            # o WhatsApp Web, que e exatamente o que o Aurora Social existe para
            # evitar. Sem a chave real, o formulario so mostraria "Ocorreu
            # um erro": melhor avisar e mandar preencher no celular.
            raise RuntimeError(
                "Este formulário consulta a empresa a cada tela e o "
                "Aurora Social ainda não dá suporte a esse conteúdo. Continue "
                "pelo celular ou pelo WhatsApp Web.")
        pedido = urllib.request.Request(
            pf.URL_DO_JSON % flow_id, headers={
                "User-Agent": "Aurora Social/" + VERSAO,
                "Accept": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=20) as r:
                flow_json = r.read().decode("utf-8")
            json.loads(flow_json)            # so confere que e um JSON
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.info("formulário: não baixei o JSON (%s)", type(e).__name__)
            raise RuntimeError("Não consegui baixar o formulário do "
                               "WhatsApp.")
        nome = ""
        conversa = self._conversas.get(msg.conversa_id)
        if conversa is not None:
            nome = conversa.nome or ""
        biz_jid = "%s@s.whatsapp.net" % usuario
        if servidor == "s.whatsapp.net":
            lid = self._lid_do_pn(_jid_obj(usuario, servidor))
            if lid is not None and getattr(lid, "User", ""):
                biz_jid = "%s@lid" % lid.User   # a pagina usa o LID
        elif servidor == "lid":
            biz_jid = "%s@lid" % usuario
        return pf.dados_do_formulario(
            params, flow_json, biz_jid=biz_jid,
            nome_da_empresa=nome)

    def responder_formulario(self, msg, acao, payload):
        """Manda a empresa o que o formulario concluido entregou."""
        from aurora_social.nucleo import ponte_flows as pf
        params = pf.parametros_do_botao(acao.get("params"))
        resposta = pf.resposta_final(payload, params.get("flow_token", ""))
        log.info("formulário: enviando a resposta (%d caracteres)",
                 len(resposta))
        self.responder_acao(msg, dict(acao, tipo="formulario_resposta",
                                      resposta=resposta, rotulo="Enviado"))

    def _variantes_da_acao(self, msg, acao):
        """[(nome, destino, Message, add_msg_secret)]: do mais parecido com o
        que o celular envia ao mais simples. O servidor recusa (479) o que
        considera invalido; as variantes seguintes so sao tentadas nesse
        caso, e nada foi entregue quando ele recusa."""
        from google.protobuf.json_format import ParseDict
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
        original = None
        bruto = m.extras_de(msg)["original"]
        if bruto:
            try:
                original = ParseDict(json.loads(bruto), Message(),
                                     ignore_unknown_fields=True)
            except Exception:
                original = None
        simples = Message(conversation=msg.texto or m.conteudo(msg))
        lid = msg.remetente if msg.remetente.endswith("@lid") else ""
        candidatas = []
        if original is not None:
            if lid:
                candidatas.append(("como o celular (conversa LID)", lid,
                                   original, True))
            candidatas.append(("citando a mensagem inteira",
                               msg.conversa_id, original, False))
        candidatas.append(("citação simples", msg.conversa_id, simples,
                           False))
        variantes = [(nome, dest, self._mensagem_de_acao(msg, acao, citada),
                      segredo)
                     for nome, dest, citada, segredo in candidatas]
        # Nota: o servidor recusa (479) a resposta de botao ou de lista com o
        # no <biz><buttons_response/> (ou <list_response/>) que o whatsmeow
        # poe sozinho; o WhatsApp Web nao manda esse no. A DLL de teste do
        # neonize (Backup\neonize-0.5.2-teste) vem sem ele (docs/neonize).
        # Embrulhar a resposta em "documento com legenda" tira o no mas o
        # servidor aceita e a empresa ignora a mensagem: nao fazer isso.
        return variantes

    def _mensagem_de_acao(self, msg, acao, citada=None):
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            ButtonsResponseMessage, ContextInfo, InteractiveResponseMessage,
            ListResponseMessage, Message, TemplateButtonReplyMessage)
        rotulo = acao.get("rotulo", "")
        tipo = acao.get("tipo", "")
        remetente = msg.remetente or (
            "" if msg.conversa_id.endswith("@g.us") else msg.conversa_id)
        if citada is None:
            citada = Message(conversation=msg.texto or m.conteudo(msg))
        ctx = ContextInfo(stanzaID=msg.id, quotedMessage=citada)
        if remetente:
            ctx.participant = remetente
        if tipo == "modelo":
            return Message(templateButtonReplyMessage=TemplateButtonReplyMessage(
                selectedID=acao.get("id", ""), selectedDisplayText=rotulo,
                selectedIndex=int(acao.get("indice", 0)), contextInfo=ctx))
        if tipo == "botoes":
            return Message(buttonsResponseMessage=ButtonsResponseMessage(
                selectedButtonID=acao.get("id", ""),
                selectedDisplayText=rotulo,
                type=ButtonsResponseMessage.DISPLAY_TEXT, contextInfo=ctx))
        if tipo == "lista":
            resp = ListResponseMessage(
                title=rotulo, description=acao.get("descricao", ""),
                listType=ListResponseMessage.SINGLE_SELECT, contextInfo=ctx)
            resp.singleSelectReply.selectedRowID = acao.get("id", "")
            return Message(listResponseMessage=resp)
        if tipo == "fluxo":
            resp = InteractiveResponseMessage(contextInfo=ctx)
            resp.body.text = rotulo
            resp.nativeFlowResponseMessage.name = "quick_reply"
            resp.nativeFlowResponseMessage.paramsJSON = json.dumps(
                {"display_text": rotulo, "id": acao.get("id", "")},
                ensure_ascii=False)
            resp.nativeFlowResponseMessage.version = 3
            return Message(interactiveResponseMessage=resp)
        if tipo == "formulario_resposta":
            resp = InteractiveResponseMessage(contextInfo=ctx)
            resp.body.text = rotulo or "Enviado"
            resp.body.format = InteractiveResponseMessage.Body.EXTENSIONS_1
            resp.nativeFlowResponseMessage.name = ACAO_DE_FORMULARIO
            resp.nativeFlowResponseMessage.paramsJSON = acao.get(
                "resposta", "{}")
            resp.nativeFlowResponseMessage.version = 3
            return Message(interactiveResponseMessage=resp)
        raise ValueError("ação desconhecida: %s" % tipo)

    def _enviar_variantes(self, variantes):
        """Tenta cada variante enquanto o servidor responder 479 (recusou o
        formato); qualquer outro erro, ou a ultima recusa, sobe."""
        for i, (nome, destino, mensagem, segredo) in enumerate(variantes):
            try:
                resp = self.cliente.send_message(
                    self._jid(destino), mensagem, add_msg_secret=segredo)
            except Exception as e:
                if i + 1 < len(variantes) and "479" in str(e):
                    log.info("resposta de botão recusada (479) na variante "
                             "'%s'; tentando a próxima", nome)
                    continue
                log.info("resposta de botão recusada na variante '%s'", nome)
                raise
            log.info("resposta de botão aceita na variante '%s'", nome)
            return resp

    def _enviar(self, conversa_id, texto, resposta_a, construir=None,
                descricao_acao="", mencoes=None, encaminhada=False):
        inicio = time.perf_counter()
        previa = {}
        try:
            if not self._conectada:
                raise ConnectionError("sem conexão")
            if conversa_id.endswith("@broadcast"):
                raise ListaDeTransmissao()
            if construir is None:
                previa = self._previa_ao_enviar(texto)
                mensagem = self._mensagem_de_texto(
                    conversa_id, texto, resposta_a, previa, mencoes)
                if encaminhada:
                    mensagem = self._como_encaminhada(mensagem)
                if conversa_id.endswith("@bot"):
                    mensagem = self._marcar_para_robo(mensagem)
                resp = self.cliente.send_message(
                    self._jid(conversa_id),
                    com_expiracao(mensagem,
                                  self._prazo_da_conversa(conversa_id)))
            else:
                resp = self._enviar_variantes(construir())
        except Exception as e:
            log.warning("envio falhou: %s: %s%s", type(e).__name__,
                        str(e)[:300],
                        (" (resposta de botão %s)" % descricao_acao)
                        if descricao_acao else "", exc_info=True)
            if isinstance(e, ConnectionError):
                motivo = "sem conexão"
            elif isinstance(e, ListaDeTransmissao):
                motivo = "listas de transmissão não aceitam envio pelo " \
                         "Aurora Social"
            else:
                motivo = "erro do WhatsApp (%s)" % type(e).__name__
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto, motivo,
                devolver_texto=construir is None))
            return
        log.info("texto enviado em %.2fs", time.perf_counter() - inicio)
        self._registrar_enviada(
            resp, conversa_id, texto,
            resposta_a="" if resposta_a.startswith(RESPOSTA_A_STATUS)
            else resposta_a, previa=previa, encaminhada=encaminhada)

    def _prazo_da_conversa(self, conversa_id):
        """Segundos das mensagens temporarias da conversa (0 = desligadas)."""
        with self._trava:
            conv = self._conversas.get(conversa_id)
        return int(conv.temporaria_s) if conv is not None else 0

    @staticmethod
    def _previa_ao_enviar(texto):
        """Com a opcao ligada, a previa do primeiro link do texto."""
        if not previa_links.LIGADAS["enviar"]:
            return {}
        url = previa_links.primeiro_link(texto)
        return previa_links.buscar(url) if url else {}

    def _registrar_enviada(self, resp, conversa_id, texto, resposta_a="",
                           arquivo=None, previa=None, enquete=None,
                           pessoas=None, encaminhada=False, **campos):
        """Guarda e publica a mensagem que o servidor confirmou. `arquivo`
        (origem, mover): copia a midia enviada para o armazem do app."""
        msg = m.Mensagem(self.conta.id, conversa_id, resp.ID, minha=True,
                         data=segundos(resp.Timestamp) or time.time(),
                         texto=texto, estado=m.ENVIADA, resposta_a=resposta_a,
                         **campos)
        msg.expira = m.expira_em(msg.data,
                                 self._prazo_da_conversa(conversa_id))
        if previa:
            m.guardar_extras(msg, previa=previa)
        if enquete:
            m.atualizar_extras(msg, enquete=enquete)
        if pessoas:
            m.atualizar_extras(msg, mencoes=pessoas)
        if encaminhada:
            m.atualizar_extras(msg, encaminhada=True)
        if arquivo is not None:
            try:
                destino = armazem.guardar_enviada(msg, *arquivo)
                self.banco.registrar_midia(
                    msg.conta_id, msg.conversa_id, msg.id, msg.tipo,
                    destino, os.path.getsize(destino), time.time())
            except OSError:
                log.warning("não consegui guardar a cópia da mídia enviada",
                            exc_info=True)
        espera = getattr(self, "_espera_meta_ai", None)
        if espera is not None and (e_conversa_de_robo_meta(conversa_id)
                                   or self._e_bot_esperado(conversa_id)):
            espera["ids"].append(resp.ID)       # para casar a resposta
        with self._trava:
            self._vistas.add(resp.ID)
            self._remetentes[resp.ID] = ("", texto)
            conv = self._conversas.get(conversa_id)
        if conv is None:
            # primeira mensagem de uma conversa nova (ex.: aberta por uma
            # mencao): passa a existir de verdade
            conv = self._conversa(conversa_id, self._jid(conversa_id), "",
                                  conversa_id.endswith("@g.us"), msg.data)
        with self._trava:
            conv.data = max(conv.data, msg.data)
        self.banco.salvar_conversas([conv])
        self.banco.salvar_mensagens([msg])
        self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                 enviada_daqui=True))
        return msg

    # ------------------------------------------------------ arquivos
    def endereco_meta_ai(self):
        """Endereco da conversa com a Meta AI: a ultima de que veio
        resposta, senao uma conversa @bot ja existente (a mais recente),
        senao o endereco conhecido. O numero muda a cada conversa. O Muse
        e outra conversa e nunca entra aqui."""
        achado = getattr(self, "_meta_ai_jid", None)
        if achado and achado != MUSE:
            return achado
        with self._trava:
            robos = [c for c in self._conversas.values()
                     if (c.id or "").endswith("@bot") and c.id != MUSE]
        if robos:
            return max(robos, key=lambda c: c.data).id
        return META_AI

    def _resposta_da_meta_ai(self, msg, cid=None):
        """Uma resposta da Meta AI chegou: guarda o endereco desta vez e
        entrega a quem esta esperando (perguntar_meta_ai)."""
        if cid and cid.endswith("@bot") and cid != MUSE:
            self._meta_ai_jid = cid
        espera = getattr(self, "_espera_meta_ai", None)
        if espera is None:
            return
        texto = m.texto_visivel(msg, formatado=False) or msg.texto or ""
        with self._trava:
            ids = espera.get("ids") or ()
            # a Meta AI costuma citar o pedido: resposta a OUTRO pedido (um
            # que estourou o tempo antes) ou mais velha que este nao vale
            if (msg.resposta_a and ids and msg.resposta_a not in ids) or \
                    msg.data < espera.get("inicio", 0.0) - 2:
                log.info("resposta da Meta AI de outro pedido ignorada: "
                         "resposta_a=%s esperados=%s", msg.resposta_a,
                         ",".join(ids))
                return
            log.info("resposta da Meta AI aceita: resposta_a=%s",
                     msg.resposta_a or "(nenhuma)")
            espera["respostas"].append(texto)
            espera["ultima"] = time.monotonic()
        espera["chegou"].set()

    @staticmethod
    def endereco_do_numero(numero):
        """O endereco de conversa de um numero de telefone (so os digitos),
        ou "" se nao parece um numero."""
        digitos = "".join(c for c in (numero or "") if c.isdigit())
        return digitos + "@s.whatsapp.net" if len(digitos) >= 8 else ""

    def _e_bot_esperado(self, cid):
        """Esta conversa e a do bot do WhatsApp a quem se espera resposta?"""
        espera = getattr(self, "_espera_meta_ai", None)
        return bool(espera is not None and espera.get("destino")
                    and espera["destino"] == cid)

    def perguntar_bot(self, numero, caminho, voz, tempo=120, calma=6.0):
        """Manda o arquivo, sem pergunta, a um bot do WhatsApp (pelo numero)
        e devolve o texto que ele responder. Como `perguntar_meta_ai`."""
        destino = self.endereco_do_numero(numero)
        if not destino:
            raise RuntimeError("o número do bot do WhatsApp não é válido")
        return self.perguntar_meta_ai(caminho, voz, None, tempo, calma,
                                      destino, "o bot do WhatsApp")

    def perguntar_meta_ai(self, caminho, voz, pergunta, tempo=120,
                          calma=4.0, destino=None, quem="a Meta AI"):
        """Manda o arquivo (e a pergunta) a conversa com a Meta AI e espera
        a resposta. Bloqueia: chamar fora da janela. A resposta pode vir em
        partes; depois da primeira, espera `calma` segundos sem nada novo.
        Com `destino` (endereco de conversa), vale para um bot do WhatsApp
        em vez da Meta AI, e sem `pergunta` o arquivo vai sozinho.
        Devolve o texto, ou levanta RuntimeError com o motivo."""
        from aurora_social.midia import envio
        if self.cliente is None or not self._conectada:
            raise RuntimeError("a conta do WhatsApp não está conectada")
        if getattr(self, "_espera_meta_ai", None) is not None:
            raise RuntimeError("já há um pedido à IA do WhatsApp em "
                               "andamento")
        espera = {"respostas": [], "ultima": 0.0, "ids": [],
                  "inicio": time.time(), "chegou": threading.Event(),
                  "destino": destino}
        self._espera_meta_ai = espera
        try:
            anexo = envio.preparar(caminho, voz=voz, temporario=False)
            if destino is None:
                destino = self.endereco_meta_ai()
            # a voz nao tem legenda: a pergunta vai numa mensagem depois
            try:
                self._enviar_arquivo(
                    destino, anexo,
                    "" if (voz or not pergunta) else pergunta,
                    "", None, levantar=True)
            except Exception as e_erro:
                if not voz:
                    raise RuntimeError(
                        "não consegui enviar o arquivo: %s"
                        % str(e_erro)[:120])
                # a nota de voz foi recusada pelo WhatsApp (ex.: 488):
                # manda o som como arquivo, com a pergunta na legenda
                log.info("voz recusada (%s); tentando como documento",
                         e_erro)
                anexo = envio.preparar(caminho, voz=False, temporario=False)
                try:
                    self._enviar_arquivo(
                        destino, anexo, pergunta or "", "", None,
                        levantar=True)
                except Exception as e_erro2:
                    raise RuntimeError(
                        "não consegui enviar o áudio: %s"
                        % str(e_erro2)[:120])
                voz = False
            if voz and pergunta:
                self._enviar_texto_agora(destino, pergunta)
            log.info("pedido enviado a %s (%s)", quem, anexo.tipo)
            if not espera["chegou"].wait(tempo):
                raise RuntimeError("%s não respondeu a tempo" % quem)
            while time.monotonic() - espera["ultima"] < calma:
                time.sleep(0.5)
            with self._trava:
                partes = [t for t in espera["respostas"] if t.strip()]
            log.info("resposta da Meta AI: %d partes", len(partes))
            for t in partes:
                log.info("texto da Meta AI: %s", t[:300])
            if espera["destino"] is None and \
                    any(e_aviso_de_termos(t) for t in partes):
                raise RuntimeError(
                    "a Meta AI pede que você aceite os termos de uso pelo "
                    "celular")
            return "\n\n".join(partes)
        finally:
            self._espera_meta_ai = None

    def _enviar_texto_agora(self, conversa_id, texto):
        """Envia texto e so volta depois do envio (a fila normal e
        assincrona)."""
        feito = threading.Event()

        def enviar():
            try:
                self._enviar(conversa_id, texto, "")
            finally:
                feito.set()
        self._fila.put(enviar)
        feito.wait(60)

    def enviar_arquivo(self, conversa_id, anexo, legenda="", resposta_a="",
                       mencoes=None, encaminhada=False):
        # thread propria: um upload grande nao pode travar a fila de texto
        threading.Thread(
            target=self._enviar_arquivo,
            args=(conversa_id, anexo, legenda, resposta_a, mencoes,
                  encaminhada),
            daemon=True, name="whatsapp-envio").start()

    def _contexto_da_midia(self, conversa_id, legenda, resposta_a, mencoes):
        """(legenda, ContextInfo ou None) de uma midia enviada como resposta
        e/ou com mencoes na legenda."""
        legenda, jids = self._mencoes_no_texto(legenda, mencoes)
        legenda, todos = self._todos_no_texto(conversa_id, legenda)
        if resposta_a.startswith(RESPOSTA_A_STATUS):
            resposta_a = ""         # status so recebe resposta de texto
        if not resposta_a and not jids and not todos:
            return legenda, None
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import ContextInfo
        ctx = self._contexto_da_resposta(conversa_id, resposta_a) \
            if resposta_a else ContextInfo()
        ctx.mentionedJID.extend(jids)
        if todos:
            ctx.nonJIDMentions = 1
        return legenda, ctx

    @staticmethod
    def _com_contexto(mensagem, ctx):
        """Poe o ContextInfo (citacao, mencoes) na midia ja montada."""
        if ctx is None:
            return mensagem
        for nome in ("imageMessage", "videoMessage", "audioMessage",
                     "documentMessage", "stickerMessage"):
            if mensagem.HasField(nome):
                getattr(mensagem, nome).contextInfo.MergeFrom(ctx)
                break
        return mensagem

    def _enviar_por_arquivo(self, conversa_id, anexo, legenda):
        """Sobe o arquivo direto do disco, publicando o avanco, e devolve a
        mensagem pronta para enviar."""
        tipo = self._tipo_de_upload(anexo)
        chave = "up-" + uuid.uuid4().hex
        fim = threading.Event()
        avisos = [0, -1]          # quantos avancos publicados, ultimo valor
        log.info("envio por arquivo: %d bytes", anexo.tamanho)

        def vigiar():
            ultimo = -1
            t0 = time.perf_counter()
            marca = (t0, 0)        # (instante, bytes) do ultimo registro
            while not fim.wait(0.3):
                pct = self.cliente.transfer_progress(chave)
                avisos[1] = pct
                agora = time.perf_counter()
                if pct >= 0 and agora - marca[0] >= 10:
                    # velocidade do envio no log (diagnostico de lentidao)
                    feito = anexo.tamanho * min(pct, 100) // 100
                    seg = agora - marca[0]
                    log.info("envio por arquivo: %d%% em %.0fs, %.2f MB/s "
                             "nos últimos %.0fs", pct, agora - t0,
                             (feito - marca[1]) / seg / 1048576, seg)
                    marca = (agora, feito)
                if pct >= 0 and pct != ultimo and pct < 100:
                    ultimo = pct
                    avisos[0] += 1
                    self.barramento.publicar(ev.ProgressoEnvio(
                        self.conta.id, conversa_id, pct))
        vigia = threading.Thread(target=vigiar, daemon=True,
                                 name="whatsapp-vigia-envio")
        vigia.start()
        try:
            up = self.cliente.upload_file(anexo.caminho, tipo, chave)
        finally:
            fim.set()
            vigia.join(2)
            log.info("envio por arquivo terminou: %d avisos de avanço "
                     "(último valor lido %d)", avisos[0], avisos[1])
        self.barramento.publicar(ev.ProgressoEnvio(self.conta.id,
                                                   conversa_id, 100))
        return self._mensagem_de_midia(anexo, legenda, up)

    @staticmethod
    def _tipo_de_upload(anexo):
        from neonize.utils.enum import MediaType
        return {m.FOTO: MediaType.MediaImage, m.VIDEO: MediaType.MediaVideo,
                m.VOZ: MediaType.MediaAudio, m.AUDIO: MediaType.MediaAudio,
                m.FIGURINHA: MediaType.MediaImage
                }.get(anexo.tipo, MediaType.MediaDocument)

    def _enviar_midia_de_canal(self, conversa_id, anexo, legenda):
        """Midia para um canal do WhatsApp (dono ou administrador). O canal
        nao e cifrado: o arquivo sobe por upload_newsletter e o "handle" do
        envio vai no pedido, o que so a funcao EnviarParaCanal da DLL do
        Aurora Social faz. Devolve a resposta (ID, Timestamp)."""
        dll = getattr(self.cliente, "_NewClient__client", None)
        funcao = getattr(dll, "EnviarParaCanal", None)
        if funcao is None:
            raise RuntimeError("Esta versão do componente do WhatsApp ainda "
                               "não envia mídia para canais.")
        with open(anexo.caminho, "rb") as f:
            dados = f.read()
        up = self.cliente.upload_newsletter(dados,
                                            self._tipo_de_upload(anexo))
        mensagem = self._mensagem_de_midia(anexo, legenda, up, canal=True)
        texto = ctypes.c_char_p
        funcao.argtypes = [texto, texto, ctypes.c_char_p, ctypes.c_int, texto]
        funcao.restype = texto
        corpo = mensagem.SerializeToString()
        uuid_ = self.cliente.uuid
        r = funcao(uuid_ if isinstance(uuid_, bytes) else str(uuid_).encode(),
                   conversa_id.encode(), corpo, len(corpo),
                   (up.Handle or "").encode()).decode()
        if not r.startswith("ok:"):
            raise RuntimeError(r[5:] if r.startswith("erro:") else r)
        _, id_, quando = r.split(":")
        return types.SimpleNamespace(ID=id_, Timestamp=int(quando))

    def _mensagem_de_midia(self, anexo, legenda, up=None, canal=False):
        """Mensagem de midia montada a mao: o neonize so sabe montar foto e
        documento sem FFmpeg. `up`: o envio ja feito (por arquivo); sem ele a
        midia e lida inteira e enviada de uma vez."""
        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import (
            AudioMessage, DocumentMessage, ImageMessage, Message,
            StickerMessage, VideoMessage)
        if up is None:
            with open(anexo.caminho, "rb") as f:
                dados = f.read()
            up = self.cliente.upload(dados)
        comum = dict(URL=up.url, directPath=up.DirectPath,
                     fileLength=up.FileLength, fileSHA256=up.FileSHA256)
        if not canal:       # canal nao e cifrado: sem chave nem hash cifrado
            # o WhatsApp so decifra a midia com o instante da chave: sem ele
            # o celular recusa baixar (o cliente oficial e o neonize mandam)
            comum.update(fileEncSHA256=up.FileEncSHA256,
                         mediaKey=up.MediaKey,
                         mediaKeyTimestamp=int(time.time()))
        if anexo.tipo == m.FIGURINHA:
            figurinha = StickerMessage(
                mimetype="image/webp", width=anexo.largura or 512,
                height=anexo.altura or 512, isAnimated=anexo.animada,
                **comum)
            if anexo.audio_caminho:
                # figurinha com som: o audio sobe a parte, com chave propria
                from neonize.utils.enum import MediaType
                with open(anexo.audio_caminho, "rb") as f:
                    audio = self.cliente.upload(f.read(),
                                                MediaType.MediaAudio)
                figurinha.audioMessage.CopyFrom(AudioMessage(
                    seconds=anexo.audio_segundos,
                    mimetype=anexo.audio_mime or "audio/ogg; codecs=opus",
                    URL=audio.url, directPath=audio.DirectPath,
                    fileLength=audio.FileLength,
                    fileSHA256=audio.FileSHA256,
                    fileEncSHA256=audio.FileEncSHA256,
                    mediaKey=audio.MediaKey,
                    mediaKeyTimestamp=int(time.time())))
            return Message(stickerMessage=figurinha)
        if anexo.tipo == m.FOTO:
            return Message(imageMessage=ImageMessage(
                caption=legenda or None, mimetype=anexo.mime or "image/jpeg",
                width=anexo.largura, height=anexo.altura, **comum))
        if anexo.tipo == m.DOCUMENTO:
            return Message(documentMessage=DocumentMessage(
                caption=legenda or None, fileName=anexo.nome,
                title=anexo.nome,
                mimetype=anexo.mime or "application/octet-stream", **comum))
        if anexo.tipo == m.VIDEO:
            return Message(videoMessage=VideoMessage(
                caption=legenda, seconds=anexo.segundos,
                width=anexo.largura, height=anexo.altura,
                mimetype="video/mp4", **comum))
        voz = anexo.tipo == m.VOZ
        return Message(audioMessage=AudioMessage(
            seconds=anexo.segundos, PTT=voz,
            mimetype=(anexo.mime or "audio/ogg; codecs=opus") if voz else
            (anexo.mime or "audio/mpeg"), **comum))

    def _anexo_que_o_whatsapp_toca(self, anexo):
        """WAV e FLAC nao tocam no WhatsApp: pelo botao de anexar vao como
        documento (o arquivo original); colados na caixa viram um audio
        Ogg/Opus comum."""
        if not envio.audio_que_o_whatsapp_nao_toca(anexo):
            return anexo
        if anexo.colado:
            try:
                novo = envio.converter_para_opus(anexo, config.pasta_temporaria())
                log.info("audio %s convertido para Ogg/Opus (%d bytes)",
                         os.path.splitext(anexo.nome)[1], novo.tamanho)
                return novo
            except envio.ErroEnvio:
                log.warning("conversao do audio falhou; vai como documento",
                            exc_info=True)
        return envio.como_documento(anexo)

    def _enviar_arquivo(self, conversa_id, anexo, legenda, resposta_a="",
                        mencoes=None, encaminhada=False, levantar=False):
        inicio = time.perf_counter()
        original = legenda
        try:
            if not self._conectada or self.cliente is None:
                raise ConnectionError("sem conexão")
            anexo = self._anexo_que_o_whatsapp_toca(anexo)
            jid = self._jid(conversa_id)
            prazo = self._prazo_da_conversa(conversa_id)
            canal = conversa_id.endswith("@newsletter")
            if canal and anexo.tipo == m.FIGURINHA:
                anexo = dataclasses.replace(anexo, tipo=m.FOTO,
                                            audio_caminho="")
            if canal:
                # canal: sem resposta a mensagem, sem mencao, sem prazo
                resposta_a = ""
                ctx = None
            else:
                legenda, ctx = self._contexto_da_midia(
                    conversa_id, legenda, resposta_a, mencoes)
                if encaminhada:
                    if ctx is None:
                        from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 \
                            import ContextInfo
                        ctx = ContextInfo()
                    ctx.isForwarded = True
                    ctx.forwardingScore = max(1, ctx.forwardingScore)
            if canal:
                resp = self._enviar_midia_de_canal(conversa_id, anexo,
                                                   legenda)
            elif anexo.tamanho >= LIMITE_ENVIO_POR_ARQUIVO and \
                    self._tem_transferencias():
                resp = self.cliente.send_message(
                    jid, com_expiracao(self._com_contexto(
                        self._enviar_por_arquivo(conversa_id, anexo, legenda),
                        ctx), prazo))
            elif prazo or ctx is not None:
                # com mensagens temporarias, resposta ou mencao a mensagem e
                # montada a mao, para levar o prazo e o contexto
                resp = self.cliente.send_message(
                    jid, com_expiracao(self._com_contexto(
                        self._mensagem_de_midia(anexo, legenda), ctx),
                        prazo))
            elif anexo.tipo == m.FOTO:
                resp = self.cliente.send_image(jid, anexo.caminho,
                                               caption=legenda or None)
            elif anexo.tipo in (m.VIDEO, m.VOZ, m.AUDIO, m.FIGURINHA):
                resp = self.cliente.send_message(
                    jid, self._mensagem_de_midia(anexo, legenda))
            else:
                resp = self.cliente.send_document(
                    jid, anexo.caminho, caption=legenda or None,
                    filename=anexo.nome, mimetype=anexo.mime)
        except Exception as e:
            log.warning("envio de %s falhou: %s: %s", anexo.tipo,
                        type(e).__name__, str(e)[:300], exc_info=True)
            motivo = "sem conexão" if isinstance(e, ConnectionError) else \
                ("canal: " + str(e)[:150]) if conversa_id.endswith(
                    "@newsletter") and isinstance(e, RuntimeError) else \
                "erro do WhatsApp (%s)" % type(e).__name__
            if levantar:
                raise
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, original, motivo,
                devolver_texto=False, tipo=anexo.tipo,
                nome_arquivo=anexo.nome))
            return
        log.info("%s enviado em %.2fs (%d bytes, %s, %ds)", anexo.tipo,
                 time.perf_counter() - inicio, anexo.tamanho, anexo.mime,
                 anexo.segundos)
        com_som = anexo.tipo == m.FIGURINHA and bool(anexo.audio_caminho)
        msg = self._registrar_enviada(
            resp, conversa_id, original, tipo=anexo.tipo,
            resposta_a="" if resposta_a.startswith(RESPOSTA_A_STATUS)
            else resposta_a,
            # figurinha com som: os segundos sao os do audio (como ao receber)
            segundos=(anexo.audio_segundos or 1) if com_som
            else anexo.segundos, nome_arquivo=anexo.nome,
            tamanho=anexo.tamanho, encaminhada=encaminhada and not canal,
            arquivo=(anexo.caminho, anexo.temporario))
        if com_som:
            # guarda o audio ao lado da figurinha, para tocar daqui mesmo
            try:
                import shutil
                shutil.copy2(anexo.audio_caminho, armazem.com_extensao(
                    armazem.caminho_base_audio(msg),
                    os.path.splitext(anexo.audio_caminho)[1] or ".ogg"))
            except OSError:
                log.warning("não consegui guardar o áudio da figurinha "
                            "enviada", exc_info=True)

    def marcar_como_lida(self, conversa_id):
        with self._trava:
            ao_vivo = self._nao_lidas.pop(conversa_id, [])
            conv = self._conversas.get(conversa_id)
            antes = conv.nao_lidas if conv is not None else 0
            if conv is not None:
                conv.nao_lidas = 0
        pendentes = {mid: jid for mid, jid in ao_vivo}
        if antes > len(pendentes):
            # nao lidas que vieram do historico: as ultimas recebidas, com o
            # remetente guardado no banco (nos grupos, quem enviou cada uma)
            individual = not conversa_id.endswith("@g.us")
            recebidas = [x for x in self.banco.mensagens(
                self.conta.id, conversa_id, min(antes * 3, 3000))
                if not x.minha][-antes:]
            for x in recebidas:
                rem = x.remetente or (conversa_id if individual else "")
                if x.id not in pendentes and rem:
                    pendentes[x.id] = _jid_obj(*jid_de_texto(rem))
        pendentes = list(pendentes.items())
        self.banco.atualizar_conversa(self.conta.id, conversa_id, nao_lidas=0)
        if pendentes:
            self._fila.put(lambda: self._enviar_leitura(conversa_id,
                                                        pendentes))
        if pendentes or antes:
            # a conversa lida vai sempre tambem como aviso de estado, o que o
            # WhatsApp Web faz ao abrir a conversa: o recibo sozinho nao tira
            # a marca de nao lida do celular quando a mensagem foi apagada
            # pelo autor ou a conta comercial fala por outro endereco (LID)
            self._fila.put(lambda: self._conversa_lida_no_estado(
                conversa_id))

    def _alguma_apagada_pelo_autor(self, conversa_id, pendentes):
        for mid, _ in pendentes:
            x = self.banco.mensagem(self.conta.id, conversa_id, mid)
            if x is not None and m.extras_de(x)["apagada_pelo_autor"]:
                return True
        return False

    def _conversa_lida_no_estado(self, conversa_id):
        """Avisa o celular, pelo estado do aplicativo (markChatAsRead), que a
        conversa foi lida neste aparelho."""
        from neonize.proto.Neonize_pb2 import PatchInfo
        from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
            MarkChatAsReadAction, SyncActionMessage, SyncActionMessageRange,
            SyncActionValue)
        from neonize.proto.waCommon.WACommon_pb2 import MessageKey
        with self._trava:
            conv = self._conversas.get(conversa_id)
            ultima = int(conv.data) if conv is not None and conv.data else \
                int(time.time())
        faixa = SyncActionMessageRange(lastMessageTimestamp=ultima)
        # como o WhatsApp Web: a faixa leva a chave da ultima mensagem; sem
        # ela o iPhone pode ignorar o aviso
        try:
            usuario, servidor = jid_de_texto(conversa_id)
            for x in self.banco.mensagens(self.conta.id, conversa_id, 1):
                if x.id.startswith("local-"):
                    continue
                chave = MessageKey(remoteJID="%s@%s" % (usuario, servidor),
                                   fromMe=bool(x.minha), ID=x.id)
                if servidor == "g.us" and not x.minha and x.remetente:
                    chave.participant = x.remetente
                faixa.messages.append(SyncActionMessage(
                    key=chave, timestamp=int(x.data) or ultima))
        except Exception:
            log.info("sem a chave da última mensagem no aviso de leitura",
                     exc_info=True)
        ok = self._enviar_estado(
            "markChatAsRead", 3, PatchInfo.REGULAR_LOW,
            SyncActionValue(markChatAsReadAction=MarkChatAsReadAction(
                read=True, messageRange=faixa)),
            conversa_id, tambem_lid=True)
        log.info("conversa lida avisada ao celular pelo estado "
                 "(%s): %s", conversa_id,
                 "aceito" if ok else "não aceito")

    def _enviar_leitura(self, conversa_id, pendentes):
        from neonize.utils.enum import ReceiptType
        # status: o recibo de "visto" vai para o chat de status
        chat = _jid_obj("status", "broadcast") \
            if conversa_id.startswith(PREFIXO_STATUS) else self._jid(conversa_id)
        por_remetente = {}
        for mid, remetente in pendentes:
            chave = (remetente.User, remetente.Server)
            por_remetente.setdefault(chave, (remetente, []))[1].append(mid)
        for remetente, ids in por_remetente.values():
            self.cliente.mark_read(*ids, chat=chat, sender=remetente,
                                   receipt=ReceiptType.READ)
        log.info("leitura confirmada ao WhatsApp (%d mensagens)",
                 len(pendentes))

    def marcar_ouvida(self, mensagem):
        """A pessoa tocou esta voz ou audio recebido: o WhatsApp recebe o
        recibo de reproduzida (a marca de ouvida aparece no celular)."""
        if mensagem.minha:
            return
        self._fila.put(lambda: self._enviar_ouvida(mensagem))

    def _enviar_ouvida(self, x):
        from neonize.utils.enum import ReceiptType
        if self.cliente is None or not self._conectada:
            return
        remetente = x.remetente or (
            x.conversa_id if not x.conversa_id.endswith("@g.us") else "")
        if not remetente:
            return
        # com a confirmacao de leitura desligada o WhatsApp so avisa os
        # proprios aparelhos, sem contar a quem enviou
        recibo = ReceiptType.PLAYED
        try:
            valores = self.privacidade() or {}
            if valores.get("readreceipts") == "none":
                recibo = ReceiptType.PLAYED_SELF
        except Exception:
            pass
        self.cliente.mark_read(
            x.id, chat=self._jid(x.conversa_id),
            sender=_jid_obj(*jid_de_texto(remetente)), receipt=recibo)
        log.info("reprodução confirmada ao WhatsApp (%s)", recibo.name)

    def _id_do_participante(self, jid):
        """Numero de quem recebeu ou leu (troca o endereco LID pelo numero
        quando o WhatsApp informa)."""
        return self._id_da_conversa(jid)

    # ------------------------------------------------------------- recibos
    # ------------------------------------------------- chamadas de voz
    # O meowcaller vai dentro da DLL de teste do neonize e usa este mesmo
    # cliente; sem essa DLL as chamadas ficam indisponiveis.
    @property
    def suporta_chamadas(self):
        return self._voz is not None and self._voz.pronta

    def _preparar_chamadas(self):
        """Antes de conectar: liga o meowcaller no cliente, se a DLL tiver."""
        self._fila_entregue = False
        if self._voz is not None:
            self._voz.parar()
            self._voz = None
        try:
            from aurora_social.provedores.chamadas_whatsapp import (
                ChamadasWhatsApp, Ponte)
            if not Ponte.disponivel():
                log.info("a DLL do neonize não tem o meowcaller: sem "
                         "chamadas de voz do WhatsApp")
                return
            Ponte.configurar(True)
            self._voz = ChamadasWhatsApp(
                Ponte(self.cliente.uuid), self.conta.id, self.barramento,
                self._conversa_do_peer, self._nome_da_conversa,
                self._destino_da_chamada)
            self._voz.destino_video = self._destino_video
            self._voz.oferta_velha = self._oferta_velha
            self._voz.atendida_aqui = self._chamada_atendida_aqui
            self._voz.encerrada_aqui = self._chamada_encerrada_aqui
            self._ligar_chamadas_em_grupo()
            self._voz.iniciar()
            log.info("chamadas de voz do WhatsApp ligadas (video: %s)",
                     "sim" if self._voz.suporta_video else "não")
        except Exception:
            log.exception("erro ao preparar as chamadas do WhatsApp")
            self._voz = None

    def _ligar_chamadas_em_grupo(self):
        """Chamadas em grupo, convidar e entrar em chamada em andamento: tres
        caixas de Configuracoes, Recursos experimentais (experimental)."""
        def caixa(chave):
            return lambda: bool(config.Config().get(chave))
        self._voz.grupo_ligado = caixa("chamada_grupo_whatsapp")
        self._voz.andamento_ligado = caixa("chamada_em_andamento_whatsapp")
        self._voz.video_grupo_ligado = caixa("chamada_grupo_video_whatsapp")
        self._voz.adicionar_ligado = caixa("chamada_adicionar_whatsapp")
        self._voz.link_ligado = caixa("chamada_por_link_whatsapp")
        self._voz.espera_ligada = caixa("chamada_em_espera")
        self._voz.opcoes_de_gravacao = config.opcoes_de_gravacao_de_chamada
        self._voz.nome_de_jid = self._nome_na_chamada
        self._voz.membros_de = self._membros_do_grupo

    def _nome_na_chamada(self, jid, pn=""):
        """O nome de quem esta numa chamada em grupo, so com o que ja se
        sabe (sem rede); o telefone se nao ha nome."""
        for candidato in (pn, jid):
            if candidato:
                nome = self.nome_de_participante(candidato)
                if nome:
                    return nome
        usuario = jid_de_texto(pn or jid)[0] if (pn or jid) else ""
        return "+" + usuario if usuario.isdigit() else ""

    def _membros_do_grupo(self, cid):
        """Os participantes do grupo (para o limite da chamada)."""
        if self.cliente is None or not cid.endswith("@g.us"):
            return None
        usuario, servidor = jid_de_texto(cid)
        info = self.cliente.get_group_info(_jid_obj(usuario, servidor))
        return list(info.Participants)

    @property
    def suporta_chamada_em_grupo(self):
        return bool(self.suporta_chamadas
                    and self._voz.ponte.suporta_grupo())

    @property
    def suporta_video_em_grupo(self):
        return bool(self.suporta_chamadas and self._voz.suporta_video_em_grupo)

    @property
    def suporta_chamada_em_andamento(self):
        return bool(self.suporta_chamadas
                    and self._voz.ponte.suporta_em_andamento())

    @property
    def suporta_adicionar_na_chamada(self):
        return bool(self.suporta_chamadas
                    and self._voz.ponte.suporta_adicionar())

    @property
    def suporta_chamada_por_link(self):
        """A DLL sabe as chamadas por link e a caixa esta marcada."""
        return bool(self.suporta_chamadas and self._voz.suporta_link())

    def entrar_chamada_por_link(self, codigo, video=False, microfone="",
                                saida=""):
        if not self.suporta_chamadas:
            self._avisar("Chamadas de voz não estão disponíveis.")
            return
        self._voz.entrar_por_link(codigo, video, microfone, saida)

    # sala de espera, reações e mão levantada (chamada por link)
    def sala_de_espera_da_chamada(self, conversa_id):
        """[(endereco, nome)] de quem espera aprovação, e se esta conta é a
        anfitriã. Só leitura local."""
        if not self.suporta_chamadas:
            return [], False
        return (self._voz.sala_de_espera(conversa_id),
                self._voz.sou_anfitriao(conversa_id))

    def aprovacao_para_entrar(self, conversa_id):
        return bool(self.suporta_chamadas
                    and self._voz.aprovacao_exigida(conversa_id))

    def tratar_sala_de_espera(self, conversa_id, enderecos, admitir):
        if self.suporta_chamadas:
            self._voz.tratar_sala_de_espera(conversa_id, list(enderecos),
                                            admitir)

    def exigir_aprovacao_na_chamada(self, conversa_id, ligado):
        if self.suporta_chamadas:
            self._voz.exigir_aprovacao(conversa_id, ligado)

    def reagir_na_chamada(self, conversa_id, emoji):
        if self.suporta_chamadas:
            self._voz.reagir(conversa_id, emoji)

    def historico_da_chamada_por_link(self, conversa_id):
        return self._voz.historico_da_chamada(conversa_id) \
            if self.suporta_chamadas else []

    def maos_levantadas_na_chamada(self, conversa_id):
        return self._voz.maos_levantadas(conversa_id) \
            if self.suporta_chamadas else []

    def participantes_com_video_na_chamada(self, conversa_id):
        return self._voz.participantes_com_video(conversa_id) \
            if self.suporta_chamadas else []

    def escolher_video_na_chamada(self, conversa_id, quem=None):
        if self.suporta_chamadas:
            self._voz.escolher_video(conversa_id, quem)

    def alternar_mao_na_chamada(self, conversa_id):
        if self.suporta_chamadas:
            self._voz.alternar_mao(conversa_id)

    def previa_da_chamada_por_link(self, codigo, video=False):
        """(dados, erro): o que o servidor diz do link, sem entrar. Fora da
        thread da janela: espera o servidor."""
        if not self.suporta_chamadas:
            return {}, "Chamadas de voz não estão disponíveis."
        return self._voz.previa_do_link(codigo, video)

    def criar_link_de_chamada(self, video=False):
        """(endereco, erro). Chamar fora da thread da janela: espera o
        servidor."""
        if not self.suporta_chamadas:
            return "", "Chamadas de voz não estão disponíveis."
        return self._voz.criar_link(video)

    def candidatos_da_chamada(self, conversa_id):
        """[(endereco, nome)] de quem da para convidar para a chamada em
        andamento nesta conversa: os membros do grupo que ainda nao entraram
        ou, numa chamada individual, os contatos salvos. Leitura local."""
        ligacao = self._voz.ligacoes.get(conversa_id) if self._voz else None
        ja = set()
        if ligacao is not None:
            for jid, _nome, estado in ligacao.chamada.participantes:
                if estado == "connected":
                    ja.add(jid_de_texto(jid)[0])
        achados = []
        if conversa_id.endswith("@g.us"):
            detalhes = self.detalhes_do_grupo(conversa_id) or {}
            for p in detalhes.get("participantes", []):
                if p.get("eu"):
                    continue
                alvo = self._alvo_de_convite(p.get("id", ""),
                                             p.get("telefone", ""))
                usuario = jid_de_texto(alvo)[0] if alvo else ""
                if alvo and usuario not in ja and \
                        p.get("telefone", "").lstrip("+") not in ja:
                    achados.append((alvo, p.get("nome") or
                                    p.get("telefone", "")))
        else:
            dono = jid_de_texto(conversa_id)[0]
            for id_, nome, telefone in self.contatos_da_conta():
                alvo = self._alvo_de_convite(id_, telefone)
                if alvo and jid_de_texto(alvo)[0] not in ja | {dono}:
                    achados.append((alvo, nome))
        achados.sort(key=lambda x: x[1].casefold())
        return achados

    @staticmethod
    def _alvo_de_convite(id_, telefone=""):
        """O endereco que o meowcaller aceita: numero@lid ou
        numero@s.whatsapp.net."""
        import re
        texto = (id_ or "").replace("@c.us", "@s.whatsapp.net")
        if re.fullmatch(r"\d{5,20}@(lid|s\.whatsapp\.net)", texto):
            return texto
        numero = (telefone or "").lstrip("+")
        return numero + "@s.whatsapp.net" if numero.isdigit() else ""

    def adicionar_participantes_chamada(self, conversa_id, alvos):
        """Convida `alvos` ([(endereco, nome)]) para a chamada em andamento."""
        if not self.suporta_chamadas:
            return
        threading.Thread(target=self._voz.adicionar,
                         args=(conversa_id, list(alvos)), daemon=True,
                         name="chamada-convidar").start()

    def entrar_chamada_em_andamento(self, conversa_id, call_id,
                                    microfone="", saida="", camera=None):
        if not self.suporta_chamadas:
            self._avisar("Chamadas de voz não estão disponíveis.")
            return
        self._voz.entrar_em_andamento(conversa_id, call_id, microfone, saida,
                                      camera)

    @staticmethod
    def _ocultar_chamadas():
        """Com "Avisar chamadas do WhatsApp" desmarcada, a chamada recebida
        nao aparece em lugar nenhum: sem janela, som, fala nem linha na
        conversa, como se nao tivesse acontecido. O Aurora Social tambem nao
        a recusa: o celular e os outros aparelhos seguem tocando."""
        return not config.Config().get("avisar_chamadas_whatsapp")

    def _oferta_velha(self, chamada):
        """A DLL avisa a chamada por um caminho e a data dela vem por outro,
        em `_ao_chamada`: espera um pouco por ela. Sem data, toca."""
        if self._ocultar_chamadas():
            return True          # ignora sem desligar
        fim = time.monotonic() + ESPERA_DATA_DA_OFERTA_S
        while time.monotonic() < fim:
            if chamada in self._ofertas_velhas:
                return True
            if chamada in self._chamadas:
                return False
            time.sleep(0.05)
        return False

    def _conversa_do_peer(self, peer):
        usuario, servidor = jid_de_texto(peer)
        return self._id_da_conversa(_jid_obj(usuario, servidor))

    def _nome_da_conversa(self, cid):
        conv = self._conversas.get(cid)
        return conv.nome if conv is not None and conv.nome else ""

    def _destino_da_chamada(self, cid):
        """O texto que a DLL liga: o numero, ou o endereco LID."""
        usuario, servidor = jid_de_texto(cid)
        return usuario if servidor == "s.whatsapp.net" else             "%s@%s" % (usuario, servidor)

    def _comando_de_chamada(self, metodo, conversa_id, *args):
        grupo = "@g.us" in conversa_id
        if grupo and metodo == "ligar" and self.suporta_chamadas and \
                config.Config().get("chamada_grupo_whatsapp"):
            grupo = False           # chamada em grupo (experimental): vale
        if not self.suporta_chamadas or grupo or \
                "@newsletter" in conversa_id:
            self._avisar("Chamadas de voz não estão disponíveis nesta "
                         "conversa.")
            return
        threading.Thread(target=getattr(self._voz, metodo),
                         args=(conversa_id,) + args, daemon=True,
                         name="chamada-" + metodo).start()

    def ligar(self, conversa_id, microfone="", saida="", video=False,
              camera=None):
        self._comando_de_chamada("ligar", conversa_id, microfone, saida,
                                 video, camera)

    def atender_chamada(self, conversa_id, microfone="", saida="",
                        camera=None):
        self._comando_de_chamada("atender", conversa_id, microfone, saida,
                                 camera)

    @property
    def suporta_video(self):
        return self._voz is not None and self._voz.suporta_video

    def cameras(self):
        return self._voz.cameras() if self._voz is not None else []

    def ligar_camera(self, conversa_id, nome=""):
        self._comando_de_chamada("ligar_camera", conversa_id, nome)

    def desligar_camera(self, conversa_id):
        self._comando_de_chamada("desligar_camera", conversa_id)

    @property
    def suporta_som_pc(self):
        return self._voz is not None and self._voz.suporta_som_pc

    def telas(self):
        return self._voz.telas() if self._voz is not None else []

    def saidas_do_computador(self):
        return (self._voz.saidas_do_computador()
                if self._voz is not None else [])

    def compartilhar_tela(self, conversa_id, nome="", com_som=True):
        self._comando_de_chamada("compartilhar_tela", conversa_id, nome,
                                 com_som)

    def parar_tela(self, conversa_id):
        self._comando_de_chamada("parar_tela", conversa_id)

    def trocar_tela(self, conversa_id, nome):
        self._comando_de_chamada("trocar_tela", conversa_id, nome)

    def compartilhar_som(self, conversa_id, saida=""):
        self._comando_de_chamada("compartilhar_som", conversa_id, saida)

    def parar_som(self, conversa_id):
        self._comando_de_chamada("parar_som", conversa_id)

    def definir_destino_video(self, destino):
        self._destino_video = destino
        if self._voz is not None:
            self._voz.destino_video = destino

    def encerrar_chamada(self, conversa_id):
        self._comando_de_chamada("encerrar", conversa_id)

    def recusar_chamada_em_espera(self, conversa_id):
        self._comando_de_chamada("recusar_espera", conversa_id)

    def aceitar_chamada_em_espera(self, conversa_id, microfone="", saida="",
                                  camera=None):
        self._comando_de_chamada("aceitar_espera", conversa_id, microfone,
                                 saida, camera)

    def silenciar_chamada(self, conversa_id, silenciar):
        self._comando_de_chamada("silenciar", conversa_id, silenciar)

    def permanecer_na_chamada(self, conversa_id):
        self._comando_de_chamada("permanecer", conversa_id)

    @property
    def suporta_gravar(self):
        return self._voz is not None

    def gravar_chamada(self, conversa_id, gravar=None):
        """Liga ou desliga a gravacao da chamada (None alterna)."""
        self._comando_de_chamada("gravar", conversa_id, gravar)

    def gravar_ao_conectar(self, conversa_id):
        """A chamada que vai ser feita ou atendida comeca gravada."""
        if self._voz is not None:
            self._voz.gravar_ao_conectar(conversa_id)

    def trocar_dispositivos(self, conversa_id, microfone="", saida=""):
        self._comando_de_chamada("trocar_dispositivos", conversa_id,
                                 microfone, saida)

    def dispositivos_de_audio(self):
        if self._voz is None:
            return [], []
        return self._voz.dispositivos()

    # ------------------------------------------------------------ chamadas
    def _tem_tag(self, no, tag):
        """A tag aparece em algum lugar da arvore do pacote da chamada?"""
        if no is None:
            return False
        if no.Tag == tag:
            return True
        return any(self._tem_tag(n, tag) for n in no.Nodes)

    @staticmethod
    def _veio_da_fila(no):
        """O aviso da chamada veio marcado como "offline" (guardado pelo
        servidor com o aparelho desconectado)? A DLL passa a marca nos
        atributos do no "offer"; DLL antiga nao passa (e a idade decide)."""
        return no is not None and any(
            a.name == "offline" for a in getattr(no, "Attrs", ()))

    def _ao_chamada(self, cliente, e):
        """Alguem esta ligando: o Aurora Social ainda nao atende chamadas do
        WhatsApp, entao so registra na conversa e avisa."""
        try:
            meta = e.basicCallMeta
            chamada = meta.callID
            if not chamada or chamada in self._chamadas:
                return
            criador = meta.callCreator
            eu = self.cliente.get_me().JID if self.cliente else None
            if eu is not None and criador.User == eu.User:
                return                 # liguei de outro aparelho
            if self._ocultar_chamadas():
                self._chamadas_ocultas.add(chamada)
                log.info("chamada recebida ignorada (aviso de chamadas "
                         "desligado)")
                return
            if not criador.User and meta.callCreatorAlt.User:
                criador = meta.callCreatorAlt
            cid = self._id_da_conversa(criador)
            video = self._tem_tag(e.data, "video")
            conv = self._conversa(cid, criador, "", False,
                                  float(meta.timestamp or time.time()))
            inicio = float(meta.timestamp or time.time())
            idade = time.time() - inicio
            # marcada como "offline": veio da fila e, com mais de um minuto,
            # ja nao esta tocando, mesmo depois do fim da fila (sincronizacao
            # de mensagens antigas). Sem a marca, a idade decide.
            velha = idade > OFERTA_ANTIGA_S or (
                idade > OFERTA_VELHA_S and (
                    not self._fila_entregue or self._veio_da_fila(e.data)))
            if velha:
                log.info("chamada %s veio da fila, de %d s atrás: não toca",
                         chamada, time.time() - inicio)
                self._ofertas_velhas.add(chamada)
            dados = {"cid": cid, "video": video, "nome": conv.nome,
                     "inicio": inicio, "atendida": 0.0, "velha": velha}
            self._chamadas[chamada] = dados
            msg = m.Mensagem(
                self.conta.id, cid, "chamada-" + chamada, autor=conv.nome,
                data=dados["inicio"], tipo=m.OUTRO, remetente=cid,
                texto=ch.texto_na_conversa(
                    video, "encerrada" if velha else "tocando"))
            with self._trava:
                conv.data = max(conv.data, msg.data)
                conv.nao_lidas += 1
                self._nao_lidas.setdefault(cid, []).append(
                    (msg.id, criador))
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
            # sem o aviso de mensagem nova: a janela da chamada avisa
            self.barramento.publicar(ev.MensagemNova(msg, conv,
                                                     silenciosa=True))
            if not self.suporta_chamadas and not velha:
                self.barramento.publicar(ev.ChamadaWhatsApp(
                    self.conta.id, cid, conv.nome, video, "tocando",
                    chamada))
        except Exception:
            log.exception("erro ao tratar chamada recebida")

    def _ao_chamada_atendida(self, cliente, e):
        if e.basicCallMeta.callID in self._chamadas_ocultas:
            return
        dados = self._chamadas.get(e.basicCallMeta.callID)
        if dados is not None:
            dados["atendida"] = float(e.basicCallMeta.timestamp or
                                      time.time())
            self._linha_em_andamento(e.basicCallMeta.callID, dados, True)

    def _chamada_atendida_aqui(self, chamada):
        """Atendi a chamada pelo Aurora Social: o servidor nao manda o aviso de
        "atendida" para quem atendeu, entao sem isto o fim virava "perdida"."""
        dados = self._chamadas.get(chamada)
        if dados is not None and not dados["atendida"]:
            dados["atendida"] = time.time()
            dados["aqui"] = True
            self._linha_em_andamento(chamada, dados)

    def _linha_em_andamento(self, chamada, dados, fora=False):
        """Tira o "tocando" da linha da conversa assim que a chamada e
        atendida (ate o fim ela ficava "recebida, tocando")."""
        try:
            texto = ch.texto_na_conversa(
                dados["video"], "em_andamento_fora" if fora else "em_andamento")

            def aplicar(x):
                x.texto = texto
            self._alterar(dados["cid"], "chamada-" + chamada, aplicar,
                          "chamada")
        except Exception:
            log.exception("erro ao atualizar a linha da chamada atendida")

    def _ao_chamada_encerrada(self, cliente, e):
        try:
            meta = e.basicCallMeta
            if meta.callID in self._chamadas_ocultas:
                self._chamadas_ocultas.discard(meta.callID)
                return
            self._fechar_registro_da_chamada(
                meta.callID, e.reason or "", float(meta.timestamp or
                                                   time.time()))
        except Exception:
            log.exception("erro ao tratar o fim da chamada")

    def _chamada_encerrada_aqui(self, chamada, motivo=""):
        """O modulo de voz encerrou a chamada (desliguei ou recusei aqui): o
        servidor nao manda o aviso de fim para quem desligou, entao a linha
        da conversa ficava "recebida, tocando". Se o aviso do servidor ja
        fechou a linha, nao faz nada."""
        try:
            if chamada in self._chamadas_ocultas:
                self._chamadas_ocultas.discard(chamada)
                return
            self._fechar_registro_da_chamada(chamada, motivo, time.time())
        except Exception:
            log.exception("erro ao fechar a linha da chamada")

    def _fechar_registro_da_chamada(self, chamada, motivo, fim):
        """Troca a linha "tocando" da conversa pelo resultado da chamada e
        avisa a interface. So a primeira chamada por id tem efeito."""
        dados = self._chamadas.pop(chamada, None)
        if dados is None:
            return
        motivo = (motivo or "").lower()
        if dados["atendida"]:
            fase = "atendida"
            segundos = max(0, int(fim - dados["atendida"]))
        elif any(t in motivo for t in ("reject", "declin", "recusad")):
            fase, segundos = "recusada", 0
        else:
            fase, segundos = "perdida", 0
        if fase == "atendida" and dados.get("aqui"):
            fase = "atendida_aqui"
        texto = ch.texto_na_conversa(dados["video"], fase, segundos)

        def aplicar(x):
            x.texto = texto
        self._alterar(dados["cid"], "chamada-" + chamada, aplicar,
                      "chamada")
        if dados["velha"]:
            return                     # so a linha na conversa, sem aviso
        self.barramento.publicar(ev.ChamadaWhatsApp(
            self.conta.id, dados["cid"], dados["nome"], dados["video"],
            fase, chamada, segundos))

    def _anotar_reenvio(self, origem):
        """Pedido de reenvio do meu proprio numero: e um aparelho meu que nao
        decifrou o que mandei so para ele (como o pedido de historico)."""
        eu = self.cliente.get_me()
        if origem.IsFromMe and origem.Chat.User in {eu.JID.User, eu.LID.User}:
            log.warning("o celular não decifrou um pedido deste aparelho")
            self._celular_pediu_reenvio_em = time.time()

    def _status_visto_em_outro_aparelho(self, ids):
        """Status visto no celular: tira das nao lidas da conversa de status
        do autor tantas quantas foram vistas (nunca abaixo de zero)."""
        achadas = [x for x in self.banco.mensagens_por_id(self.conta.id, ids)
                   if x.conversa_id.startswith(PREFIXO_STATUS)]
        if not achadas:
            log.info("status visto em outro aparelho: %d mensagens que não "
                     "estão guardadas", len(ids))
            return
        vistas = {}
        for x in achadas:
            vistas[x.conversa_id] = vistas.get(x.conversa_id, 0) + 1
        mudou = False
        for sid, quantas in vistas.items():
            with self._trava:
                conv = self._conversas.get(sid)
                if conv is None or conv.nao_lidas == 0:
                    continue
                conv.nao_lidas = max(0, conv.nao_lidas - quantas)
                novo = conv.nao_lidas
                vistos = {x.id for x in achadas if x.conversa_id == sid}
                if sid in self._nao_lidas:
                    resto = [t for t in self._nao_lidas[sid]
                             if t[0] not in vistos]
                    if resto:
                        self._nao_lidas[sid] = resto
                    else:
                        self._nao_lidas.pop(sid)
            self.banco.atualizar_conversa(self.conta.id, sid, nao_lidas=novo)
            log.info("status visto em outro aparelho (%s): %d não lidas",
                     sid, novo)
            mudou = True
        if mudou:
            self._publicar_conversas()

    def _ao_recibo(self, cliente, e):
        try:
            origem = e.MessageSource
            cid = self._id_da_conversa(origem.Chat)
            tipo = int(e.Type)
            if tipo == RECIBO_REENVIO:
                self._anotar_reenvio(origem)
                return
            # com a confirmacao de leitura ligada, o celular avisa os outros
            # aparelhos com um recibo de leitura comum cujo remetente sou eu
            # (nao com o tipo "lida por mim"): ler no celular vem assim
            if origem.IsFromMe and tipo == RECIBO_LIDO:
                tipo = RECIBO_LIDO_POR_MIM
            elif origem.IsFromMe and tipo == RECIBO_OUVIDO:
                tipo = RECIBO_OUVIDO_POR_MIM
            if tipo in (RECIBO_LIDO_POR_MIM, RECIBO_OUVIDO_POR_MIM):
                log.info("recibo de outro aparelho meu: %s (%d mensagens)",
                         "lida" if tipo == RECIBO_LIDO_POR_MIM else "ouvida",
                         len(e.MessageIDs))
            if tipo == RECIBO_LIDO_POR_MIM and cid in IGNORAR_CONVERSAS:
                # status visto no celular: o recibo vem do chat de status
                # (status@broadcast); a conversa daqui e `status:<autor>`
                self._status_visto_em_outro_aparelho(list(e.MessageIDs))
                return
            if tipo == RECIBO_LIDO_POR_MIM:
                # lida no celular ou em outro aparelho
                with self._trava:
                    self._nao_lidas.pop(cid, None)
                    conv = self._conversas.get(cid)
                    if conv is None or conv.nao_lidas == 0:
                        return
                    conv.nao_lidas = 0
                self.banco.atualizar_conversa(self.conta.id, cid, nao_lidas=0)
                self._publicar_conversas()
                return
            if tipo == RECIBO_OUVIDO_POR_MIM:
                # voz ou audio recebido que eu toquei em outro aparelho
                for alvo in list(e.MessageIDs):
                    self._alterar(
                        cid, alvo,
                        lambda x: m.atualizar_extras(x, ouvida=True)
                        if not x.minha else None, "ouvida")
                return
            estado = {RECIBO_ENTREGUE: m.ENTREGUE, RECIBO_LIDO: m.LIDA,
                      RECIBO_OUVIDO: m.REPRODUZIDA}.get(tipo)
            if estado is None and not origem.IsFromMe:
                log.info("recibo de tipo %d ignorado (%d mensagens)", tipo,
                         len(e.MessageIDs))
            if estado is None or origem.IsFromMe:
                return
            if tipo == RECIBO_OUVIDO:
                log.info("recibo de reproduzida (%d mensagens)",
                         len(e.MessageIDs))
            self.banco.salvar_recibos(
                self.conta.id, cid, list(e.MessageIDs),
                self._id_do_participante(origem.Sender),
                {RECIBO_ENTREGUE: "entregue", RECIBO_LIDO: "lida",
                 RECIBO_OUVIDO: "ouvida"}[tipo], segundos(e.Timestamp))
            mudaram = self.banco.mudar_estado(self.conta.id, cid,
                                              list(e.MessageIDs), estado)
            if mudaram:
                self.barramento.publicar(ev.EstadosMensagens(
                    self.conta.id, cid, mudaram, estado))
        except Exception:
            log.exception("erro ao tratar recibo")

    # ----------------------------------------------------------- historico
    def _ao_historico(self, cliente, e):
        try:
            log.info("pacote de histórico: %s", ", ".join(
                "%s=%s" % kv for kv in resumo_historico(e.Data).items()))
            avisos = stubs_do_historico(e.Data)
            if avisos:
                log.info("avisos de sistema nos grupos do pacote (tipo=vezes; "
                         "membros: %s): %s", ",".join(
                             str(t) for t in STUBS_DE_MEMBROS),
                         ", ".join("%d=%d" % kv for kv in sorted(
                             avisos.items())))
            if int(e.Data.syncType) == SYNC_SOB_DEMANDA:
                self._historico_sob_demanda(e.Data)
                return
            tipo = conversas_recentes.tipo_do_pacote(e.Data)
            if tipo == conversas_recentes.SYNC_CONVERSAS_RECENTES:
                self._conversas_recentes_ok.set()
                log.info("o celular respondeu ao pedido de conversas "
                         "recentes com %d conversas", len(e.Data.conversations))
            elif tipo == 0 and len(e.Data.conversations) >= \
                    conversas_recentes.CORTE_DO_BOOTSTRAP:
                self._pedir_conversas_restantes()
            self.guardar_historico(e.Data)
            self._fila.put(self._unir_conversas_lid)
            pct = min(100, int(e.Data.progress))
            self._progresso_historico = 0 if pct >= 100 else pct
            self.barramento.publicar(ev.ProgressoSincronia(
                self.conta.id, pct))
        except Exception:
            log.exception("erro ao ler o pacote de histórico")

    def _pedir_conversas_restantes(self):
        """O pacote do pareamento veio cheio (o celular o corta em cerca de
        399 conversas): depois de um tempo, pede ao celular as conversas que
        ficaram de fora, uma variante do pedido por vez, ate ele responder.
        Experimental: o que acontece fica no log."""
        if self._pedindo_conversas:
            return
        self._pedindo_conversas = True
        self._conversas_recentes_ok.clear()

        def pedir():
            try:
                if self._conversas_recentes_ok.wait(
                        conversas_recentes.ESPERA_INICIAL):
                    return
                total = len(conversas_recentes.VARIANTES)
                for i, variante in enumerate(conversas_recentes.VARIANTES):
                    if not self._conectada or self.cliente is None:
                        return
                    try:
                        self.cliente.send_peer_message(
                            conversas_recentes.pedido(variante))
                        log.info("pedi ao celular as conversas que o "
                                 "pareamento omitiu (tentativa %d de %d, "
                                 "variante %s)", i + 1, total, variante[0])
                    except Exception as erro:
                        log.info("pedido de conversas ao celular não "
                                 "enviado: %s", type(erro).__name__)
                    if self._conversas_recentes_ok.wait(
                            conversas_recentes.ESPERA_ENTRE_PEDIDOS):
                        return
                log.info("o celular não respondeu ao pedido de conversas")
            finally:
                self._pedindo_conversas = False

        threading.Thread(target=pedir, daemon=True,
                         name="conversas-recentes").start()

    def _meus_usuarios(self):
        try:
            eu = self.cliente.get_me()
            return {x for x in (eu.JID.User, getattr(eu.LID, "User", ""))
                    if x}
        except Exception:
            return set()

    def _aviso_do_historico(self, wmi, cid, meus, limite=0):
        """Aviso de entrada ou saida de membros que veio no historico do
        celular (mensagem de sistema do grupo), no mesmo formato e com o mesmo
        id dos avisos ao vivo, para nao duplicar. None se nao e desse tipo."""
        tipo = STUBS_DE_MEMBROS.get(int(wmi.messageStubType))
        if tipo is None:
            return None
        data = segundos(wmi.messageTimestamp)
        if not data or (limite and data < limite):
            return None
        autor = _jid_do_parametro(wmi.key.participant or wmi.participant or "")
        alvos = [_jid_do_parametro(p) for p in wmi.messageStubParameters if p]
        alvos = [a for a in alvos if _usuario_do_jid(a)]
        if not alvos and tipo in ("saiu", "convite", "aprovado") and autor:
            alvos = [autor]
        if not alvos:
            return None

        def nome(jid):
            usuario = _usuario_do_jid(jid)
            if usuario in meus:
                return "Você"
            achado = self.nome_de_participante(
                "%s@%s" % (usuario, jid.split("@")[1].split(":")[0])
                if "@" in jid else jid)
            if achado:
                return achado
            if "@" in jid and jid.split("@")[1].startswith("s.whatsapp"):
                return "+" + usuario
            return "Alguém"
        nomes = [nome(a) for a in alvos]
        quem = nomes[0] if len(nomes) == 1 else \
            ", ".join(nomes[:-1]) + " e " + nomes[-1]
        por_outro = bool(autor) and not all(
            _usuario_do_jid(a) == _usuario_do_jid(autor) for a in alvos)
        entrou = tipo in ("adicionou", "convite", "aprovado")
        if tipo == "adicionou" and por_outro:
            frase = "%s adicionou %s ao grupo." % (nome(autor), quem)
        elif tipo == "removeu" and por_outro:
            frase = "%s removeu %s do grupo." % (nome(autor), quem)
        elif tipo == "convite":
            frase = "%s entrou no grupo por um convite." % quem
        elif tipo == "aprovado":
            frase = "%s entrou no grupo com o pedido aprovado." % quem
        elif entrou:
            frase = "%s entrou no grupo." % quem
        else:
            frase = "%s saiu do grupo." % quem
        ids = ",".join(sorted(_usuario_do_jid(a) for a in alvos))
        return m.Mensagem(
            self.conta.id, cid, "aviso-%d-%s-%s" % (
                int(data), "e" if entrou else "s", ids),
            autor="", data=data, tipo=m.AVISO_MEMBROS, texto=frase)

    def guardar_historico(self, dados):
        """Guarda conversas, nomes e mensagens de um pacote de historico."""
        inicio = time.perf_counter()
        for x in dados.phoneNumberToLidMappings:
            if x.lidJID and x.pnJID:
                self._lid_para_numero[x.lidJID] = x.pnJID
        for x in dados.pushnames:
            if x.ID and x.pushname:
                self._apelidos[x.ID] = x.pushname
        dias = OPCOES_HISTORICO.get(self.historico,
                                    OPCOES_HISTORICO["recentes"])[1]
        limite = time.time() - dias * 86400 if dias else 0
        convs, msgs, fichas = [], [], []
        meus = self._meus_usuarios()
        for c in dados.conversations:
            cid = self._normalizar_id(c.ID)
            if not cid or cid in IGNORAR_CONVERSAS or \
                    jid_de_texto(cid)[1] in IGNORAR_SERVIDORES:
                continue
            grupo = cid.endswith("@g.us")
            usuario, servidor = jid_de_texto(cid)
            nome = c.name or c.displayName or ""
            data = segundos(c.conversationTimestamp or c.lastMsgTimestamp)
            novas = []
            for h in c.messages:
                if grupo:
                    aviso = self._aviso_do_historico(h.message, cid, meus,
                                                     limite)
                    if aviso is not None:
                        novas.append(aviso)
                        continue
                x, rem = converter_historico(
                    h.message, self.conta.id, cid,
                    self._apelidos.get(h.message.key.participant or
                                       h.message.participant, ""))
                if x is None or (limite and x.data < limite):
                    continue
                self._enriquecer_mencoes(x, rede=False)
                if self.banco.depuracao:
                    self.banco.guardar_depuracao(
                        self.conta.id, cid, x.id, estrutura_bruta(h.message))
                novas.append(x)
                if x.tipo in armazem.BAIXAVEIS and \
                        h.message.HasField("message"):
                    ficha = ficha_de(desembrulhar(h.message.message))
                    if ficha:
                        fichas.append((self.conta.id, cid, x.id, ficha))
                if not x.minha:
                    self._remetentes[x.id] = (rem, x.texto)
            if novas:
                data = max(data, max(x.data for x in novas))
            with self._trava:
                conv = self._conversas.get(cid)
                if conv is None and not grupo and not novas and not data                         and not c.unreadCount and not c.pinned:
                    # entrada de contato da agenda, sem conversa iniciada
                    # (sem mensagem, hora nem nao lida): o celular nao a
                    # mostra, entao o Aurora Social tambem nao cria
                    continue
                if conv is None:
                    if not nome:
                        nome = "Grupo" if grupo else self._nome_por_texto(
                            usuario, servidor)
                    conv = m.Conversa(self.conta.id, cid, nome, self.servico,
                                      "grupo" if grupo else "privada",
                                      data=data)
                    self._conversas[cid] = conv
                elif nome and conv.nome in ("Grupo", "", SEM_NOME) or \
                        (nome and (conv.nome.startswith("+") or
                                   parece_codigo(conv.nome))):
                    conv.nome = nome
                conv.data = max(conv.data, data)
                if c.HasField("archived"):
                    conv.arquivada = bool(c.archived)
                if c.HasField("locked"):
                    conv.trancada = bool(c.locked)
                if c.HasField("pinned"):
                    conv.fixada = int(c.pinned) > 0
                if c.HasField("muteEndTime"):
                    conv.silenciada_ate = fim_do_silencio(c.muteEndTime)
                if c.HasField("unreadCount"):
                    conv.nao_lidas = int(c.unreadCount)
            if not grupo:
                for x in novas:
                    if not x.minha:
                        x.autor = m.nome_para_autor(conv) or x.autor or                             conv.nome
            if grupo and conv.nome == "Grupo" and \
                    cid not in self._nomes_grupo_pedidos:
                self._nomes_grupo_pedidos.add(cid)
                self._fila.put(lambda cid=cid, u=usuario, s=servidor:
                               self._buscar_nome_grupo(cid, _jid_obj(u, s)))
            convs.append(conv)
            msgs.extend(novas)
        so_telefone = [c.id for c in convs if c.tipo == "privada" and (
            c.nome.startswith("+") or c.nome == SEM_NOME)
            and c.id not in self._nomes_empresa_pedidos]
        if so_telefone:
            self._nomes_empresa_pedidos.update(so_telefone)
            self._fila.put(lambda ids=so_telefone:
                           self._consultar_empresas(ids))
        if convs:
            self.banco.salvar_conversas(convs)
        if msgs:
            self.banco.salvar_mensagens(msgs)
            if fichas:
                self.banco.salvar_fichas(fichas)
        log.info("histórico guardado: %d conversas e %d mensagens em %.2fs "
                 "(%d arquivadas, %d trancadas no celular)",
                 len(convs), len(msgs), time.perf_counter() - inicio,
                 sum(1 for c in convs if c.arquivada),
                 sum(1 for c in convs if c.trancada))
        if convs:
            self._publicar_conversas()
            self._fila.put(self._conferir_arquivadas)

    # ---------------------------------------- mensagens que faltam (celular)
    def buscar_mensagens_que_faltam(self, conversa_id):
        """Varre o historico do celular para tras, a partir da mensagem mais
        nova que temos na conversa: cada pedido traz ~50 mensagens
        imediatamente anteriores a uma ancora e a resposta (pacote de
        historico ON_DEMAND) vira a proxima ancora, ate cobrir o que ja
        guardamos, o celular nao ter mais nada ou chegar ao limite de
        rodadas. So guarda o que faltava; o resultado vem num aviso."""
        pedir = getattr(self.cliente, "request_history_sync", None)
        if self.cliente is None or not self._conectada:
            return "A conta não está conectada."
        if pedir is None:
            return "Esta versão do componente do WhatsApp não faz essa busca."
        if "@" not in (conversa_id or "") or \
                conversa_id.startswith("status:"):
            return "Esta conversa não tem busca de mensagens."
        ancora = next((x for x in reversed(self.banco.mensagens(
            self.conta.id, conversa_id, 20)) if x.tipo != m.AGUARDANDO), None)
        if ancora is None:
            return "Não há mensagem na conversa para servir de referência."
        if not self._iniciar_varredura(conversa_id, (
                ancora.id, ancora.minha, ancora.remetente, ancora.data)):
            return "Já estou buscando as mensagens desta conversa."
        return ""

    def buscar_movimentacao(self, conversa_id, dias=60):
        """Varre o historico do grupo no celular, da mensagem mais nova que
        temos para tras, ate `dias` dias, guardando os avisos de entrada e
        saida de membros que vierem (as mensagens comuns tambem, se faltarem).
        O fim vem como um aviso."""
        pedir = getattr(self.cliente, "request_history_sync", None)
        if self.cliente is None or not self._conectada:
            return "A conta não está conectada."
        if pedir is None:
            return "Esta versão do componente do WhatsApp não faz essa busca."
        if not (conversa_id or "").endswith("@g.us"):
            return "Só os grupos têm movimentação de membros."
        ancora = next((x for x in reversed(self.banco.mensagens(
            self.conta.id, conversa_id, 40))
            if x.tipo not in (m.AGUARDANDO, m.AVISO_MEMBROS)
            and not x.id.startswith("local-")), None)
        if ancora is None:
            return "Não há mensagem no grupo para servir de referência."
        if not self._iniciar_varredura(conversa_id, (
                ancora.id, ancora.minha, ancora.remetente, ancora.data),
                corte=time.time() - dias * 86400):
            return "Já estou buscando as mensagens deste grupo."
        return ""

    AVISO_MAIS_ANTIGAS = ("Abra o WhatsApp no celular para buscar mensagens "
                          "mais antigas.")

    def buscar_mais_antigas(self, conversa_id, quantas):
        """Uma rodada da varredura, a partir da mensagem mais antiga guardada:
        cada pedido traz ate QUANTAS_SOB_DEMANDA do celular."""
        if self.cliente is None or not self._conectada:
            return "A conta não está conectada."
        if getattr(self.cliente, "request_history_sync", None) is None:
            return "Esta versão do componente do WhatsApp não faz essa busca."
        if "@" not in (conversa_id or "") or \
                conversa_id.startswith("status:"):
            return "Esta conversa não tem mensagens mais antigas para buscar."
        x = self.banco.mensagem_mais_antiga(self.conta.id, conversa_id)
        if x is None:
            return "Não há mensagem na conversa para servir de referência."
        if not self._iniciar_varredura(
                conversa_id, (x.id, x.minha, x.remetente, x.data),
                antigas=True):
            return "Já estou buscando as mensagens desta conversa."
        return ""

    def _fim_das_antigas(self, conversa_id, novas=0, texto=""):
        self.barramento.publicar(ev.MaisAntigas(
            self.conta.id, conversa_id, novas, texto))

    def _iniciar_varredura(self, conversa_id, ancora, auto=False,
                           antigas=False, corte=0):
        """Abre a varredura da conversa e pede a primeira rodada. False se
        ja ha uma em andamento nela."""
        with self._trava:
            if conversa_id in self._varreduras:
                return False
            self._varreduras[conversa_id] = dict(
                rodadas=0, novas=0, consultadas=0, ancora_anterior="",
                auto=auto, antigas=antigas, corte=corte, avisos=0,
                mais_antiga_local=self.banco.data_mais_antiga(
                    self.conta.id, conversa_id))
        self._pedir_rodada(conversa_id, ancora)
        return True

    def _agendar_varreduras_automaticas(self):
        """Depois da sincronia ao reconectar: o WhatsApp so entrega a parte
        final do que chegou com o programa fechado. Cada conversa que
        recebeu mensagens atrasadas tem um buraco logo antes da mais antiga
        entregue; a busca sozinha pede ao celular o que ha antes dela."""
        with self._trava:
            ancoras = self._ancoras_da_sincronia
            self._ancoras_da_sincronia = {}
        if not ancoras:
            return
        if getattr(self.cliente, "request_history_sync", None) is None:
            log.info("busca sozinha ao reconectar: esta DLL não faz a busca")
            return
        itens = [(cid, a) for cid, a in ancoras.items()
                 if "@" in cid and cid not in IGNORAR_CONVERSAS
                 and not cid.endswith(("@newsletter", "@broadcast"))
                 and not cid.startswith("status:")]
        itens.sort(key=lambda x: -x[1][3])
        itens = itens[:LIMITE_AUTOMATICAS]
        if not itens:
            return
        log.info("busca sozinha ao reconectar: %d conversas com mensagens "
                 "atrasadas", len(itens))
        with self._trava:
            self._auto_fila.extend(itens)
            self._auto_resumo = dict(total=len(itens), buscadas=0, novas=0,
                                     conversas=0)
        self.barramento.publicar(ev.Aviso(
            self.conta.id, "Buscando mensagens que faltam em %d %s. Aviso "
            "quando terminar." % (len(itens), "conversa" if len(itens) == 1
                                  else "conversas"), falar=False))
        self._fila.put(self._seguir_automaticas)

    def _seguir_automaticas(self):
        """Uma busca sozinha de cada vez, so quando nao ha outra andando."""
        while True:
            with self._trava:
                if bool(self._varreduras) or not self._conectada:
                    return
                acabou = not self._auto_fila
                if not acabou:
                    cid, ancora = self._auto_fila.pop(0)
            if acabou:
                self._fim_das_automaticas()
                return
            if not self._ha_buraco_antes(cid, ancora):
                continue
            if self._iniciar_varredura(cid, ancora, auto=True):
                return

    def _fim_das_automaticas(self):
        """Todas as buscas sozinhas desta reconexao terminaram: diz o
        resultado, para a pessoa saber que nao ha mais nada a caminho."""
        with self._trava:
            r = self._auto_resumo
            self._auto_resumo = None
        if not r:
            return
        n = r["total"]
        conversas = "%d %s" % (n, "conversa" if n == 1 else "conversas")
        if r["novas"]:
            texto = ("Busca automática concluída em %s: encontrei %s, em %d "
                     "%s." % (conversas, _achadas(r["novas"], False),
                              r["conversas"], "conversa" if r["conversas"] == 1
                              else "conversas"))
        else:
            texto = ("Busca automática concluída em %s: não faltava nenhuma "
                     "mensagem." % conversas)
        log.info("busca sozinha ao reconectar terminou: %d conversas, %d "
                 "buscadas no celular, %d mensagens novas", n,
                 r["buscadas"], r["novas"])
        self.barramento.publicar(ev.Aviso(
            self.conta.id, texto, falar=bool(config.Config().get(
                "falar_fim_da_busca_sozinha"))))

    def _ha_buraco_antes(self, conversa_id, ancora):
        """Ha mensagem guardada antes da ancora e uma folga entre as duas?
        Sem mensagem antes, nao e buraco: e uma conversa nova."""
        try:
            antes = self.banco.data_antes_de(self.conta.id, conversa_id,
                                             ancora[3])
        except Exception:
            return False
        return bool(antes) and ancora[3] - antes > 60

    def _info_da_ancora(self, conversa_id, ancora):
        id_, minha, remetente, data = ancora
        grupo = conversa_id.endswith("@g.us")
        quem = (self._jid(remetente) if remetente and "@" in remetente
                else _jid_obj("", ""))
        return info_da_mensagem(self._jid(conversa_id), quem, id_, minha,
                                grupo, data)

    def _pedir_rodada(self, conversa_id, ancora):
        """Uma rodada da varredura: pede ao celular as mensagens anteriores
        a `ancora` (id, minha, remetente, data)."""
        with self._trava:
            if conversa_id not in self._varreduras:
                return
            self._varreduras[conversa_id]["ancora_anterior"] = ancora[0]
            self._pedidos_de_historico += 1
        try:
            info = self._info_da_ancora(conversa_id, ancora)
        except Exception:
            log.warning("não montei a âncora do pedido", exc_info=True)
            with self._trava:
                self._pedidos_de_historico = max(
                    0, self._pedidos_de_historico - 1)
            varredura = self._terminar_varredura(conversa_id)
            if varredura and varredura.get("antigas"):
                self._fim_das_antigas(conversa_id, texto=NAO_PEDI_AS_ANTIGAS)
            return
        self._pedir_historico(conversa_id, info, ancora[0])

    def _pedir_historico(self, conversa_id, info, ancora_id):
        try:
            # a assinatura oficial (neonize 0.10) leva a conversa, o id, se
            # fui eu, a hora e quantas; a DLL de teste da 0.5.2 levava o info
            origem = info.MessageSource
            self.cliente.request_history_sync(
                origem.Chat, info.ID, bool(origem.IsFromMe),
                int(info.Timestamp), QUANTAS_SOB_DEMANDA)
            log.info("histórico pedido ao celular: conversa=%s âncora=%s "
                     "quantas=%d", conversa_id, ancora_id,
                     QUANTAS_SOB_DEMANDA)
            relogio = threading.Timer(ESPERA_DO_HISTORICO,
                                      self._pedido_sem_resposta,
                                      args=(conversa_id,))
            relogio.daemon = True
            with self._trava:
                self._relogios_de_historico.append(relogio)
            relogio.start()
        except Exception:
            with self._trava:
                self._pedidos_de_historico = max(
                    0, self._pedidos_de_historico - 1)
            log.warning("não consegui pedir o histórico", exc_info=True)
            varredura = self._terminar_varredura(conversa_id)
            if varredura and varredura.get("auto"):
                return
            if varredura and varredura.get("antigas"):
                self._fim_das_antigas(conversa_id, texto=NAO_PEDI_AS_ANTIGAS)
                return
            self.barramento.publicar(ev.Aviso(
                self.conta.id, "Não consegui pedir as mensagens ao celular."))

    def _terminar_varredura(self, conversa_id):
        with self._trava:
            varredura = self._varreduras.pop(conversa_id, None)
            tem_fila = bool(self._auto_fila)
            if varredura and varredura.get("auto") and self._auto_resumo:
                self._auto_resumo["buscadas"] += 1
                self._auto_resumo["novas"] += varredura.get("novas", 0)
                if varredura.get("novas"):
                    self._auto_resumo["conversas"] += 1
        if tem_fila:
            self._fila.put(self._seguir_automaticas)
        return varredura

    def _conferir_fim_das_automaticas(self):
        """Chamada depois de fechar uma busca sozinha: se foi a ultima da
        fila, anuncia o fim (depois do aviso daquela conversa)."""
        with self._trava:
            ultima = (self._auto_resumo is not None and
                      not self._auto_fila and
                      not any(v.get("auto")
                              for v in self._varreduras.values()))
        if ultima:
            self._fim_das_automaticas()

    def _pedido_sem_resposta(self, conversa_id):
        """O celular nao respondeu ao pedido a tempo: diz isso em vez de
        ficar em silencio (desligado, sem internet ou sem a mensagem)."""
        with self._trava:
            if not self._relogios_de_historico or \
                    self._pedidos_de_historico <= 0:
                return
            self._relogios_de_historico.pop(0)
            self._pedidos_de_historico -= 1
        varredura = self._terminar_varredura(conversa_id)
        log.warning("o celular não respondeu ao pedido de histórico: "
                    "conversa=%s (rodadas feitas: %d)", conversa_id,
                    varredura["rodadas"] if varredura else 0)
        if varredura and varredura.get("auto"):
            self._conferir_fim_das_automaticas()
            return                       # busca sozinha: fica so no log
        sessao_com_defeito = time.time() - self._celular_pediu_reenvio_em <= \
            ESPERA_DO_HISTORICO + 5
        if varredura and varredura.get("antigas"):
            self._fim_das_antigas(
                conversa_id, texto=TEXTO_SESSAO_COM_DEFEITO
                if sessao_com_defeito else "O celular não respondeu. Abra o "
                "WhatsApp no celular, com internet, e aperte Home de novo.")
            return
        if sessao_com_defeito:
            self.barramento.publicar(ev.Aviso(self.conta.id,
                                              TEXTO_SESSAO_COM_DEFEITO))
            return
        if varredura and varredura["rodadas"]:
            texto = ("O celular parou de responder à busca de mensagens que "
                     "faltam. Até aqui encontrei %s." % _achadas(
                         varredura["novas"]))
        else:
            texto = ("O celular não respondeu ao pedido de mensagens que "
                     "faltam. Ele precisa estar ligado e com internet.")
        self.barramento.publicar(ev.Aviso(self.conta.id, texto))

    def _historico_sob_demanda(self, dados):
        """Guarda a resposta de uma rodada e decide se pede a proxima ou
        avisa o resultado; se algo falhar no meio, avisa mesmo assim."""
        with self._trava:
            esperando = self._pedidos_de_historico > 0
            if esperando and self._relogios_de_historico:
                self._relogios_de_historico.pop(0).cancel()
            if esperando:
                self._pedidos_de_historico -= 1
        try:
            novas, resumo = self._guardar_sob_demanda(dados)
        except Exception:
            log.exception("erro ao guardar a resposta do pedido de histórico")
            autos = all(v.get("auto") or v.get("antigas")
                        for v in self._varreduras.values())
            for cid in list(self._varreduras):
                if self._terminar_varredura(cid).get("antigas"):
                    self._fim_das_antigas(
                        cid, texto="O celular respondeu, mas não consegui "
                        "ler as mensagens.")
            self._conferir_fim_das_automaticas()
            if esperando and not autos:
                self.barramento.publicar(ev.Aviso(
                    self.conta.id, "O celular respondeu, mas não consegui "
                    "ler as mensagens."))
            return
        cid = resumo["conversa"]
        with self._trava:
            varredura = self._varreduras.get(cid)
            if varredura is not None:
                varredura["rodadas"] += 1
                varredura["novas"] += novas
                varredura["avisos"] = varredura.get("avisos", 0) + \
                    resumo.get("avisos", 0)
                varredura["consultadas"] += resumo["total"]
        if varredura is None:
            # parte atrasada de uma resposta, ou pedido sem varredura
            if novas:
                self.barramento.publicar(ev.Aviso(
                    self.conta.id, "Encontrei %s." % _achadas(novas, False)))
            return
        if varredura.get("corte") and resumo["mais_antiga"]:
            varredura["alcance"] = min(
                varredura.get("alcance") or resumo["mais_antiga"],
                resumo["mais_antiga"])
        motivo = self._motivo_de_parar(varredura, resumo, novas)
        if varredura.get("corte") and motivo in (
                "fim do histórico", "sem avanço") and \
                self._saltar_na_movimentacao(cid, varredura):
            return
        if not motivo:
            ancora = resumo["ancora"]
            relogio = threading.Timer(
                ESPERA_ENTRE_RODADAS, lambda: self._fila.put(
                    lambda: self._pedir_rodada(cid, ancora)))
            relogio.daemon = True
            relogio.start()
            return
        self._terminar_varredura(cid)
        log.info("busca de mensagens que faltam terminou (%s)%s: %d rodadas, "
                 "%d mensagens do celular, %d novas", motivo,
                 " [sozinha]" if varredura.get("auto") else "",
                 varredura["rodadas"], varredura["consultadas"],
                 varredura["novas"])
        if varredura.get("corte"):
            conv = self._conversas.get(cid)
            texto = "Movimentação dos membros%s: %s (conferi %d mensagens do " \
                "celular)." % (
                    " de %s" % conv.nome if conv is not None and conv.nome
                    else "",
                    "encontrei %d aviso%s de entrada ou saída" % (
                        varredura["avisos"],
                        "" if varredura["avisos"] == 1 else "s")
                    if varredura["avisos"] else
                    "não encontrei avisos novos", varredura["consultadas"])
            if motivo == "limite":
                texto += (" A busca parou no limite de %d rodadas, sem chegar "
                          "aos %d dias." % (RODADAS_MOVIMENTACAO, 60))
            self.barramento.publicar(ev.Aviso(self.conta.id, texto))
            return
        if varredura.get("antigas"):
            self._fim_das_antigas(
                cid, varredura["novas"], "" if varredura["novas"] else
                "O celular não tem mensagens mais antigas desta conversa.")
            return
        if varredura.get("auto"):
            if varredura["novas"]:
                conv = self._conversas.get(cid)
                self.barramento.publicar(ev.Aviso(
                    self.conta.id, "Busca automática: encontrei %s em %s." % (
                        _achadas(varredura["novas"], False),
                        conv.nome if conv is not None and conv.nome
                        else "uma conversa")))
            self._conferir_fim_das_automaticas()
            return
        if varredura["novas"]:
            texto = "Encontrei %s (conferi %d mensagens do celular)." % (
                _achadas(varredura["novas"], False), varredura["consultadas"])
        else:
            texto = ("O celular não tem mensagens que faltem aqui (conferi "
                     "%d mensagens)." % varredura["consultadas"])
        if motivo == "limite":
            texto += (" A busca parou no limite de %d rodadas; use de novo "
                      "para continuar." % RODADAS_MAXIMAS)
        self.barramento.publicar(ev.Aviso(self.conta.id, texto))

    def _saltar_na_movimentacao(self, cid, varredura):
        """O celular encerrou a resposta antes do prazo (o ultimo pacote traz
        so o aviso de criptografia do inicio da conversa, ou nada). Antes de
        desistir, recomeca de uma mensagem nossa mais antiga que o ponto
        alcancado: se o celular tiver mais para tras, a busca segue. True se
        pediu de novo."""
        if varredura.get("saltos", 0) >= SALTOS_DA_MOVIMENTACAO:
            return False
        alcance = varredura.get("alcance") or 0
        if not alcance or alcance <= varredura["corte"]:
            return False
        ant = self.banco.mensagem_anterior_a(self.conta.id, cid, alcance)
        if ant is None or ant.id == varredura.get("ancora_anterior"):
            return False
        varredura["saltos"] = varredura.get("saltos", 0) + 1
        log.info("movimentação: o celular encerrou o histórico antes do "
                 "prazo; recomeçando de uma mensagem guardada mais antiga "
                 "(salto %d)", varredura["saltos"])
        ancora = (ant.id, ant.minha, ant.remetente, ant.data)
        varredura["alcance"] = ant.data
        relogio = threading.Timer(
            ESPERA_ENTRE_RODADAS, lambda: self._fila.put(
                lambda: self._pedir_rodada(cid, ancora)))
        relogio.daemon = True
        relogio.start()
        return True

    @staticmethod
    def _motivo_de_parar(varredura, resumo, novas):
        """"" se a varredura deve pedir mais uma rodada; senao por que parou."""
        if varredura.get("antigas"):
            return "uma rodada a cada Home"
        if varredura.get("corte"):
            ancora = resumo["ancora"]
            if ancora is None or not resumo["total"]:
                return "fim do histórico"
            if ancora[0] == varredura["ancora_anterior"]:
                return "sem avanço"
            if resumo["mais_antiga"] and \
                    resumo["mais_antiga"] < varredura["corte"]:
                return "chegou ao prazo"
            if varredura["rodadas"] >= RODADAS_MOVIMENTACAO:
                return "limite"
            return ""
        ancora = resumo["ancora"]
        if ancora is None or not resumo["total"]:
            return "fim do histórico"
        if ancora[0] == varredura["ancora_anterior"]:
            return "sem avanço"
        if varredura["rodadas"] >= RODADAS_MAXIMAS:
            return "limite"
        if varredura.get("auto"):
            # a busca sozinha so quer o buraco que fica logo antes do que
            # chegou: acabou quando uma rodada nao traz nada novo
            if not novas:
                return "sem mais buracos"
            if varredura["rodadas"] >= RODADAS_AUTOMATICAS:
                return "limite"
            return ""
        local = varredura["mais_antiga_local"]
        if local and resumo["mais_antiga"] < local and not novas:
            return "cobriu o que já havia"
        return ""

    def _guardar_sob_demanda(self, dados):
        """Resposta de um pedido de historico: guarda so as mensagens
        (sem mexer em nao lidas, arquivada, fixada...), sem avisos, e conta
        as que nao tinhamos ou eram so uma marca "aguardando". Devolve
        (novas, resumo): o resumo diz a conversa, quantas mensagens vieram e
        qual a mais antiga (a ancora da proxima rodada)."""
        novas, por_conversa = 0, {}
        meus = self._meus_usuarios()
        avisos = 0
        total = ja_tinha = sem_conteudo = 0
        conversa, antiga = "", None
        for c in dados.conversations:
            cid = self._normalizar_id(c.ID)
            if not cid or cid in IGNORAR_CONVERSAS:
                continue
            conversa = conversa or cid
            msgs = []
            for h in c.messages:
                total += 1
                if cid.endswith("@g.us"):
                    aviso = self._aviso_do_historico(h.message, cid, meus)
                    if aviso is not None:
                        # guardado sem contar entre as mensagens novas
                        if self.banco.mensagem(self.conta.id, cid,
                                               aviso.id) is None:
                            msgs.append(aviso)
                            avisos += 1
                        if (self._varreduras.get(cid) or {}).get("corte") \
                                and h.message.key.ID and (
                                    antiga is None or aviso.data < antiga[3]):
                            # na busca da movimentacao o aviso tambem serve
                            # de ancora: pode haver trechos so de avisos
                            antiga = (h.message.key.ID,
                                      bool(h.message.key.fromMe),
                                      _sem_aparelho(
                                          h.message.key.participant or
                                          h.message.participant or ""),
                                      aviso.data)
                        continue
                x, rem = converter_historico(
                    h.message, self.conta.id, cid,
                    self._apelidos.get(h.message.key.participant or
                                       h.message.participant, ""))
                if x is None:
                    sem_conteudo += 1
                    continue
                if antiga is None or x.data < antiga[3]:
                    antiga = (x.id, x.minha, rem, x.data)
                antes = self.banco.mensagem(self.conta.id, cid, x.id)
                if antes is not None and antes.tipo != m.AGUARDANDO:
                    ja_tinha += 1
                    continue          # o que ja temos vale mais
                novas += 1
                self._enriquecer_mencoes(x, rede=False)
                if not x.minha:
                    self._remetentes[x.id] = (rem, x.texto)
                msgs.append(x)
            if msgs:
                with self._trava:
                    conv = self._conversas.get(cid)
                if conv is not None and not cid.endswith("@g.us"):
                    for x in msgs:
                        if not x.minha:
                            x.autor = (m.nome_para_autor(conv) or x.autor
                                       or conv.nome)
                self.banco.salvar_mensagens(msgs)
                por_conversa[cid] = len(msgs)
        for cid in por_conversa:
            self.barramento.publicar(ev.MensagensCarregadas(
                self.conta.id, cid, self.banco.mensagens(
                    self.conta.id, cid, 200)))
        log.info("histórico pedido: chegaram %d mensagens novas em %d "
                 "conversas (no pacote: %d mensagens, %d já existiam, %d "
                 "sem conteúdo)", novas, len(por_conversa), total, ja_tinha,
                 sem_conteudo)
        return novas, dict(conversa=conversa, total=total, ancora=antiga,
                           mais_antiga=antiga[3] if antiga else 0,
                           avisos=avisos)

    def _normalizar_id(self, texto):
        usuario, servidor = jid_de_texto(texto)
        cid = "%s@%s" % (usuario, servidor) if usuario else ""
        if cid in self._lid_para_numero:
            return self._lid_para_numero[cid]
        if servidor == "lid" and usuario:
            # o pacote nao trouxe o par: o WhatsApp pode saber (sem isto a
            # conversa ficava gravada como "Contato sem nome", repetida ao
            # lado da conversa pelo telefone)
            pn = self._pn_do_lid(_jid_obj(usuario, servidor))
            if pn is not None and pn.User and pn.Server == "s.whatsapp.net":
                self._lid_para_numero.setdefault(cid, jid_texto(pn))
                return jid_texto(pn)
        return cid

    def _unir_conversas_lid(self):
        """Conversas individuais gravadas pelo endereco @lid passam para o
        telefone quando o WhatsApp ja informa qual e, e junta-se a conversa do
        telefone se ela existir. Depois, a conversa que ainda esta "sem nome"
        ou so com o telefone ganha o nome de perfil, se ele for conhecido.
        Roda ao conectar e a cada pacote de historico."""
        if self.cliente is None or not self._conectada:
            return
        mudou = False
        with self._trava:
            lids = [c.id for c in self._conversas.values()
                    if c.tipo == "privada" and c.id.endswith("@lid")]
        for lid in lids:
            usuario, servidor = jid_de_texto(lid)
            alvo = self._normalizar_id(lid)
            if alvo == lid:
                continue
            try:
                self.banco.unir_conversa(self.conta.id, lid, alvo)
            except Exception:
                log.exception("não consegui juntar uma conversa pelo "
                              "endereço interno ao telefone")
                continue
            with self._trava:
                velha = self._conversas.pop(lid, None)
                atual = self._conversas.get(alvo)
                if velha is not None and atual is None:
                    velha.id = alvo
                    self._conversas[alvo] = velha
                elif velha is not None:
                    atual.data = max(atual.data, velha.data)
                    atual.nao_lidas = max(atual.nao_lidas, velha.nao_lidas)
                    atual.fixada = atual.fixada or velha.fixada
            mudou = True
            log.info("conversa pelo endereço interno juntada à do telefone")
        with self._trava:
            sem_nome = [c for c in self._conversas.values()
                        if c.tipo == "privada" and (
                            c.nome == SEM_NOME or c.nome.startswith("+"))]
        for c in sem_nome:
            usuario, servidor = jid_de_texto(c.id)
            try:
                nome = self._nome_contato(_jid_obj(usuario, servidor))
            except Exception:
                continue
            if nome and nome != c.nome and nome != SEM_NOME and                     not nome.startswith("+"):
                c.nome = nome
                self.banco.atualizar_conversa(self.conta.id, c.id, nome=nome)
                mudou = True
        if mudou:
            self._publicar_conversas()

    def _nome_por_texto(self, usuario, servidor):
        if self.cliente is not None:
            try:
                return self._nome_contato(_jid_obj(usuario, servidor))
            except Exception:
                pass
        apelido = self._apelidos.get("%s@%s" % (usuario, servidor))
        if apelido:
            return apelido
        return "+" + usuario if servidor == "s.whatsapp.net" else SEM_NOME


DESCONECTADA_PELO_CELULAR = "desconectada pelo celular"


def caminho_sessao(pasta, conta_id):
    return os.path.join(pasta, conta_id + ".db")


def dsn_da_sessao(caminho):
    """A DLL monta "file:<nome>?_foreign_keys=on"; os parametros que damos
    depois do "?" valem junto, e o "_fim=" engole o trecho que ela acrescenta.
    WAL e espera de 30 s evitam "database is locked" enquanto o historico
    chega e as mensagens sao decifradas ao mesmo tempo."""
    return caminho + ("?_foreign_keys=on&_journal_mode=WAL"
                      "&_busy_timeout=30000&_fim=")


def _jid_obj(usuario, servidor):
    from neonize.utils.jid import build_jid
    return build_jid(usuario, servidor)


def info_da_mensagem(chat, remetente, id_, minha, grupo, timestamp=0):
    """MessageInfo que o neonize aceita serializar: todos os campos do
    protobuf sao obrigatorios, entao os que o envio nao usa vao vazios."""
    from neonize.proto.Neonize_pb2 import MessageInfo, MessageSource
    origem = MessageSource(
        Chat=chat, Sender=remetente, IsFromMe=minha, IsGroup=grupo,
        SenderAlt=_jid_obj("", ""), RecipientAlt=_jid_obj("", ""),
        BroadcastListOwner=_jid_obj("", ""))
    return MessageInfo(
        MessageSource=origem, ID=id_, ServerID=0, Type="", Pushname="",
        Timestamp=int(timestamp), Category="", Multicast=False, MediaType="", Edit="")
