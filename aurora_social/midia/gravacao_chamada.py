# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Gravar uma chamada de voz: a sua voz de um lado e a da outra pessoa do
outro.

Os quadros de audio da chamada (PCM 16 bits, 16 kHz, mono) ja passam pelo
programa nos dois sentidos; aqui eles so sao copiados para um WAV no disco,
sem ficar nada na memoria alem de alguns quadros. O ritmo vem do microfone
(um quadro seu a cada 60 ms): a cada quadro seu, entra o quadro mais antigo
que chegou da outra pessoa, ou silencio se ainda nao chegou nenhum.

Ao parar, o WAV vira M4A (AAC) ou fica como WAV, em estereo (voce a esquerda e
a outra pessoa a direita) ou em mono (as duas vozes juntas).
"""
import logging
import os
import re
import threading
import time
from collections import deque

log = logging.getLogger("aurora_social.gravacao_chamada")

TAXA = 16000
FORMATOS = (("m4a", "M4A (compacto)"), ("wav", "WAV (sem compressão)"))
FORMATO_PADRAO = "m4a"
CANAIS = (("estereo", "Estéreo: você à esquerda e a outra pessoa à direita"),
          ("mono", "Mono: as duas vozes juntas"))
CANAIS_PADRAO = "estereo"
# quadros da outra pessoa que esperam o seu proximo quadro (1,2 s no maximo):
# se passar disso, o mais antigo e descartado e as vozes nao se afastam
MAXIMO_ESPERANDO = 20
KBPS_ESTEREO, KBPS_MONO = 64, 48
_PROIBIDOS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def formato_valido(valor):
    return valor if valor in dict(FORMATOS) else FORMATO_PADRAO


def canais_validos(valor):
    return valor if valor in dict(CANAIS) else CANAIS_PADRAO


def nome_do_arquivo(nome, quando=None):
    """"Chamada com Fulano, 04-12-2026 14-30" (sem extensao)."""
    quando = quando or time.localtime()
    limpo = _PROIBIDOS.sub(" ", nome or "").strip(" .") or "contato"
    return "Chamada com %s, %s" % (
        limpo[:60].strip(), time.strftime("%d-%m-%Y %H-%M", quando))


def caminho_livre(pasta, base, extensao):
    """Pasta + base + extensao, com " (2)", " (3)"... se ja existir."""
    candidato = os.path.join(pasta, base + extensao)
    n = 1
    while os.path.exists(candidato):
        n += 1
        candidato = os.path.join(pasta, "%s (%d)%s" % (base, n, extensao))
    return candidato


class GravadorDeChamada:
    def __init__(self, pasta, base, estereo=True, formato=FORMATO_PADRAO):
        self.pasta = pasta
        self.base = base
        self.estereo = bool(estereo)
        self.formato = formato_valido(formato)
        self._lock = threading.Lock()
        self._outro = deque()
        self._arquivo = None
        self._temporario = ""
        self._quadros = 0
        self.inicio = 0.0

    @property
    def gravando(self):
        return self._arquivo is not None

    def iniciar(self):
        import soundfile as sf
        os.makedirs(self.pasta, exist_ok=True)
        self._temporario = caminho_livre(self.pasta, self.base + " (gravando)",
                                         ".wav")
        self._arquivo = sf.SoundFile(
            self._temporario, "w", samplerate=TAXA,
            channels=2 if self.estereo else 1, format="WAV",
            subtype="PCM_16")
        self.inicio = time.monotonic()

    def outro(self, quadro):
        """Um quadro da outra pessoa (bytes PCM 16 bits mono)."""
        if not quadro:
            return
        with self._lock:
            self._outro.append(quadro)
            while len(self._outro) > MAXIMO_ESPERANDO:
                self._outro.popleft()

    def meu(self, quadro):
        """Um quadro seu: grava o par (o seu e o da outra pessoa)."""
        import numpy as np
        with self._lock:
            arquivo = self._arquivo
            if arquivo is None or not quadro:
                return
            meu = np.frombuffer(quadro, dtype="<i2")
            ele = np.frombuffer(self._outro.popleft(), dtype="<i2") \
                if self._outro else np.zeros(len(meu), dtype="<i2")
            if len(ele) != len(meu):
                tamanho = len(meu)
                ele = np.pad(ele[:tamanho], (0, max(0, tamanho - len(ele))))
            if self.estereo:
                par = np.stack([meu, ele], axis=1)
            else:
                par = np.clip(meu.astype("int32") + ele, -32768,
                              32767).astype("int16")
            arquivo.write(par)
            self._quadros += 1

    def segundos(self):
        return time.monotonic() - self.inicio if self.inicio else 0.0

    def parar(self):
        """Fecha o WAV e devolve o caminho do arquivo final, ou "" se nada
        foi gravado. Em M4A, a conversao leva alguns segundos numa chamada
        longa: quem chama roda isto fora da janela."""
        with self._lock:
            arquivo, self._arquivo = self._arquivo, None
        if arquivo is None:
            return ""
        arquivo.close()
        temporario = self._temporario
        if not self._quadros:
            self._apagar(temporario)
            return ""
        if self.formato == "wav":
            final = caminho_livre(self.pasta, self.base, ".wav")
            os.replace(temporario, final)
            return final
        final = caminho_livre(self.pasta, self.base, ".m4a")
        try:
            from aurora_social.midia import gravador
            gravador.converter_m4a(
                temporario, final,
                KBPS_ESTEREO if self.estereo else KBPS_MONO)
        except Exception:
            log.exception("não consegui converter a gravação da chamada; "
                          "fica em WAV")
            self._apagar(final)
            final = caminho_livre(self.pasta, self.base, ".wav")
            os.replace(temporario, final)
            return final
        self._apagar(temporario)
        return final

    @staticmethod
    def _apagar(caminho):
        try:
            os.remove(caminho)
        except OSError:
            pass
