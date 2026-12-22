# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Video das chamadas: a camera, o codificador e o decodificador H.264.

O meowcaller leva o video do WhatsApp como H.264 em unidades de acesso
Annex-B (os NAL de um quadro, com os codigos de inicio) e nao codifica nem
decodifica pixels. Aqui isso e feito com o PyAV, que ja vem no Aurora Social, sem
ffmpeg externo:

- `Camera`: abre a camera do Windows (DirectShow) e entrega ate 10 quadros por
  segundo;
- `Codificador`: quadros da camera -> H.264 baseline, sem quadros B, um
  quadro-chave por segundo e o cabecalho (SPS/PPS) em cada um, um delimitador
  antes de cada quadro (que e retirado: o outro lado nao precisa dele);
- `Decodificador`: unidades de acesso -> imagens RGB.

Os parametros seguem os que o WinZapp mediu em chamadas reais (10 quadros por
segundo, no maximo 640x360, 400 kb/s, uma thread so: mais threads seguram uns
dez quadros e dao um segundo de atraso).
"""
import logging
import threading
import time
from fractions import Fraction

log = logging.getLogger("aurora_social.video")

FPS = 10
QUADRO_MS = 1000 // FPS
LARGURA_MAX, ALTURA_MAX = 640, 360
BITS_POR_SEGUNDO = 400_000
TIPO_DELIMITADOR = 9             # NAL "access unit delimiter"
INICIO = b"\x00\x00\x01"


# ---------------------------------------------------------------- Annex-B
def _nals(dados):
    """[(inicio do codigo de inicio, inicio do cabecalho do NAL)]."""
    achados, i = [], dados.find(INICIO)
    while i >= 0 and i + 3 < len(dados):
        codigo = i - 1 if i > 0 and dados[i - 1] == 0 else i
        achados.append((codigo, i + 3))
        i = dados.find(INICIO, i + 3)
    return achados


def sem_delimitadores(unidade):
    """A unidade de acesso sem os NAL delimitadores (tipo 9)."""
    nals = _nals(unidade)
    if not nals:
        return unidade
    partes = []
    for n, (codigo, cabecalho) in enumerate(nals):
        fim = nals[n + 1][0] if n + 1 < len(nals) else len(unidade)
        if unidade[cabecalho] & 0x1F != TIPO_DELIMITADOR:
            partes.append(unidade[codigo:fim])
    return b"".join(partes)


def tem_quadro_chave(unidade):
    """True se a unidade traz um quadro IDR (NAL tipo 5)."""
    return any(unidade[cabecalho] & 0x1F == 5
               for _codigo, cabecalho in _nals(unidade))


def tamanho_cabivel(largura, altura, max_l=LARGURA_MAX, max_a=ALTURA_MAX):
    """(largura, altura) pares que cabem em max_l x max_a mantendo a
    proporcao (o H.264 em 4:2:0 pede medidas pares)."""
    if largura <= 0 or altura <= 0:
        return max_l, max_a
    escala = min(max_l / largura, max_a / altura, 1.0)
    return (max(2, int(largura * escala) // 2 * 2),
            max(2, int(altura * escala) // 2 * 2))


def disponivel():
    """True se o PyAV tem o codificador libx264 e o decodificador H.264."""
    try:
        import av
        av.codec.Codec("libx264", "w")
        av.codec.Codec("h264", "r")
        return True
    except Exception:
        return False


# ----------------------------------------------------------------- camera
def listar_cameras():
    """Nomes das cameras do Windows (DirectShow), na ordem em que o Windows
    as lista. O PyAV so as conta pelo registro do ffmpeg, entao o nome vem
    dali."""
    try:
        import re
        import av
        with av.logging.Capture() as registro:
            av.logging.set_level(av.logging.INFO)
            try:
                av.open("video=dummy", format="dshow",
                        options={"list_devices": "true"})
            except Exception:
                pass            # o ffmpeg sempre "falha" ao listar
        texto = "".join(m[2] for m in registro if len(m) > 2)
        nomes = []
        # cada dispositivo: "Nome" (video) ou "Nome" (audio)
        for achado in re.finditer(r'"([^"\n]+)"\s*\((video|audio)\)', texto):
            if achado.group(2) == "video" and achado.group(1) not in nomes:
                nomes.append(achado.group(1))
        return nomes
    except Exception:
        log.exception("erro ao listar as câmeras")
        return []


class Camera:
    """Le a camera numa thread e chama `ao_quadro(av.VideoFrame)` ate 10
    vezes por segundo."""

    def __init__(self, nome, ao_quadro):
        self.nome, self.ao_quadro = nome, ao_quadro
        self._parar = threading.Event()
        self._thread = None
        self.erro = ""

    def iniciar(self):
        self._thread = threading.Thread(target=self._ler, daemon=True,
                                        name="camera")
        self._thread.start()

    def parar(self):
        self._parar.set()

    def _abrir(self):
        import av
        return av.open("video=%s" % self.nome, format="dshow",
                       options={"rtbufsize": "20M"})

    def _ler(self):
        recipiente = None
        try:
            recipiente = self._abrir()
            ultimo = 0.0
            for quadro in recipiente.decode(video=0):
                if self._parar.is_set():
                    break
                agora = time.monotonic()
                if agora - ultimo < QUADRO_MS / 1000.0 * 0.9:
                    continue          # a camera entrega mais que 10 por s
                ultimo = agora
                self.ao_quadro(quadro)
        except Exception as e:
            self.erro = "%s: %s" % (type(e).__name__, e)
            if not self._parar.is_set():
                log.warning("a câmera parou: %s", self.erro)
        finally:
            if recipiente is not None:
                try:
                    recipiente.close()
                except Exception:
                    pass


# ------------------------------------------------------------------ tela
def listar_telas():
    """[(nome, (x, y, largura, altura))] das telas do Windows: cada uma e,
    havendo mais de uma, tambem todas juntas. Vazio se nao deu para listar."""
    import sys
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes
    telas = []

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]
    try:
        usuario = ctypes.windll.user32
        retorno = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
            ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def ver(monitor, _dc, _ret, _dados):
            info = Info()
            info.cbSize = ctypes.sizeof(Info)
            if usuario.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcMonitor
                telas.append((bool(info.dwFlags & 1), r.left, r.top,
                              r.right - r.left, r.bottom - r.top))
            return True
        usuario.EnumDisplayMonitors(None, None, retorno(ver), 0)
        if len(telas) > 1:
            v = [usuario.GetSystemMetrics(i) for i in (76, 77, 78, 79)]
    except Exception:
        log.exception("erro ao listar as telas")
        return []
    telas.sort(key=lambda t: (not t[0], t[1], t[2]))     # a principal antes
    saida = []
    for n, (principal, x, y, l, a) in enumerate(telas, 1):
        nome = "Tela %d%s, %d por %d" % (
            n, " (principal)" if principal else "", l, a)
        saida.append((nome, (x, y, l, a)))
    if len(telas) > 1:
        saida.append(("Todas as telas, %d por %d" % (v[2], v[3]),
                      (v[0], v[1], v[2], v[3])))
    return saida


class Tela(Camera):
    """Captura uma tela (GDI do Windows) como se fosse uma camera: chama
    `ao_quadro(av.VideoFrame)` ate 10 vezes por segundo. `retangulo` e
    (x, y, largura, altura)."""

    def __init__(self, retangulo, ao_quadro, nome="Tela"):
        super().__init__(nome, ao_quadro)
        self.retangulo = tuple(retangulo)

    def _abrir(self):
        import av
        x, y, largura, altura = self.retangulo
        return av.open("desktop", format="gdigrab", options={
            "framerate": str(FPS), "draw_mouse": "1",
            "offset_x": str(x), "offset_y": str(y),
            "video_size": "%dx%d" % (largura, altura)})


# ------------------------------------------------------------ codificador
class Codificador:
    """Quadros da camera -> unidades de acesso H.264. O tamanho vem do
    primeiro quadro (cabivel em 640x360) e vale ate o fim."""

    def __init__(self):
        self._ctx = None
        self._pts = 0
        self._tamanho = None
        self._quer_chave = True
        self._trava = threading.Lock()

    def pedir_quadro_chave(self):
        self._quer_chave = True

    def _abrir(self, largura, altura):
        import av
        ctx = av.CodecContext.create("libx264", "w")
        ctx.width, ctx.height = largura, altura
        ctx.pix_fmt = "yuv420p"
        ctx.time_base = Fraction(1, FPS)
        ctx.framerate = Fraction(FPS, 1)
        ctx.bit_rate = BITS_POR_SEGUNDO
        ctx.gop_size = FPS
        ctx.max_b_frames = 0
        ctx.options = {"preset": "ultrafast", "tune": "zerolatency",
                       "profile": "baseline",
                       "x264-params": "aud=1:repeat-headers=1:threads=1"}
        ctx.open()
        self._ctx, self._tamanho = ctx, (largura, altura)

    def codificar(self, quadro):
        """Uma lista de unidades de acesso (em geral uma) para o quadro."""
        import av
        with self._trava:
            if self._ctx is None:
                self._abrir(*tamanho_cabivel(quadro.width, quadro.height))
            l, a = self._tamanho
            saida = quadro.reformat(width=l, height=a, format="yuv420p")
            saida.pts = self._pts
            saida.time_base = Fraction(1, FPS)
            self._pts += 1
            if self._quer_chave:
                saida.pict_type = av.video.frame.PictureType.I
                self._quer_chave = False
            return [sem_delimitadores(bytes(p))
                    for p in self._ctx.encode(saida)]

    def fechar(self):
        with self._trava:
            self._ctx = None


# ----------------------------------------------------------- decodificador
class Decodificador:
    """Unidades de acesso H.264 -> imagens RGB (largura, altura, bytes)."""

    def __init__(self):
        import av
        self._ctx = av.CodecContext.create("h264", "r")
        self.quadros = 0

    def decodificar(self, unidade):
        import av
        achados = []
        try:
            for quadro in self._ctx.decode(av.Packet(unidade)):
                rgb = quadro.to_ndarray(format="rgb24")
                alt, larg = rgb.shape[0], rgb.shape[1]
                achados.append((larg, alt, rgb.tobytes()))
                self.quadros += 1
        except Exception as e:
            log.debug("quadro de vídeo ignorado (%s)", e)
        return achados


# ---------------------------------------------------- quadros brutos (Telegram)
def formato_do_quadro(dados, largura, altura):
    """"bgra", "i420" ou None, pelo tamanho dos dados. O motor do Telegram
    entrega quadros brutos sem dizer o formato."""
    if largura <= 0 or altura <= 0:
        return None
    n = len(dados)
    if n == largura * altura * 4:
        return "bgra"
    if n == largura * altura * 3 // 2 and largura % 2 == 0 and altura % 2 == 0:
        return "i420"
    if n == largura * altura * 3:
        return "rgb"
    return None


def quadro_para_rgb(dados, largura, altura):
    """Os bytes RGB (largura x altura x 3) de um quadro bruto, ou None se o
    formato nao for reconhecido."""
    formato = formato_do_quadro(dados, largura, altura)
    if formato is None:
        return None
    import numpy as np
    bruto = np.frombuffer(dados, dtype=np.uint8)
    if formato == "rgb":
        return bytes(dados)
    if formato == "bgra":
        return bruto.reshape(altura, largura, 4)[:, :, [2, 1, 0]].tobytes()
    try:
        import cv2
    except ImportError:
        return None
    yuv = bruto.reshape(altura * 3 // 2, largura)
    return cv2.cvtColor(yuv, cv2.COLOR_YUV2RGB_I420).tobytes()


def girar_rgb(rgb, largura, altura, graus):
    """(rgb, largura, altura) girado em sentido horario por `graus` (0, 90,
    180 ou 270); qualquer outro valor deixa como esta."""
    if graus not in (90, 180, 270):
        return rgb, largura, altura
    import numpy as np
    imagem = np.frombuffer(rgb, dtype=np.uint8).reshape(altura, largura, 3)
    girada = np.rot90(imagem, k=-(graus // 90))
    nova_altura, nova_largura = girada.shape[0], girada.shape[1]
    return np.ascontiguousarray(girada).tobytes(), nova_largura, nova_altura


# ------------------------------------------- varios participantes (grupo)
class Mosaico:
    """Junta o ultimo quadro de cada participante de uma chamada em grupo ou
    por link numa imagem so, em grade. Com um participante, devolve o quadro
    dele como veio. Quem fica mais de `validade_s` sem mandar quadro sai da
    grade (camera desligada ou saiu da chamada).

    `atualizar` devolve (largura, altura, rgb), ou None se ainda nao passou
    `intervalo_s` desde a ultima imagem montada (evita montar uma imagem a
    cada quadro de cada participante)."""

    CELULA = (320, 180)

    def __init__(self, validade_s=4.0, intervalo_s=0.08, agora=time.monotonic):
        self.validade_s = validade_s
        self.intervalo_s = intervalo_s
        self._agora = agora
        self._quadros = {}          # quem -> (largura, altura, rgb, quando)
        self._ordem = []            # quem, na ordem em que apareceu
        self._ultima = -1e9

    def participantes(self):
        return list(self._ordem)

    def remover(self, quem):
        self._quadros.pop(quem, None)
        if quem in self._ordem:
            self._ordem.remove(quem)

    def atualizar(self, quem, largura, altura, rgb):
        agora = self._agora()
        if quem not in self._quadros:
            self._ordem.append(quem)
        self._quadros[quem] = (largura, altura, rgb, agora)
        for q in [q for q, d in self._quadros.items()
                  if agora - d[3] > self.validade_s]:
            self.remover(q)
        if agora - self._ultima < self.intervalo_s:
            return None
        self._ultima = agora
        return self.montar()

    def montar(self):
        quadros = [self._quadros[q] for q in self._ordem
                   if q in self._quadros]
        if not quadros:
            return None
        if len(quadros) == 1:
            larg, alt, rgb, _ = quadros[0]
            return larg, alt, rgb
        import math

        try:
            import cv2
        except ImportError:
            larg, alt, rgb, _ = quadros[0]
            return larg, alt, rgb
        import numpy as np
        colunas = math.ceil(math.sqrt(len(quadros)))
        linhas = math.ceil(len(quadros) / colunas)
        cl, ca = self.CELULA
        tela = np.zeros((linhas * ca, colunas * cl, 3), dtype=np.uint8)
        for i, (larg, alt, rgb, _) in enumerate(quadros):
            try:
                img = np.frombuffer(rgb, dtype=np.uint8).reshape(
                    alt, larg, 3)
                escala = min(cl / larg, ca / alt)
                nl, na = max(1, int(larg * escala)), max(1, int(alt * escala))
                img = cv2.resize(img, (nl, na), interpolation=cv2.INTER_AREA)
            except Exception:
                log.debug("quadro de participante ignorado no mosaico",
                          exc_info=True)
                continue
            y0 = (i // colunas) * ca + (ca - na) // 2
            x0 = (i % colunas) * cl + (cl - nl) // 2
            tela[y0:y0 + na, x0:x0 + nl] = img
        return colunas * cl, linhas * ca, tela.tobytes()
