# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Gravacao de nota de voz: do microfone, do som interno do computador ou dos
dois juntos.

O som interno e capturado por "loopback" do WASAPI: o que a placa de som
toca (o navegador, um video, a fala do leitor de tela). O microfone usa a
sounddevice, validada nos experimentos; o loopback usa a soundcard, porque a
sounddevice do Windows nao tem essa captura.

A gravacao vai direto para um WAV temporario (nada fica na memoria, entao
nao ha limite pratico de duracao) e, ao parar, vira Ogg/Opus de 48 kHz: o
formato de nota de voz dos dois servicos. Mono por padrao; o microfone e o
som do computador podem ser gravados em estereo (opcoes da pessoa), com a
taxa em kbps escolhida e um ganho de volume. Quem usa o Gravador so conhece
`iniciar`, `parar` e `cancelar`.
"""
import logging
import math
import os
import threading
import time
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("aurora_social.gravador")

TAXA = 48000                 # taxa do Opus: a unica que o cabecalho Ogg usa
BLOCO_S = 0.1                # leitura da fonte em blocos de 100 ms
PICO_MINIMO_DB = -50.0       # abaixo disso a gravacao saiu muda
ESPERA_ABERTURA_S = 8.0

MICROFONE = "microfone"
SOM_INTERNO = "som_interno"
SOM_E_MICROFONE = "som_e_microfone"     # o som interno somado ao microfone


class ErroGravacao(Exception):
    """Falha esperada; o texto e dito a pessoa."""


@dataclass
class Gravacao:
    caminho: str            # Ogg/Opus (mono) ou M4A/AAC (estereo), pronto
    segundos: float
    pico_db: float
    # Estereo: M4A (AAC-LC, 48 kHz, moov no comeco). O iPhone nao toca
    # mensagem de voz estereo em Opus, mas toca em AAC, com o controle de
    # velocidade (o mesmo que o WinZapp faz). O Telegram so trata como
    # mensagem de voz o Opus: la o estereo vai como audio comum.
    estereo: bool = False

    def como_voz_em(self, servico):
        return not self.estereo or servico == "whatsapp"

    @property
    def silenciosa(self):
        return self.pico_db < PICO_MINIMO_DB


def para_dbfs(valor):
    return 20 * math.log10(max(float(valor), 1e-6))


# ------------------------------------------------------------------ fontes
class FonteMicrofone:
    """O microfone escolhido (ou o padrao do Windows), em mono ou, se pedido
    e o microfone tiver dois canais, em estereo."""

    origem = MICROFONE

    def __init__(self, estereo=False):
        try:
            import sounddevice as sd
        except Exception as e:      # biblioteca ou driver ausentes
            raise ErroGravacao("Não consegui carregar o sistema de áudio "
                               "(%s)." % type(e).__name__)
        from aurora_social.midia import dispositivos
        dispositivo = dispositivos.indice_do_microfone()   # None = padrao
        try:
            info = sd.query_devices(dispositivo) if dispositivo is not None \
                else sd.query_devices(kind="input")
        except Exception:
            raise ErroGravacao(
                "Não encontrei nenhum microfone. Conecte um microfone ou "
                "ative um nas configurações de som do Windows.")
        # Prova as taxas comuns (comeca pela do dispositivo) e cai para
        # mono se o estereo nao abrir: o Fuxi-H3 so aceita 48000/1 e o
        # check com 2 canais falhava antes de qualquer tentativa util.
        padrao = int(info.get("default_samplerate") or TAXA)
        candidatas = []
        for taxa_c in (padrao, TAXA, 44100, 22050, 16000):
            if taxa_c not in candidatas:
                candidatas.append(taxa_c)
        max_canais = int(info.get("max_input_channels", 1) or 1)
        ordem_canais = ((2, 1) if (estereo and max_canais >= 2) else (1, 2))
        ordem_canais = tuple(c for c in dict.fromkeys(ordem_canais)
                               if c <= max_canais) or (1,)
        taxa = None
        canais = ordem_canais[0]
        for tentados in ordem_canais:
            for candidata in candidatas:
                try:
                    sd.check_input_settings(device=dispositivo,
                                            samplerate=candidata,
                                            channels=tentados)
                    taxa, canais = candidata, tentados
                    break
                except Exception:
                    continue
            if taxa is not None:
                break
        # O estado do node muda com o tempo (USB reconectado vira
        # mono-fallback, o padrao troca de card): se o dispositivo escolhido
        # nao abrir em nenhuma combinacao, cai para o INPUT PADRAO do
        # PipeWire — a captura nao morre por um device zumbi.
        if taxa is None and dispositivo is not None:
            log.info("o microfone escolhido não abriu em nenhuma taxa/canal: "
                     "cai para o input padrão do sistema")
            dispositivo = None
            info = sd.query_devices(kind="input")
            padrao = int(info.get("default_samplerate") or TAXA)
            for candidata in (padrao, TAXA, 44100, 22050, 16000):
                if candidata not in candidatas:
                    candidatas.append(candidata)
            for candidata in candidatas:
                for tentados in (1, 2):
                    try:
                        sd.check_input_settings(device=dispositivo,
                                                samplerate=candidata,
                                                channels=tentados)
                        taxa, canais = candidata, tentados
                        break
                    except Exception:
                        continue
                if taxa is not None:
                    break
        if estereo and canais == 1:
            log.info("o microfone só grava em um canal: gravação em mono")
        self.canais = canais
        if taxa is None:
            raise ErroGravacao("O microfone não aceitou nenhuma taxa de "
                               "gravação conhecida.")
        self.nome = info["name"]
        self.taxa = taxa
        self._bloco = max(256, int(taxa * BLOCO_S))
        try:
            self._fluxo = sd.InputStream(samplerate=taxa, channels=canais,
                                         dtype="float32", device=dispositivo,
                                         blocksize=self._bloco)
            self._fluxo.start()
        except Exception as e:
            raise ErroGravacao(
                "Não consegui abrir o microfone (%s). Veja, nas "
                "configurações do Windows, em Privacidade e segurança, "
                "Microfone, se os aplicativos de área de trabalho podem "
                "usá-lo." % type(e).__name__)

    def ler(self):
        dados, _ = self._fluxo.read(self._bloco)
        dados = dados.reshape(len(dados), -1)
        return dados[:, :2] if self.canais == 2 else dados[:, 0]

    def fechar(self):
        try:
            self._fluxo.stop()
            self._fluxo.close()
        except Exception:
            pass


class FonteSomInterno:
    """O que toca na saida de som escolhida, ou na padrao (loopback do
    WASAPI), em mono ou, se pedido, em estereo."""

    origem = SOM_INTERNO

    def __init__(self, estereo=False):
        import sys
        if sys.platform.startswith("linux"):
            self._init_linux(estereo)
            return
        try:
            import soundcard as sc
        except Exception as e:
            raise ErroGravacao("Não consegui carregar a captura do som do "
                               "computador (%s)." % type(e).__name__)
        try:
            saida = sc.default_speaker()
            from aurora_social.midia import dispositivos
            escolhida = dispositivos.saida()
            if escolhida:
                for alto_falante in sc.all_speakers():
                    if dispositivos.parecem_o_mesmo(escolhida,
                                                    alto_falante.name):
                        saida = alto_falante
                        break
            captura = sc.get_microphone(id=str(saida.name),
                                        include_loopback=True)
        except Exception:
            raise ErroGravacao(
                "Não encontrei uma saída de som para capturar. Confira se "
                "há alto-falantes ou fones ativos nas configurações de som "
                "do Windows.")
        self.nome = saida.name
        self.taxa = TAXA
        self.canais = 2 if estereo else 1
        self._bloco = int(TAXA * BLOCO_S)
        # A abertura falhou em alguns computadores (RuntimeError, sem o motivo
        # no log). Tenta o formato de sempre e, se falhar, outras combinacoes
        # de canais e de tamanho de bloco, guardando o erro de cada uma. A
        # taxa fica em 48 kHz: o resto da gravacao conta com ela.
        canais_da_saida = getattr(captura, "channels", None)
        tentativas = [(2, self._bloco), (2, None), (canais_da_saida, None),
                      (1, None)]
        vistas, ultimo = [], None
        for canais, bloco in tentativas:
            if not canais or (canais, bloco) in vistas:
                continue
            vistas.append((canais, bloco))
            try:
                self._gravador = captura.recorder(
                    samplerate=TAXA, channels=canais, blocksize=bloco)
                self._gravador.__enter__()
                if len(vistas) > 1:
                    log.info("captura do som do computador aberta com %d "
                             "canais e bloco %s em %r", canais, bloco,
                             saida.name)
                return
            except Exception as e:
                ultimo = e
                log.warning("captura do som do computador em %r falhou "
                            "(%d canais, bloco %s): %s: %s", saida.name,
                            canais, bloco, type(e).__name__, e)
        raise ErroGravacao("Não consegui capturar o som do computador "
                           "(%s)." % type(ultimo).__name__)

    def _init_linux(self, estereo=False):
        """Som do computador no Linux: o monitor do sink padrão (loopback do
        PipeWire/PulseAudio), via sounddevice."""
        try:
            import sounddevice as sd
        except Exception as e:
            raise ErroGravacao("Não consegui carregar o sistema de áudio "
                               "(%s); instale libportaudio2."
                               % type(e).__name__)
        from aurora_social.midia import dispositivos
        escolhida = dispositivos.saida()
        try:
            devs = sd.query_devices()
        except Exception:
            raise ErroGravacao(
                "Não encontrei uma saída de som para capturar. Confira se "
                "há alto-falantes ou fones ativos nas configurações de som.")
        candidatos = [d for d in devs
                      if int(d.get("max_input_channels") or 0) > 0
                      and ".monitor" in (d.get("name") or "").lower()]
        if not candidatos:
            raise ErroGravacao(
                "Não encontrei um monitor de áudio (loopback) para capturar "
                "o som do computador. No PipeWire, o monitor aparece como "
                "fonte .monitor da saída padrão.")
        alvo = None
        # 1) Sink padrao do PipeWire (Default Sink -> seu .monitor):
        #    e o que a pessoa ouve agora (fone USB incluso).
        try:
            idx_sink = dispositivos.indice_da_saida()
            nome_sink = (devs[idx_sink]["name"]
                         if idx_sink is not None and idx_sink < len(devs)
                         else "")
        except Exception:
            nome_sink = ""
        if nome_sink and nome_sink != "Default Sink":
            for d in candidatos:
                if dispositivos.parecem_o_mesmo(nome_sink, d["name"]) or \
                        nome_sink in d["name"]:
                    alvo = d
                    break
        if alvo is None and nome_sink == "Default Sink":
            # Default Sink e o padrao do PipeWire ESTE momento (fone USB):
            # o monitor dele e o .monitor cujo nome comeca com a saida
            # USB/PCI do sink padrao, nao o primeiro da lista.
            try:
                import subprocess as _sp
                saida_padrao = _sp.run(
                    ["wpctl", "get-volume", "@DEFAULT_SINK@"],
                    capture_output=True, text=True, timeout=5).stdout
            except Exception:
                saida_padrao = ""
            # wpctl so da volume; o nome vem do pactl/wpctl inspect:
            alvo = None
            try:
                import subprocess as _sp
                insp = _sp.run(
                    ["wpctl", "inspect", "@DEFAULT_SINK@"],
                    capture_output=True, text=True, timeout=5).stdout
                trecho = ""
                for linha in insp.splitlines():
                    if "node.name" in linha:
                        trecho = linha.split("=", 1)[-1].strip().strip('"')
                        break
                if trecho:
                    for d in candidatos:
                        if trecho in d["name"] or d["name"].startswith(trecho):
                            alvo = d
                            break
            except Exception:
                pass
            if alvo is None:
                for d in candidatos:
                    if "usb" in d["name"].lower():
                        alvo = d
                        break
        # 2) Saida escolhida a mao, se casar com um monitor.
        if alvo is None and escolhida:
            for d in candidatos:
                if dispositivos.parecem_o_mesmo(escolhida, d["name"]):
                    alvo = d
                    break
        # 3) Default device do PortAudio (so se for monitor) ou 1o monitor.
        if alvo is None:
            padrao = sd.default.device[0] if sd.default.device else None
            if padrao is not None and padrao < len(devs) and \
                    ".monitor" in (devs[padrao].get("name") or "").lower():
                alvo = devs[padrao]
            else:
                alvo = candidatos[0]
        log.info("monitor do som do computador: %s (saida escolhida=%r, "
                 "sink padrao=%r)", alvo["name"], escolhida, nome_sink)
        self.nome = alvo["name"]
        self.taxa = TAXA
        self.canais = 2 if estereo else 1
        self._bloco = int(TAXA * BLOCO_S)
        indice = devs.index(alvo)
        try:
            self._gravador = sd.InputStream(
                samplerate=TAXA, channels=self.canais, dtype="float32",
                device=indice, blocksize=self._bloco)
            self._gravador.start()
        except Exception as e:
            raise ErroGravacao(
                "Não consegui capturar o som do computador (%s)."
                % type(e).__name__)

    def ler(self):
        if isinstance(getattr(self, "_gravador", None), object) and \
                hasattr(self._gravador, "read") and \
                type(self._gravador).__name__ == "InputStream":
            dados, _overflow = self._gravador.read(self._bloco)
            dados = np.asarray(dados, dtype="float32").reshape(len(dados), -1)
            if self.canais == 2:
                if dados.shape[1] == 1:
                    return estereo_de(dados[:, 0])
                return dados[:, :2]
            return dados.mean(axis=1).astype("float32") if dados.size \
                else dados[:, 0]
        dados = self._gravador.record(numframes=self._bloco)
        dados = dados.reshape(len(dados), -1).astype("float32")
        if self.canais == 2:
            if dados.shape[1] == 1:
                return estereo_de(dados[:, 0])
            return dados[:, :2]
        return dados.mean(axis=1).astype("float32")

    def fechar(self):
        try:
            if hasattr(self._gravador, "stop") and \
                    type(self._gravador).__name__ == "InputStream":
                self._gravador.stop()
                self._gravador.close()
            else:
                self._gravador.__exit__(None, None, None)
        except Exception:
            pass


def estereo_de(mono):
    """Bloco mono -> estereo com o mesmo som nos dois canais."""
    import numpy as np
    return np.stack([mono, mono], axis=1).astype("float32")


def misturar(som, mic, taxa_mic=TAXA):
    """Soma o bloco do microfone ao do som interno (float32). O som pode ser
    estereo: o microfone (em estereo, vira mono antes) entra igual nos dois
    canais.
    O microfone pode ter outra taxa ou um tamanho de bloco diferente: ele e
    reamostrado, por interpolacao linear, para o tamanho do bloco do som. O
    resultado e limitado a -1..1 para a soma nao estourar."""
    import numpy as np
    som = np.asarray(som, dtype="float32")
    mic = np.asarray(mic, dtype="float32")
    if len(mic) == 0:
        return som
    if mic.ndim == 2:
        mic = mic.mean(axis=1)
    if len(mic) != len(som):
        mic = np.interp(np.linspace(0, len(mic) - 1, len(som)),
                        np.arange(len(mic)), mic).astype("float32")
    if som.ndim == 2:
        mic = mic[:, None]
    return np.clip(som + mic, -1.0, 1.0).astype("float32")


class FonteMista:
    """O som interno somado ao microfone, em mono. O microfone liga e desliga
    com a gravacao em andamento (`microfone_ligado`); desligado, ele segue
    aberto e e lido e descartado, para o fluxo nao acumular e poder voltar
    na hora. Sem microfone no computador, grava so o som interno e avisa em
    `aviso`."""

    origem = SOM_E_MICROFONE

    def __init__(self, estereo=False, mic_estereo=False):
        self._som = FonteSomInterno(estereo)
        self.nome = self._som.nome
        self.taxa = TAXA
        self.canais = self._som.canais
        self.microfone_ligado = True
        self.aviso = ""
        self._mic = None
        try:
            self._mic = FonteMicrofone(mic_estereo)
        except ErroGravacao as e:
            log.warning("gravacao do som sem microfone: %s", e)
            self.aviso = str(e)
            self.microfone_ligado = False

    @property
    def microfone_disponivel(self):
        return self._mic is not None

    def ler(self):
        # Microfone PRIMEIRO: ele e a fonte bloqueante curta; o monitor
        # (loopback) entrega blocos grandes e, se lido antes, atrasa a
        # mistura e pode estourar o buffer do mic (overflow). Ler o mic
        # primeiro mantem os dois em passo.
        if self._mic is not None and self.microfone_ligado:
            mic = self._mic.ler()
        else:
            mic = None
            if self._mic is not None:
                self._mic.ler()   # segue lendo e descartando (sem acumular)
        som = self._som.ler()
        if mic is None:
            return som
        return misturar(som, mic, self._mic.taxa)

    def fechar(self):
        for fonte in (self._som, self._mic):
            if fonte is not None:
                fonte.fechar()


FABRICAS = {MICROFONE: FonteMicrofone, SOM_INTERNO: FonteSomInterno,
            SOM_E_MICROFONE: FonteMista}


# --------------------------------------------------------------- gravador
_ativos = set()


def gravando_agora():
    """Ha alguma gravacao capturando som (pausada tambem conta)? A janela usa
    isto para nao falar nem tocar avisos de mensagens por cima da voz."""
    return bool(_ativos)


class Gravador:
    """Uma gravacao. `fabrica_fonte()` abre a fonte (dentro da thread da
    gravacao: o COM e o PortAudio gostam de ficar numa thread so)."""

    def __init__(self, pasta, origem=MICROFONE, fabrica_fonte=None,
                 maximo_segundos=0, microfone_ligado=True,
                 estereo_microfone=False, estereo_som=False, kbps=None,
                 ganho=1.0):
        """`estereo_microfone`, `estereo_som`: gravar a fonte em dois canais
        (o som com microfone segue o do som). `kbps`: taxa total do Opus
        (None = a padrao da biblioteca). `ganho`: multiplica o volume."""
        self.pasta = pasta
        self.origem = origem
        self._microfone_ligado = microfone_ligado
        self._fonte = None
        if fabrica_fonte is None:
            if origem == MICROFONE:
                def fabrica_fonte():
                    return FonteMicrofone(estereo_microfone)
            elif origem == SOM_INTERNO:
                def fabrica_fonte():
                    return FonteSomInterno(estereo_som)
            else:
                def fabrica_fonte():
                    return FonteMista(estereo_som, estereo_microfone)
        self._fabrica = fabrica_fonte
        self.kbps = kbps        # numero, ou (mono, estereo)
        self.ganho = float(ganho or 1.0)
        self._canais = 1
        self.maximo_segundos = maximo_segundos
        self._wav = None
        self._frames = 0
        self._taxa = TAXA
        self._pico = 0.0
        self._parar = threading.Event()
        self._pausa = threading.Event()
        self._cancelado = False
        self._pronto = threading.Event()
        self._erro = None
        self._thread = None
        self.nome_dispositivo = ""
        self.estourou_limite = False

    # ---------------------------------------------------------- consulta
    @property
    def canais(self):
        """1 ou 2: o que a fonte entregou (um microfone de um canal so
        grava mono mesmo com o estereo pedido)."""
        return self._canais

    @property
    def kbps_usados(self):
        """A taxa do Opus para os canais gravados (`kbps` pode ser um
        numero ou (mono, estereo))."""
        if isinstance(self.kbps, (tuple, list)):
            return self.kbps[1] if self._canais == 2 else self.kbps[0]
        return self.kbps

    @property
    def decorrido(self):
        return self._frames / float(self._taxa) if self._taxa else 0.0

    @property
    def pico_db(self):
        return para_dbfs(self._pico)

    @property
    def gravando(self):
        return self._thread is not None and self._thread.is_alive() and \
            not self._parar.is_set()

    @property
    def pausado(self):
        return self._pausa.is_set()

    @property
    def microfone_ligado(self):
        """So tem efeito na gravacao do som do computador com microfone."""
        return self._microfone_ligado

    @microfone_ligado.setter
    def microfone_ligado(self, ligado):
        self._microfone_ligado = bool(ligado)
        if self._fonte is not None and hasattr(self._fonte,
                                               "microfone_ligado"):
            self._fonte.microfone_ligado = bool(ligado) and getattr(
                self._fonte, "microfone_disponivel", True)

    @property
    def microfone_disponivel(self):
        """False quando a gravacao mista nao achou um microfone."""
        return getattr(self._fonte, "microfone_disponivel", True)

    @property
    def aviso(self):
        return getattr(self._fonte, "aviso", "")

    # ----------------------------------------------------------- controle
    def pausar(self):
        """Deixa de gravar sem fechar a captura; `continuar()` retoma e o
        trecho da pausa nao entra na gravacao."""
        self._pausa.set()

    def continuar(self):
        self._pausa.clear()

    def iniciar(self):
        """Comeca a gravar. Levanta ErroGravacao se a fonte nao abrir."""
        if self._thread is not None:
            raise RuntimeError("a gravação já foi iniciada")
        os.makedirs(self.pasta, exist_ok=True)
        self._wav = os.path.join(self.pasta, "gravando-%d.wav" %
                                 (time.time() * 1000))
        self._thread = threading.Thread(target=self._rodar, daemon=True,
                                        name="gravador")
        self._thread.start()
        if not self._pronto.wait(ESPERA_ABERTURA_S):
            self._parar.set()
            raise ErroGravacao("A captura de áudio demorou demais para "
                               "começar.")
        if self._erro is not None:
            self._thread.join(2)
            self._limpar()
            raise self._erro

    def parar(self):
        """Termina e devolve a Gravacao (Ogg/Opus pronto)."""
        self._terminar()
        if self._frames == 0:
            self._limpar()
            raise ErroGravacao("Nada foi gravado.")
        estereo = self._canais == 2
        destino = self._wav[:-4].replace("gravando-", "voz-") + (
            ".m4a" if estereo else ".ogg")
        try:
            if estereo:
                converter_m4a(self._wav, destino, self.kbps_usados)
            else:
                converter(self._wav, destino, self.kbps_usados)
        except Exception as e:
            log.exception("falha ao codificar a gravação")
            raise ErroGravacao("Não consegui salvar a gravação (%s)." %
                               type(e).__name__)
        finally:
            self._limpar()
        return Gravacao(destino, self.decorrido, self.pico_db, estereo)

    def cancelar(self):
        self._cancelado = True
        self._terminar()
        self._limpar()

    # ------------------------------------------------------------ interno
    def _terminar(self):
        self._parar.set()
        if self._thread is not None:
            self._thread.join(5)

    def _limpar(self):
        if self._wav and os.path.exists(self._wav):
            try:
                os.remove(self._wav)
            except OSError:
                pass

    def _rodar(self):
        import soundfile as sf
        fonte = None
        try:
            try:
                fonte = self._fabrica()
            except ErroGravacao as e:
                self._erro = e
                return
            except Exception as e:
                log.exception("fonte de áudio falhou")
                self._erro = ErroGravacao(
                    "Não consegui abrir a captura de áudio (%s)." %
                    type(e).__name__)
                return
            finally:
                if self._erro is not None:
                    self._pronto.set()
            self._taxa = fonte.taxa
            self._canais = getattr(fonte, "canais", 1)
            self._fonte = fonte
            self.microfone_ligado = self._microfone_ligado
            self.nome_dispositivo = getattr(fonte, "nome", "")
            log.info("gravando (%s) em %s a %d Hz, %s, volume %d%%%s",
                     self.origem, self.nome_dispositivo, self._taxa,
                     "estéreo" if self._canais == 2 else "mono",
                     round(self.ganho * 100),
                     ", %d kbps" % self.kbps_usados if self.kbps_usados
                     else "")
            with sf.SoundFile(self._wav, "w", samplerate=self._taxa,
                              channels=self._canais,
                              subtype="PCM_16") as arquivo:
                _ativos.add(self)
                self._pronto.set()
                while not self._parar.is_set():
                    bloco = fonte.ler()
                    if len(bloco) == 0 or self._pausa.is_set():
                        continue      # na pausa a captura segue aberta
                    if self.ganho != 1.0:
                        bloco = aplicar_ganho(bloco, self.ganho)
                    pico = float(abs(bloco).max())
                    if pico > self._pico:
                        self._pico = pico
                    arquivo.write(bloco)
                    self._frames += len(bloco)
                    if self.maximo_segundos and \
                            self.decorrido >= self.maximo_segundos:
                        self.estourou_limite = True
                        self._parar.set()
        except Exception as e:
            log.exception("erro durante a gravação")
            if not self._pronto.is_set():
                self._erro = ErroGravacao(
                    "A gravação falhou (%s)." % type(e).__name__)
                self._pronto.set()
        finally:
            _ativos.discard(self)
            if fonte is not None:
                fonte.fechar()
            self._pronto.set()


def converter_m4a(wav, destino, kbps=None):
    """WAV estereo -> M4A (AAC-LC, 48 kHz, dois canais, `moov` no comeco) para
    enviar como mensagem de voz: e o formato estereo que o iPhone toca como
    voz, com o controle de velocidade. O `moov` no comeco (faststart) deixa o
    iPhone comecar a tocar sem baixar tudo. Sem etiquetas nem capitulos."""
    import av
    import numpy as np
    import soundfile as sf
    with sf.SoundFile(wav) as entrada:
        saida = av.open(destino, "w", format="ipod",
                        options={"movflags": "+faststart"})
        try:
            fluxo = saida.add_stream("aac", rate=TAXA, layout="stereo")
            fluxo.bit_rate = int((kbps or 128) * 1000)
            fonte = entrada.samplerate
            for bloco in entrada.blocks(blocksize=fonte, dtype="float32"):
                if bloco.ndim == 1:
                    bloco = estereo_de(bloco)
                if fonte != TAXA:
                    n = int(round(len(bloco) * TAXA / float(fonte)))
                    xs = np.linspace(0, len(bloco) - 1, n)
                    bloco = np.stack([np.interp(xs, np.arange(len(bloco)),
                                                bloco[:, i])
                                      for i in range(2)], axis=1)
                quadro = av.AudioFrame.from_ndarray(
                    np.ascontiguousarray(bloco[:, :2].T.astype("float32")),
                    format="fltp", layout="stereo")
                quadro.sample_rate = TAXA
                for pacote in fluxo.encode(quadro):
                    saida.mux(pacote)
            for pacote in fluxo.encode(None):
                saida.mux(pacote)
        finally:
            saida.close()


def aplicar_ganho(bloco, ganho):
    """Volume da gravação: multiplica e limita a -1..1 (sem estourar).

    Com ganho > 1 o clip duro (np.clip) achata o pico em quadrado — é o
    "estourado" que se ouve. A cabeça (headroom) segura o teto em ~89%
    (-1 dBFS) e usa soft-clip tanh suave em vez de corte seco: o que passa
    do teto comprime em vez de achatar.
    """
    import numpy as np
    x = np.asarray(bloco, dtype="float32") * float(ganho)
    teto = 0.89
    # Soft-clip suave acima do teto: tanh comprime sem criar harmônica dura.
    excesso = np.abs(x) > teto
    if np.any(excesso):
        acima = np.abs(x[excesso]) - teto
        comprimido = teto + (1.0 - teto) * np.tanh(acima / (1.0 - teto))
        x[excesso] = np.sign(x[excesso]) * comprimido
    return np.clip(x, -1.0, 1.0).astype("float32")


def _mono(bloco):
    """Junta os canais de um bloco (estereo vira a media dos dois)."""
    return bloco if bloco.ndim == 1 else bloco.mean(axis=1)


KBPS_MINIMO, KBPS_MAXIMO = 32, 256


def nivel_de_compressao(kbps, canais):
    """O nivel do libsndfile (0 a 1) para a taxa total pedida. Medido com o
    libsndfile 1.2.2: o Opus dele usa cerca de 6 + 250 x (1 - nivel) kbps
    por canal (0 = 256 por canal; 1 = 6)."""
    por_canal = float(kbps) / max(canais, 1)
    return min(1.0, max(0.0, 1.0 - (por_canal - 6.0) / 250.0))


# Acima desta duracao a conversao para Ogg/Opus (cerca de 10 ms por segundo
# gravado) e feita em segundo plano, para nao travar a janela; abaixo, e tao
# rapida que sai na hora.
LONGA_PARA_CODIFICAR_NA_HORA = 20.0


def parar_em_segundo_plano(gravador, depois, rodar=None):
    """Para a gravacao e a converte fora da thread da janela. `depois(
    gravacao, erro)` roda de volta na thread da janela (wx.CallAfter), com a
    Gravacao ou com o ErroGravacao. `rodar` so existe para os testes."""
    import threading

    import wx

    def trabalho():
        try:
            resultado = (gravador.parar(), None)
        except ErroGravacao as e:
            resultado = (None, e)
        except Exception as e:             # nunca deixa a janela esperando
            log.exception("falha ao preparar a gravação")
            resultado = (None, ErroGravacao(
                "Não consegui preparar a gravação (%s)." % type(e).__name__))
        wx.CallAfter(depois, *resultado)
    if rodar is not None:
        rodar(trabalho)
        return
    threading.Thread(target=trabalho, daemon=True,
                     name="preparar-gravacao").start()


def converter(wav, destino, kbps=None):
    """WAV mono ou estereo (qualquer taxa) -> Ogg/Opus de 48 kHz com os
    mesmos canais, em blocos, com interpolacao linear quando a taxa nao e
    48 kHz (suficiente para voz). `kbps`: taxa total; None = a padrao."""
    import soundfile as sf
    with sf.SoundFile(wav) as entrada:
        canais = 2 if entrada.channels >= 2 else 1
        extra = {} if not kbps else {
            "compression_level": nivel_de_compressao(kbps, canais)}

        def ajustar(bloco):
            if canais == 1:
                return _mono(bloco)
            return bloco[:, :2] if bloco.ndim == 2 else estereo_de(bloco)
        with sf.SoundFile(destino, "w", samplerate=TAXA, channels=canais,
                          format="OGG", subtype="OPUS", **extra) as saida:
            _reamostrar(entrada, saida, ajustar)


def _reamostrar(entrada, saida, ajustar):
    """Copia os blocos de `entrada` para `saida` em 48 kHz."""
    import numpy as np
    taxa = entrada.samplerate
    if taxa == TAXA:
        for bloco in entrada.blocks(blocksize=TAXA, dtype="float32"):
            saida.write(ajustar(bloco))
        return
    passo = taxa / float(TAXA)   # amostras de entrada por amostra de saida
    pos = 0.0                    # posicao da proxima saida no buffer
    resto = None
    for bloco in entrada.blocks(blocksize=taxa, dtype="float32"):
        bloco = ajustar(bloco)
        buf = bloco if resto is None else np.concatenate([resto, bloco])
        n = len(buf)
        if n < 2:
            resto = buf
            continue
        k = int(math.floor((n - 1 - pos) / passo)) + 1
        if k > 0:
            xs = pos + passo * np.arange(k)
            if buf.ndim == 1:
                novo = np.interp(xs, np.arange(n), buf)
            else:
                novo = np.stack([np.interp(xs, np.arange(n), buf[:, i])
                                 for i in range(buf.shape[1])], axis=1)
            saida.write(novo.astype("float32"))
            pos += passo * k
        gasto = int(pos)
        resto = buf[gasto:]
        pos -= gasto
