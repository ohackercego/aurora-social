# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Prepara um arquivo para enviar: tipo, tipo MIME, duracao e tamanho.

Sem FFmpeg (os experimentos mostraram que nao e preciso): o video MP4 tem a
duracao e as dimensoes lidas pelo proprio cabecalho, a nota de voz pelo
cabecalho Ogg/Opus. Formatos que os servicos nao tratam como midia (MKV,
AVI, HEIC...) seguem como documento, sem recodificar.
"""
import mimetypes
import os
from dataclasses import asdict, dataclass, fields, replace

from aurora_social.midia import mp4, opus
from aurora_social.nucleo import modelos as m

LIMITE_BYTES = 2000 * 1048576      # 2 GB: o teto dos dois servicos
EXT_FOTO_ENVIAVEL = {".jpg", ".jpeg", ".png", ".webp"}
MIME_VOZ = "audio/ogg; codecs=opus"
# mensagem de voz estereo: M4A (AAC-LC); o iPhone nao toca Opus estereo
MIME_VOZ_ESTEREO = "audio/mp4"
# o WhatsApp so toca como audio AAC, AMR, MP3, MP4 e Ogg/Opus: um WAV ou FLAC
# enviado como audio aparece como enviado e nao chega ao destino
EXT_AUDIO_QUE_O_WHATSAPP_NAO_TOCA = {".wav", ".flac"}
MIMES_DE_AUDIO = {".m4a": "audio/mp4", ".aac": "audio/aac",
                  ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
                  ".opus": "audio/ogg"}


class ErroEnvio(Exception):
    """O arquivo nao pode ser enviado; o texto e dito a pessoa."""


@dataclass
class Anexo:
    caminho: str
    tipo: str                  # m.FOTO, VIDEO, VOZ, AUDIO ou DOCUMENTO
    nome: str
    mime: str
    tamanho: int
    segundos: int = 0
    largura: int = 0
    altura: int = 0
    aviso: str = ""            # algo que a pessoa deve saber antes
    temporario: bool = False   # gravado pelo app: pode ser movido, nao copiado
    colado: bool = False       # veio do Control V (audio WAV/FLAC e
    #                            convertido na hora de enviar)
    sem_conversao: bool = False   # colado: parece midia, mas nao deu para
    #                               converter; vai como documento
    audio_caminho: str = ""    # figurinha com som: o audio embutido
    audio_mime: str = ""
    audio_segundos: int = 0
    animada: bool = False      # figurinha animada

    @property
    def voz(self):
        return self.tipo == m.VOZ


def anexo_em_dicionario(anexo):
    """Os campos do anexo, para guardar no banco (mensagem agendada)."""
    return asdict(anexo)


def anexo_de_dicionario(dados):
    """O anexo guardado por `anexo_em_dicionario`; campos desconhecidos
    (de outra versao) sao ignorados."""
    campos = {f.name for f in fields(Anexo)}
    return Anexo(**{k: v for k, v in dados.items() if k in campos})


def dados_do_webp(caminho):
    """(largura, altura, animada) de um WebP; (0, 0, False) se nao der para
    ler."""
    try:
        with open(caminho, "rb") as f:
            c = f.read(40)
    except OSError:
        return 0, 0, False
    if len(c) < 30 or c[:4] != b"RIFF" or c[8:12] != b"WEBP":
        return 0, 0, False
    tipo = c[12:16]
    if tipo == b"VP8X":
        animada = bool(c[20] & 0x02)
        return (int.from_bytes(c[24:27], "little") + 1,
                int.from_bytes(c[27:30], "little") + 1, animada)
    if tipo == b"VP8 ":
        return (int.from_bytes(c[26:28], "little") & 0x3FFF,
                int.from_bytes(c[28:30], "little") & 0x3FFF, False)
    if tipo == b"VP8L" and c[20] == 0x2F:
        bits = int.from_bytes(c[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, False
    return 0, 0, False


def como_figurinha(anexo, audio_caminho="", audio_segundos=0):
    """O mesmo arquivo, enviado como figurinha (so vale para WebP): leva o
    tamanho e se e animada, e o audio embutido quando ha."""
    if anexo.tipo != m.FOTO or os.path.splitext(
            anexo.caminho)[1].lower() != ".webp":
        return anexo
    largura, altura, animada = dados_do_webp(anexo.caminho)
    audio = audio_caminho if audio_caminho and os.path.isfile(
        audio_caminho) else ""
    return replace(
        anexo, tipo=m.FIGURINHA, mime="image/webp",
        largura=largura or 512, altura=altura or 512, animada=animada,
        audio_caminho=audio, audio_segundos=audio_segundos if audio else 0,
        audio_mime=(MIME_VOZ if os.path.splitext(audio)[1].lower() in
                    EXT_OGG else _mime(audio, MIME_VOZ)) if audio else "")


def _mime(caminho, padrao="application/octet-stream"):
    ext = os.path.splitext(caminho)[1].lower()
    return MIMES_DE_AUDIO.get(ext) or mimetypes.guess_type(caminho)[0] \
        or padrao


def audio_que_o_whatsapp_nao_toca(anexo):
    return anexo.tipo == m.AUDIO and os.path.splitext(
        anexo.nome)[1].lower() in EXT_AUDIO_QUE_O_WHATSAPP_NAO_TOCA


def como_documento(anexo):
    """O mesmo arquivo, enviado como documento."""
    return replace(anexo, tipo=m.DOCUMENTO, segundos=0)


def converter_para_opus(anexo, pasta):
    """Anexo de audio comum (nao nota de voz) em Ogg/Opus, feito a partir de
    um WAV ou FLAC. Levanta ErroEnvio se nao der para ler o arquivo."""
    from aurora_social.midia import gravador
    os.makedirs(pasta, exist_ok=True)
    nome = os.path.splitext(anexo.nome)[0] + ".ogg"
    destino = os.path.join(pasta, "conv-%d-%s" % (
        int(os.times()[4] * 1000), nome))
    try:
        gravador.converter(anexo.caminho, destino)
        segundos = max(1, int(round(opus.duracao_arquivo(destino))))
    except Exception as erro:
        try:
            os.remove(destino)
        except OSError:
            pass
        raise ErroEnvio("Não consegui converter %s para enviar como áudio "
                        "(%s)." % (anexo.nome, type(erro).__name__))
    return Anexo(destino, m.AUDIO, nome, MIME_VOZ, os.path.getsize(destino),
                 segundos, temporario=True)


def _duracao_audio(caminho):
    try:
        import soundfile as sf
        info = sf.info(caminho)
        return max(1, int(round(info.frames / float(info.samplerate))))
    except Exception:
        pass
    if os.path.splitext(caminho)[1].lower() in (".m4a", ".mp4"):
        try:                         # M4A tem a mesma estrutura do MP4
            return max(1, int(round(mp4.ler(caminho).segundos)))
        except (mp4.NaoEMp4, OSError, ValueError):
            pass
    return 0


def _duracao_m4a(caminho):
    """Segundos de um M4A (0 se nao der para ler)."""
    try:
        return max(1, int(round(mp4.ler(caminho).segundos)))
    except (mp4.NaoEMp4, OSError, ValueError):
        pass
    try:
        import av
        with av.open(caminho) as arq:
            return max(1, int(round(float(arq.duration) / 1e6)))
    except Exception:
        return 0


EXT_OGG = {".ogg", ".opus", ".oga"}


def _segundos_opus(caminho):
    """Duracao de um Ogg/Opus, ou None se o arquivo nao e Ogg/Opus (por
    exemplo Ogg Vorbis, que o WhatsApp nao toca)."""
    try:
        with open(caminho, "rb") as f:
            if b"OpusHead" not in f.read(512):
                return None
        return max(1, int(round(opus.duracao_arquivo(caminho))))
    except (ValueError, OSError):
        return None


def parece_midia(caminho):
    """True se a extensao e de foto, video ou audio (mesmo os formatos que
    os servicos nao tratam como midia)."""
    return os.path.splitext(caminho)[1].lower() in (
        m.EXT_FOTO | m.EXT_VIDEO | m.EXT_AUDIO)


def preparar(caminho, voz=False, temporario=False, como_documento=False,
             colado=False, nome=None):
    """Anexo pronto para um provedor enviar; ErroEnvio se nao der.

    `como_documento`: o arquivo escolhido pelo botao de anexar vai sempre como
    documento, do jeito que esta. `colado`: veio do Control V; foto, video e
    audio seguem como midia quando o formato serve ou foi convertido, e os
    que nao deram vao como documento, marcados em `sem_conversao`. `nome`:
    nome a mostrar no lugar do nome do arquivo em `caminho` (ex.: ao
    encaminhar, o arquivo fica guardado com o codigo da mensagem no nome)."""
    anexo = _preparar(caminho, voz, temporario, como_documento, nome)
    if colado:
        anexo.colado = True
        anexo.sem_conversao = anexo.tipo == m.DOCUMENTO and \
            parece_midia(caminho)
    return anexo


EXT_ATALHO_GOOGLE = frozenset((".gdoc", ".gsheet", ".gslides", ".gdraw",
                               ".gform", ".gsite", ".gmap", ".gtable",
                               ".gjam", ".gscript"))


def _preparar(caminho, voz, temporario, como_documento, nome=None):
    if not caminho or not os.path.isfile(caminho):
        raise ErroEnvio("O arquivo não foi encontrado.")
    tamanho = os.path.getsize(caminho)
    if tamanho == 0:
        raise ErroEnvio("O arquivo está vazio.")
    if tamanho > LIMITE_BYTES:
        raise ErroEnvio("O arquivo tem %s; o limite para enviar é 2 GB." %
                        m.tamanho_legivel(tamanho))
    ext = os.path.splitext(caminho)[1].lower()
    if not nome:
        nome = os.path.basename(caminho)
    elif os.path.splitext(nome)[1].lower() != ext:
        # o nome mostrado tem que ter a extensao de verdade do arquivo
        nome = os.path.splitext(nome)[0] + ext
    if ext in EXT_ATALHO_GOOGLE:
        # o Google Drive para computador mostra Docs, Planilhas e
        # Apresentacoes como atalhos de ~200 bytes que o Windows nao le
        raise ErroEnvio(
            "%s é um atalho do Google Drive, não um arquivo de verdade. "
            "Abra-o no Google, baixe como PDF ou Word e envie o baixado."
            % nome)
    try:
        with open(caminho, "rb") as f:
            f.read(1)
    except OSError:
        # ex.: arquivo so na nuvem ou em uso por outro programa; melhor
        # avisar aqui do que falhar depois, ja na fila de envio
        raise ErroEnvio("Não consegui ler o arquivo. Se ele está só na "
                        "nuvem (Google Drive, OneDrive) ou aberto em outro "
                        "programa, baixe-o ou feche-o e tente de novo.")

    if como_documento and not voz:
        return Anexo(caminho, m.DOCUMENTO, nome, _mime(caminho), tamanho,
                     temporario=temporario)

    if voz and ext == ".m4a":
        segundos = _duracao_m4a(caminho)
        if not segundos:
            raise ErroEnvio("A gravação não está em M4A (AAC).")
        return Anexo(caminho, m.VOZ, nome, MIME_VOZ_ESTEREO, tamanho,
                     segundos, temporario=temporario)
    if voz:
        try:
            segundos = max(1, int(round(opus.duracao_arquivo(caminho))))
        except (ValueError, OSError):
            raise ErroEnvio("A gravação não está em Ogg/Opus.")
        return Anexo(caminho, m.VOZ, nome, MIME_VOZ, tamanho, segundos,
                     temporario=temporario)

    tipo = m.classificar_arquivo(caminho)
    if tipo == m.FOTO:
        if ext not in EXT_FOTO_ENVIAVEL:
            tipo = m.DOCUMENTO     # BMP, HEIC, GIF: vao como documento
        else:
            return Anexo(caminho, m.FOTO, nome, _mime(caminho), tamanho,
                         temporario=temporario)
    elif tipo == m.VIDEO:
        try:
            info = mp4.ler(caminho)
        except (mp4.NaoEMp4, OSError, ValueError):
            tipo = m.DOCUMENTO     # MKV, AVI...: documento
        else:
            aviso = ("Este vídeo usa o formato HEVC (H.265) e pode não "
                     "tocar em todos os celulares.") if info.hevc else ""
            return Anexo(caminho, m.VIDEO, nome, "video/mp4", tamanho,
                         int(round(info.segundos)), info.largura,
                         info.altura, aviso, temporario)
    elif tipo == m.AUDIO and ext in EXT_OGG:
        # o WhatsApp so aceita como audio o Ogg com Opus, e com o tipo
        # "audio/ogg; codecs=opus": com "audio/ogg" so, ou com Vorbis, o envio
        # aparece como feito e nunca chega. Vorbis vai como documento.
        segundos = _segundos_opus(caminho)
        if segundos is not None:
            return Anexo(caminho, m.AUDIO, nome, MIME_VOZ, tamanho, segundos,
                         temporario=temporario)
    elif tipo == m.AUDIO:
        return Anexo(caminho, m.AUDIO, nome, _mime(caminho, "audio/mpeg"),
                     tamanho, _duracao_audio(caminho),
                     temporario=temporario)
    return Anexo(caminho, m.DOCUMENTO, nome, _mime(caminho), tamanho,
                 temporario=temporario)
