# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Fala direta pelo NVDA ou pelo JAWS e sons curtos.

NVDA: a DLL nvdaControllerClient que vem no pacote accessible-output2,
carregada por ctypes (sem importar o pacote).
JAWS: o objeto COM FreedomSci.JawsApi, pelo comtypes. Só é criado se a janela
do JAWS (classe JFWUI2; o título varia com a edição) existir, para não acordar o JAWS à toa.
O leitor é escolhido a cada fala (a pessoa pode trocar de leitor com o app
aberto). Sem nenhum dos dois, a fala fica desligada e o motivo vai para o log.
"""
import atexit
import ctypes
import importlib.util
import logging
import os
import select
import struct
import sys
import threading
import time

try:
    import winsound
except ImportError:  # fora do Windows (testes)
    winsound = None

log = logging.getLogger("aurora_social.fala")


def _leitor_do_sistema():
    """True se o sistema já tem um leitor de tela falando (Orca no Linux).

    No Windows a fala direta é o próprio leitor (NVDA/JAWS): o guarda não se
    aplica. No Linux, se há Orca/AT-SPI ativo, ele lê a interface e qualquer
    fala nossa duplica a voz. Qualquer erro na consulta => False, para que um
    problema de detecção nunca derrube a fala.
    """
    if sys.platform == "win32":
        return False
    try:
        from aurora_social.nucleo.aparencia import leitor_de_tela_ligado
        return bool(leitor_de_tela_ligado())
    except Exception:
        return False


class _PrismLinux:
    """Backend de fala direta no Linux via SDK Prism (libprism.so).

    A lib roda num SUBPROCESSO dedicado: inicializar o GObject dela dentro
    do processo do wx abortava o app (gvaluetypes). Aqui o pai manda as
    falas por stdin e o filho fala pelo backend do sistema (Orca /
    Speech Dispatcher). Sem spd-say direto nem accessible_output2.
    Qualquer falha => indisponivel, sem quebrar o app.
    """

    def __init__(self):
        self._proc = None
        self._tentou = False
        self._motivo = ""

    def _caminho_worker(self):
        # o worker mora junto da libprism embutida ou no SDK local (dev)
        aqui = os.path.dirname(os.path.abspath(__file__))
        home = os.path.expanduser("~")
        import sys as _sys
        if getattr(_sys, "frozen", False):
            # congelado: so o binario compilado existe (sem o .py)
            binario = os.path.join(aqui, "..", "provedores", "bin", "prism_worker")
            if os.path.isfile(binario):
                return binario
        for cand in (
            os.path.join(aqui, "..", "provedores", "bin", "prism_worker.py"),
            "/tmp/prism_speak_worker.py",
            os.path.join(home, "work", "prism-linux-test", "prism_worker.py"),
        ):
            if os.path.isfile(cand):
                return cand
        return None

    def _comando_worker(self, worker):
        """O comando p/ subir o worker SEM reabrir o app congelado.

        Congelado (PyInstaller onedir): o executavel compilado do worker
        (`prism_worker`, binario) e quem roda -- nunca
        [sys.executable, worker.py], que reabre o Aurora e trava a
        abertura. Em fonte/dev, o interpretador de verdade roda o .py.
        """
        import sys as _sys
        if getattr(_sys, "frozen", False):
            pasta = os.path.dirname(os.path.abspath(worker))
            binario = os.path.join(pasta, "prism_worker")
            if os.path.isfile(binario) and os.access(binario, os.X_OK):
                return [binario]
            return None
        return [_sys.executable, worker]

    def _subir(self):
        if self._proc is not None and self._proc.poll() is None:
            return True
        if self._tentou:
            return False
        self._tentou = True
        worker = self._caminho_worker()
        if worker is None:
            self._motivo = "worker do Prism nao encontrado"
            log.info("fala pelo Prism indisponivel: %s", self._motivo)
            return False
        try:
            import subprocess
            env = dict(os.environ)
            for d in (os.path.dirname(worker),
                      os.path.join(os.path.dirname(worker), "lib"),
                      os.path.join(os.path.dirname(worker), "lib64"),
                      os.path.join(os.path.dirname(worker), "..", "lib64")):
                if os.path.isdir(d):
                    env["LD_LIBRARY_PATH"] = d + os.pathsep + env.get("LD_LIBRARY_PATH", "")
            comando = self._comando_worker(worker)
            if comando is None:
                self._motivo = ("worker do Prism nao roda no build congelado "
                                "sem o binario prism_worker; fala pelo leitor")
                log.info("fala pelo Prism indisponivel: %s", self._motivo)
                return False
            self._proc = subprocess.Popen(
                comando,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, env=env, bufsize=1)
            linha = ""
            try:
                _r, _, _ = select.select([self._proc.stdout], [], [], 5.0)
                if _r:
                    linha = self._proc.stdout.readline() or ""
            except Exception:
                linha = ""
            if not linha.startswith("INIT_RC"):
                self._motivo = "worker sem INIT_RC: %r" % linha.strip()
                log.info("fala pelo Prism indisponivel: %s", self._motivo)
                self._tentou = False
                self._proc = None
                return False
            log.info("fala pelo Prism (Linux): worker pronto")
            return True
        except Exception as e:
            self._motivo = "erro ao subir o worker do Prism: %r" % (e,)
            log.info("fala pelo Prism indisponivel: %s", self._motivo)
            return False

    def disponivel(self):
        return self._subir()

    def falar(self, texto, interromper=False):
        if not self._subir():
            return False
        try:
            self._proc.stdin.write("FALAR\t%s\t%s\n" % (
                "1" if interromper else "0", texto.replace("\n", " ")))
            self._proc.stdin.flush()
            return True
        except Exception as e:
            log.warning("erro ao falar pelo Prism: %r", e)
            self._proc = None
            self._tentou = False
            return False

    def parar(self):
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._proc.stdin.write("PARAR\n")
                self._proc.stdin.flush()
        except Exception:
            pass


_prism_global = None   # backend Prism unico, pre-inicializado


def pre_inicializar_prism():
    """Inicializa o Prism na main thread ANTES do wx.App(False).

    A libprism toca o GObject do GTK: inicializar depois que o wx ja
    subiu os tipos aborta o processo (gvaluetypes). Chamado no inicio
    do __main__; fora da main thread e' no-op."""
    global _prism_global
    if sys.platform == "win32":
        return False
    if threading.current_thread() is not threading.main_thread():
        return False
    if _prism_global is None:
        _prism_global = _PrismLinux()
    return _prism_global.disponivel()


class Fala:
    def __init__(self):
        self.lib = None          # DLL do NVDA
        self.motivo = ""
        self._jaws_local = threading.local()   # um objeto COM por thread
        self._jaws_motivo = ""
        self._prism = None       # backend Prism (Linux), sob demanda
        self.leitor = ""         # "nvda", "jaws" ou "prism": o da ultima fala
        self._carregar()

    def _carregar(self):
        try:
            spec = importlib.util.find_spec("accessible_output2")
            if spec is None or not spec.origin:
                self.motivo = "pacote accessible_output2 não instalado"
                return
            nome = ("nvdaControllerClient64.dll"
                    if struct.calcsize("P") == 8
                    else "nvdaControllerClient32.dll")
            caminho = os.path.join(os.path.dirname(spec.origin), "lib", nome)
            if not os.path.isfile(caminho):
                self.motivo = "DLL não encontrada"
                return
            lib = ctypes.WinDLL(caminho)
            lib.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
            self.lib = lib
        except Exception as e:  # pragma: no cover - depende do Windows
            self.motivo = "erro ao carregar a DLL: %r" % e
        finally:
            if self.motivo:
                log.info("fala direta pelo NVDA indisponível: %s", self.motivo)

    # ---- NVDA
    def _nvda_ativo(self):
        if self.lib is None:
            return False
        try:
            return self.lib.nvdaController_testIfRunning() == 0
        except Exception:
            return False

    # ---- JAWS
    @staticmethod
    def _jaws_rodando():
        try:
            return bool(ctypes.windll.user32.FindWindowW("JFWUI2", None))
        except Exception:
            return False

    def _jaws(self):
        """O objeto COM do JAWS desta thread, ou None."""
        if not self._jaws_rodando():
            return None
        obj = getattr(self._jaws_local, "obj", None)
        if obj is not None:
            return obj
        try:
            import comtypes
            import comtypes.client
            try:
                comtypes.CoInitialize()   # threads fora da principal
            except OSError:
                pass
            obj = comtypes.client.CreateObject("FreedomSci.JawsApi",
                                               dynamic=True)
        except Exception as e:
            motivo = "erro ao ligar ao JAWS: %r" % e
            if motivo != self._jaws_motivo:   # so registra quando muda
                self._jaws_motivo = motivo
                log.info("fala pelo JAWS indisponível: %s", motivo)
            return None
        self._jaws_local.obj = obj
        return obj

    def _prism_disponivel(self):
        if sys.platform == "win32":
            return False
        global _prism_global
        if self._prism is None:
            if _prism_global is None:
                _prism_global = _PrismLinux()
            self._prism = _prism_global
        return self._prism.disponivel()

    def _leitor_ativo(self):
        """("nvda", None), ("jaws", objeto), ("prism", backend) ou (None, None).

        Ordem: NVDA -> JAWS -> Prism (Linux) -> guarda do sistema.
        Como NVDA/JAWS nao existem no Linux, na pratica o Prism e a fala
        direta (ponte para o Orca/Speech Dispatcher do sistema, sem
        duplicar). Sem Prism, vale o comportamento antigo: com leitor do
        sistema ativo, cala. A checagem e feita a cada chamada.
        """
        if sys.platform != "win32" and _leitor_do_sistema() and \
                not self._prism_disponivel():
            log.info("leitor de tela do sistema ativo (Linux) e sem Prism: "
                     "fala direta desligada para nao duplicar a voz")
            return None, None
        if self._nvda_ativo():
            return "nvda", None
        obj = self._jaws()
        if obj is not None:
            return "jaws", obj
        if sys.platform != "win32" and self._prism_disponivel():
            return "prism", self._prism
        if _leitor_do_sistema():
            log.info("leitor de tela do sistema ativo (Linux): fala direta "
                     "desligada para não duplicar a voz")
            return None, None
        return None, None

    def ativa(self):
        return self._leitor_ativo()[0] is not None

    def falar(self, texto, interromper=False):
        if not texto:
            return False
        # Sem guarda publica de leitor_do_sistema: no Linux a fala agora
        # sai pelo Prism (ponte para o leitor/sintetizador do sistema),
        # entao nao duplica. _leitor_ativo decide a cada chamada.
        leitor, obj = self._leitor_ativo()
        if leitor is None:
            return False
        if leitor != self.leitor:
            self.leitor = leitor
            log.info("fala pelo %s", leitor.upper())
        try:
            if leitor == "prism":
                return bool(obj.falar(texto, bool(interromper)))
            if leitor == "nvda":
                if interromper:
                    self.lib.nvdaController_cancelSpeech()
                return self.lib.nvdaController_speakText(texto) == 0
            # os espacos no comeco evitam que o JAWS corte o inicio da frase
            return bool(obj.SayString("      %s" % texto, bool(interromper)))
        except Exception as e:
            log.warning("erro ao falar: %r", e)
            if leitor == "jaws":
                self._jaws_local.obj = None   # tenta ligar de novo na proxima
            return False


# O que a pessoa escolheu para cada evento (opcoes som_*): "" = som padrao,
# "desligado" ou o caminho de um arquivo de som
_sons = {}
LIMITE_SEGUNDOS_ARQUIVO = 15

# Ligado em Configuracoes, Sons: um aviso novo nao corta o que ainda esta
# tocando; os sons sao misturados na saida dos avisos.
_sem_cortar = False


# Volume dos avisos, de 0 a 100 (Configuracoes, Sons). Vale para todos os
# sons: arquivos, bips e tom de chamada.
_volume = 100


def definir_volume(valor):
    """Escolhe o volume dos sons dos avisos, em porcentagem (0 a 100)."""
    global _volume
    try:
        _volume = max(0, min(100, int(valor)))
    except (TypeError, ValueError):
        _volume = 100


def _ganho(volume=None):
    """Multiplicador (0.0 a 1.0) do volume dado ou do escolhido."""
    v = _volume if volume is None else max(0, min(100, int(volume)))
    return v / 100.0


def definir_sem_cortar(valor):
    """Escolhe se avisos que chegam juntos tocam ao mesmo tempo."""
    global _sem_cortar
    _sem_cortar = bool(valor)
    if _saida is not None:
        _saida.limpar_misturas()


# Eventos que, no som padrao, tocam o mesmo som de outro (e acompanham a
# escolha dele): a pessoa so muda se quiser diferenciar
HERDA = {"nova_aberta": "nova", "nova_grupo": "nova",
         "nova_pessoal": "nova", "nova_canal": "nova",
         "nova_comunidade": "nova_grupo",
         "reconectada": "conectado", "falha_envio": "erro",
         "tarefa_pronta": "enviada", "gravacao_parada": "enviada",
         "voto_enviado": "enviada"}


# Eventos que a pessoa pode diferenciar por servico (WhatsApp e Telegram): a
# variante "evento_servico" herda o evento comum ate receber um som proprio
SERVICOS_DO_SOM = ("whatsapp", "telegram")
EVENTOS_POR_SERVICO = ("nova_aberta", "nova_pessoal", "nova_grupo",
                       "nova_canal", "nova_comunidade", "mencao_ou_resposta",
                       "reacao_recebida", "voto_enquete", "toque",
                       "desligada")
for _e in EVENTOS_POR_SERVICO:
    for _s in SERVICOS_DO_SOM:
        HERDA["%s_%s" % (_e, _s)] = _e


def tipo_do_servico(tipo, servico):
    """O evento do servico (nova_pessoal_telegram), se existe; senao o
    proprio evento."""
    variante = "%s_%s" % (tipo, servico)
    return variante if variante in HERDA else tipo


# O tom de "chamando" (eu liguei e espero atender) e o de controle de chamada
# do telefone: (frequencias em Hz, duracao do tom em ms, intervalo entre o
# inicio de um tom e o do seguinte em ms). Europa e o padrao; EUA e o que o
# WhatsApp Desktop usa nos Estados Unidos. A pessoa escolhe em Sons.
TONS_DE_CHAMADA = {
    "europa": ((425,), 1000, 4000),
    "eua": ((440, 480), 2000, 6000),
}
TOM_DE_CHAMADA_PADRAO = "europa"
_tom_de_chamada = TOM_DE_CHAMADA_PADRAO
INTERVALO_TOQUE_MS = 3000        # o toque de quem recebe repete mais rapido
# Um toque escolhido pelo usuario pode ser mais longo que os bips: espera o
# som terminar e ainda da essa pausa antes de repetir.
PAUSA_ENTRE_TOQUES_MS = 40


def tom_padrao(tipo):
    """O tipo cujo som sintetico o evento usa quando nao ha escolha."""
    while tipo in HERDA and tipo not in NOTAS:
        tipo = HERDA[tipo]
    return tipo


# Sons curtos ja lidos e decodificados, para tocar sem abrir o arquivo:
# {caminho: (mtime, dados, taxa)}. Os longos (toques de chamada) ficam fora.
LIMITE_SEGUNDOS_PRE_CARGA = 2
_pre_carregados = {}
_geracao_pre_carga = 0
_thread_pre_carga = None


def definir_tom_de_chamada(tom):
    """Escolhe o tom de chamada feita (chave de TONS_DE_CHAMADA)."""
    global _tom_de_chamada
    _tom_de_chamada = tom if tom in TONS_DE_CHAMADA else TOM_DE_CHAMADA_PADRAO


def intervalo_do_tom_de_chamada():
    """Ms entre um tom e o seguinte, no tom escolhido."""
    return TONS_DE_CHAMADA[_tom_de_chamada][2]


def tocar_tom_de_chamada(tom=None):
    """Toca uma vez o tom de chamada feita, o escolhido ou o dado (para
    ouvir antes de aplicar). Numa thread a parte."""
    tom = tom if tom in TONS_DE_CHAMADA else _tom_de_chamada
    if _volume == 0:
        return
    threading.Thread(target=_tocar_tom, args=(tom,), daemon=True).start()


def _tocar_tom(tom):
    freqs, ms, _ = TONS_DE_CHAMADA[tom]
    ganho = _ganho()
    try:
        dispositivo = _indice_dos_avisos()
        # o Beep do Windows nao tem volume: abaixo de 100% toca pelo fluxo
        if dispositivo is not None or ganho < 1.0:
            _tocar_pelo_fluxo(_onda(((freqs, ms),)), TAXA_SINTETICA,
                              dispositivo, ganho)
            return
    except Exception as e:
        log.warning("não consegui tocar o tom de chamada no dispositivo "
                    "escolhido (%r); usando o padrão do Windows", e)
    if winsound is None:
        return
    try:
        winsound.Beep(freqs[0], ms)       # o Beep so faz uma frequencia
    except Exception:
        pass


def definir_sons(mapa):
    """Troca as escolhas de som: {evento: valor}."""
    global _geracao_pre_carga, _thread_pre_carga
    _sons.clear()
    _sons.update(mapa)
    _geracao_pre_carga += 1
    caminhos = {c for c in (caminho_do_som(v) for v in mapa.values()) if c}
    for velho in [c for c in _pre_carregados if c not in caminhos]:
        _pre_carregados.pop(velho, None)
    if caminhos:
        _thread_pre_carga = threading.Thread(
            target=_pre_carregar, args=(sorted(caminhos), _geracao_pre_carga),
            daemon=True)
        _thread_pre_carga.start()


def _ler_som(caminho, limite_segundos):
    import soundfile as sf
    with sf.SoundFile(caminho) as f:
        if limite_segundos < LIMITE_SEGUNDOS_ARQUIVO and \
                f.frames > f.samplerate * limite_segundos:
            return None       # comprido demais para ficar na memoria
        dados = f.read(int(f.samplerate * LIMITE_SEGUNDOS_ARQUIVO),
                       dtype="float32", always_2d=True)
        return dados, f.samplerate


def _pre_carregar(caminhos, geracao):
    """Em segundo plano, deixa na memoria os sons curtos escolhidos. Se a
    escolha mudar no meio, para; quem tocar antes disso le o arquivo."""
    for caminho in caminhos:
        if geracao != _geracao_pre_carga:
            return
        try:
            mtime = os.path.getmtime(caminho)
            guardado = _pre_carregados.get(caminho)
            if guardado and guardado[0] == mtime:
                continue
            lido = _ler_som(caminho, LIMITE_SEGUNDOS_PRE_CARGA)
            if lido is not None and geracao == _geracao_pre_carga:
                _pre_carregados[caminho] = (mtime,) + lido
        except Exception as e:
            log.info("não pré-carreguei o som %s (%r)",
                     os.path.basename(caminho), e)


# Valor de "usar o bip do sistema" neste evento (o pacote Padrao, ou um
# evento sem arquivo num pacote personalizado); nao e nome de arquivo
BIP = "<bip>"


def caminho_do_som(valor):
    """Arquivo de som de uma escolha: um nome vai para a pasta de sons do
    Aurora Social; um caminho completo (versoes antigas) vale como esta."""
    if not valor or valor in ("desligado", BIP):
        return ""
    if os.path.isabs(valor):
        return valor
    from aurora_social import config
    return os.path.join(config.pasta_sons(), valor)


def acao_do_som(tipo, valor=None):
    """("nenhum" | "arquivo" | "padrao", caminho) para o evento, pela escolha
    guardada ou pelo `valor` dado (para ouvir antes de aplicar)."""
    valor = _sons.get(tipo, "") if valor is None else valor
    if valor == "desligado":
        return "nenhum", ""
    if valor == BIP:
        fixo = _som_fixo_da_casa(tipo)
        return ("arquivo", fixo) if fixo else ("padrao", "")
    caminho = caminho_do_som(valor)
    if caminho and os.path.isfile(caminho):
        return "arquivo", caminho
    if not valor and tipo in HERDA:
        return acao_do_som(HERDA[tipo])        # acompanha o outro evento
    fixo = _som_fixo_da_casa(tipo)
    if fixo:
        return "arquivo", fixo
    return "padrao", ""       # sem som escolhido ou arquivo que sumiu


# Eventos que, sem som escolhido (o pacote Padrao: bips do sistema), tocam o
# arquivo estereo que vem com o programa em vez do bip mono: o toque grave de
# fim de lista soa melhor assim (pedido dele, 23/11).
EVENTOS_COM_SOM_FIXO = ("limite_da_lista",)


def _som_fixo_da_casa(tipo):
    """O arquivo da casa para o evento, ou "" se ele nao tem um som fixo."""
    if tipo not in EVENTOS_COM_SOM_FIXO:
        return ""
    try:
        from aurora_social.nucleo import pacotes_de_som
        caminho = os.path.join(pacotes_de_som.PASTA_AURORA_SOCIAL, tipo + ".ogg")
    except Exception:
        return ""
    return caminho if os.path.isfile(caminho) else ""


def bipe(tipo="nova", valor=None, servico="", topo=False, volume=None):
    """Sons curtos: nova (mensagem recebida), enviada, erro, pronto
    (codigo ou QR pronto), atualizado (QR trocado), conectado e, nas
    chamadas, toque, chamando e desligada. Cada um pode ser desligado ou
    trocado por um arquivo de som (opcoes som_*). Tocam numa thread a parte
    para nao travar a janela. `topo` so vale para limite_da_lista: bateu no
    comeco da lista, entao o som da casa toca espelhado (pende para a
    direita; o do fim da lista pende para a esquerda). `volume` (0 a 100) vale
    no lugar do escolhido, para ouvir antes de aplicar."""
    if _ganho(volume) == 0:
        return
    if tipo == "chamando":
        tocar_tom_de_chamada()
        return
    if servico and valor is None:
        tipo = tipo_do_servico(tipo, servico)
    acao, caminho = acao_do_som(tipo, valor)
    if acao == "nenhum":
        return
    if acao == "arquivo":
        espelhar = topo and os.path.basename(caminho).lower().startswith(
            "limite_da_lista.")
        threading.Thread(target=_tocar_arquivo,
                         args=(tipo, caminho, espelhar, volume),
                         daemon=True).start()
        return
    # No Linux (sem winsound) o som padrão toca pelo fluxo de avisos:
    # antes, `winsound is None and _indice... is None` fazia return aqui e
    # nenhum bip/enviada/nova soava. _tocar decide o device (None = padrão).
    threading.Thread(target=_tocar, args=(tom_padrao(tipo), volume),
                     daemon=True).start()


def _tocar_arquivo(tipo, caminho, espelhar=False, volume=None):
    """Toca o arquivo de som (as primeiras LIMITE_SEGUNDOS_ARQUIVO); se nao
    der, cai no som padrao do evento. `espelhar` troca os canais esquerdo e
    direito (som estereo)."""
    try:
        guardado = _pre_carregados.get(caminho)
        if guardado is not None and guardado[0] == os.path.getmtime(caminho):
            _, dados, taxa = guardado
        else:
            dados, taxa = _ler_som(caminho, LIMITE_SEGUNDOS_ARQUIVO)
            if tipo in EVENTOS_COM_SOM_FIXO:     # curto: fica na memoria
                _pre_carregados[caminho] = (os.path.getmtime(caminho),
                                            dados, taxa)
        if espelhar and getattr(dados, "ndim", 1) == 2 and \
                dados.shape[1] == 2:
            dados = dados[:, ::-1].copy()
        # o fluxo dos avisos fica aberto: tocar so troca as amostras (abrir o
        # dispositivo a cada som era o que atrasava a reproducao)
        _tocar_pelo_fluxo(dados, taxa, _indice_dos_avisos(), _ganho(volume))
    except Exception as e:
        log.warning("não consegui tocar o som escolhido (%r); usando o "
                    "padrão", e)
        if winsound is not None:
            _tocar(tom_padrao(tipo), volume)


# Os sons padrao, nota a nota: (frequencia em Hz, duracao em ms)
NOTAS = {
    "nova": ((880, 90), (1175, 120)),
    "nova_pessoal": ((880, 90), (1319, 120)),
    "nova_canal": ((587, 110), (784, 130)),
    "nova_comunidade": ((988, 70), (784, 70), (988, 90)),
    "enviada": ((660, 80),),
    "pronto": ((660, 90), (880, 90), (1100, 90)),
    "atualizado": ((990, 70), (990, 70)),
    "conectado": ((523, 110), (659, 110), (784, 110), (1047, 110)),
    # chamada recebida: dois pares de notas, repetido pela janela
    "toque": ((784, 120), (988, 120), (784, 120), (988, 120)),
    # conta que caiu: dois tons descendo, mais graves que o de chamada
    "desconectada": ((440, 150), (330, 150)),
    "download_pronto": ((740, 70), (988, 70)),
    "mencao_ou_resposta": ((1047, 70), (1319, 70), (1047, 70)),
    "reacao_recebida": ((1319, 55), (1568, 55)),
    "desligada": ((494, 120), (392, 120), (330, 120)),
    # gravar uma chamada: tres bipes que sobem ao comecar, tres que descem
    "chamada_gravando": ((659, 70), (784, 70), (988, 70)),
    "chamada_gravada": ((988, 70), (784, 70), (659, 70)),
    # curto: nao pode entrar na gravacao
    "gravando": ((784, 60), (1047, 60)),
    "voto_enquete": ((1047, 60), (1319, 60)),
    "escondido": ((784, 90), (523, 90)),
    "voltou": ((523, 90), (784, 90)),
    "limite_da_lista": ((262, 45),),
}
NOTAS_PADRAO = ((300, 200),)
TAXA_SINTETICA = 44100


def duracao_do_som(tipo, servico=""):
    """Segundos que o som escolhido para `tipo` dura (0 se desligado). O
    toque repetido espera esse tempo antes de tocar de novo."""
    if tipo == "chamando":
        return TONS_DE_CHAMADA[_tom_de_chamada][1] / 1000.0
    if servico:
        tipo = tipo_do_servico(tipo, servico)
    acao, caminho = acao_do_som(tipo)
    if acao == "nenhum":
        return 0.0
    if acao == "arquivo":
        try:
            import soundfile as sf
            return min(sf.info(caminho).duration, LIMITE_SEGUNDOS_ARQUIVO)
        except Exception:
            return 0.0
    notas = NOTAS.get(tom_padrao(tipo), NOTAS_PADRAO)
    return sum(ms for _, ms in notas) / 1000.0


def _indice_dos_avisos():
    """O dispositivo de saida escolhido para os sons de aviso.

    Resolve no lugar unico (dispositivos): nome guardado que nao casa
    aqui volta ao padrao do sistema (Default Sink PulseAudio), nunca
    ao primeiro da lista nem a None cru -- None com hostapi default
    ALSA cairia no device ALSA errado e o som sairia mudo no
    alto-falante interno mesmo mudando a saida nas opcoes.
    """
    try:
        from aurora_social.midia import dispositivos
        return dispositivos.resolver_indice(
            dispositivos.notificacao(), False)
    except Exception:
        return None


def _onda(notas):
    """O som padrao como amostras, para tocar em um dispositivo escolhido
    (o winsound.Beep so toca no padrao do Windows)."""
    import numpy as np
    partes = []
    for freq, ms in notas:
        n = int(TAXA_SINTETICA * ms / 1000)
        t = np.arange(n) / TAXA_SINTETICA
        freqs = freq if isinstance(freq, (tuple, list)) else (freq,)
        onda = 0.3 * sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
        rampa = min(n // 2, int(TAXA_SINTETICA * 0.004))
        if rampa:
            subida = np.linspace(0.0, 1.0, rampa)
            onda[:rampa] *= subida
            onda[n - rampa:] *= subida[::-1]
        partes.append(onda)
    return np.concatenate(partes).astype("float32")


def _tocar(tipo, volume=None):
    notas = NOTAS.get(tipo, NOTAS_PADRAO)
    ganho = _ganho(volume)
    try:
        dispositivo = _indice_dos_avisos()
        # o Beep do Windows nao tem volume: abaixo de 100% toca pelo fluxo.
        # No Linux (sem winsound) toca sempre pelo fluxo, com device=None
        # seguindo o sink padrao resolvido em dispositivos.
        if dispositivo is not None or ganho < 1.0 or winsound is None:
            _tocar_pelo_fluxo(_onda(notas), TAXA_SINTETICA, dispositivo,
                              ganho)
            return
    except Exception as e:
        log.warning("não consegui tocar o aviso no dispositivo escolhido "
                    "(%r); usando o padrão do Windows", e)
    if winsound is None:
        return
    try:
        for freq, ms in notas:
            winsound.Beep(freq, ms)
    except Exception:
        pass


TAXA_DOS_AVISOS = TAXA_SINTETICA
CANAIS_DOS_AVISOS = 2
# sem aviso por este tempo, o fluxo fecha (o dispositivo nao fica ocupado
# a toa e o proximo aviso abre o dispositivo padrao do momento)
TEMPO_OCIOSO_DOS_AVISOS_S = 60


def _preparar_som(dados, taxa):
    """Amostras float32 de dois canais na taxa do fluxo dos avisos."""
    import numpy as np
    dados = np.asarray(dados, dtype="float32")
    if dados.ndim == 1:
        dados = dados.reshape(-1, 1)
    if dados.shape[1] == 1:
        dados = np.repeat(dados, CANAIS_DOS_AVISOS, axis=1)
    elif dados.shape[1] > CANAIS_DOS_AVISOS:
        dados = dados[:, :CANAIS_DOS_AVISOS]
    if len(dados) and taxa and taxa != TAXA_DOS_AVISOS:
        n = max(1, int(round(len(dados) * TAXA_DOS_AVISOS / float(taxa))))
        origem = np.arange(len(dados), dtype="float64")
        destino = np.linspace(0, len(dados) - 1, n)
        dados = np.stack([np.interp(destino, origem, dados[:, c])
                          for c in range(dados.shape[1])], axis=1)
    return np.ascontiguousarray(dados, dtype="float32")


class _SaidaDosAvisos:
    """Um fluxo de saida aberto uma vez para os avisos. Trocar de som so troca
    as amostras que o callback entrega: o dispositivo nao e aberto e fechado a
    cada aviso (era isso que atrasava o som)."""

    def __init__(self):
        self._trava = threading.Lock()         # fluxo e dispositivo
        self._trava_dados = threading.Lock()   # amostras que o callback toca
        self._fluxo = None
        self._dispositivo = None
        self._dados = None
        self._pos = 0
        self._misturas = []                    # sons simultaneos: (dados, pos)
        self._ocioso = None                    # temporizador do fechamento
        self._ultimo = 0.0                     # quando tocou pela ultima vez
        self._agora = time.monotonic

    def _callback(self, outdata, frames, tempo, status):
        with self._trava_dados:
            if _sem_cortar:
                # varios avisos ao mesmo tempo: soma as amostras de cada um
                outdata.fill(0)
                if not self._misturas:
                    return
                vivas = []
                for dados, pos in self._misturas:
                    n = min(frames, len(dados) - pos)
                    if n:
                        outdata[:n] += dados[pos:pos + n]
                        pos += n
                    if pos < len(dados):
                        vivas.append((dados, pos))
                self._misturas = vivas
                outdata.clip(-1.0, 1.0, out=outdata)
                return
            dados, pos = self._dados, self._pos
            if dados is None or pos >= len(dados):
                outdata.fill(0)
                self._dados = None
                return
            n = min(frames, len(dados) - pos)
            outdata[:n] = dados[pos:pos + n]
            if n < frames:
                outdata[n:] = 0
            self._pos = pos + n
            if self._pos >= len(dados):
                self._dados = None

    def _abrir(self, dispositivo):
        import sounddevice as sd
        # Nao anular: o indice ja vem resolvido (Default Sink PulseAudio
        # no Linux); device=None voltaria ao default ALSA cru.
        parametros = dict(
            samplerate=TAXA_DOS_AVISOS, channels=CANAIS_DOS_AVISOS,
            dtype="float32", device=dispositivo, callback=self._callback)
        try:
            fluxo = sd.OutputStream(latency="low", **parametros)
        except Exception:
            # dispositivo que nao aceita a latencia baixa: usa a padrao
            fluxo = sd.OutputStream(**parametros)
        try:
            fluxo.start()
        except Exception:
            try:
                fluxo.close()
            except Exception:
                pass
            raise
        return fluxo

    def _fechar(self):
        fluxo, self._fluxo = self._fluxo, None
        if fluxo is not None:
            try:
                fluxo.stop()
            except Exception:
                pass
            try:
                fluxo.close()
            except Exception:
                pass

    def tocar(self, dados, taxa, dispositivo=None, ganho=1.0):
        dados = _preparar_som(dados, taxa)
        if ganho != 1.0:
            dados = dados * ganho      # copia: o pre-carregado nao muda
        with self._trava:
            if self._fluxo is not None and not getattr(
                    self._fluxo, "active", True):
                self._fechar()
            if self._fluxo is None or self._dispositivo != dispositivo:
                with self._trava_dados:
                    self._dados = None
                    self._misturas = []
                self._fechar()
                self._fluxo = self._abrir(dispositivo)
                self._dispositivo = dispositivo
            with self._trava_dados:
                if _sem_cortar:
                    self._misturas.append((dados, 0))
                    self._dados = None
                else:
                    self._misturas = []
                    self._dados, self._pos = dados, 0
            self._ultimo = self._agora()
            self._armar_fechamento()

    def limpar_misturas(self):
        """Troca de modo sem deixar som antigo preso na saida."""
        with self._trava_dados:
            self._dados = None
            self._misturas = []

    def _armar_fechamento(self):
        """(Re)arma o fechamento do fluxo para daqui a TEMPO_OCIOSO s."""
        anterior = self._ocioso
        if anterior is not None:
            anterior.cancel()
        t = threading.Timer(TEMPO_OCIOSO_DOS_AVISOS_S, self._fechar_ocioso)
        t.daemon = True
        self._ocioso = t
        t.start()

    def _fechar_ocioso(self):
        """Fecha o fluxo se faz TEMPO_OCIOSO s que nada toca."""
        with self._trava:
            if self._fluxo is None:
                return
            if self._agora() - self._ultimo < TEMPO_OCIOSO_DOS_AVISOS_S:
                return                         # tocou de novo: outro timer
            with self._trava_dados:
                if self._dados is not None or self._misturas:
                    return                     # ainda tocando
            self._fechar()

    def fechar(self):
        anterior, self._ocioso = self._ocioso, None
        if anterior is not None:
            anterior.cancel()
        with self._trava:
            with self._trava_dados:
                self._dados = None
                self._misturas = []
            self._fechar()


_saida = None
_trava_saida = threading.Lock()


def _tocar_pelo_fluxo(dados, taxa, dispositivo=None, ganho=1.0):
    """Toca pelo fluxo dos avisos, abrindo-o so na primeira vez.

    Se o PortAudio falhar (comum no pacote instalado, onde o
    libportaudio embutido pode nao casar com a maquina), cai para o
    player do sistema em vez de descartar o som em silencio -- era
    o "sons nao reproduzem" do pacote, que no fonte tocava normal.
    """
    global _saida
    if _saida is None:
        # dois avisos ao mesmo tempo nao podem abrir dois fluxos
        with _trava_saida:
            if _saida is None:
                _saida = _SaidaDosAvisos()
    try:
        _saida.tocar(dados, taxa, dispositivo, ganho)
    except Exception as e:
        log.warning("fluxo de avisos (PortAudio) falhou (%r); usando o "
                    "player do sistema", e)
        _tocar_pelo_player(dados, taxa, ganho)



def _tocar_pelo_player(dados, taxa, ganho=1.0):
    """Toca o aviso pelo player do sistema (pw-play/paplay/...).

    Escreve um WAV estereo temporario (o pw-play recusa mono com
    --channels 2; duplicando, toca nos dois lados) e lanca o player.
    """
    import subprocess
    import tempfile
    try:
        import numpy as np
        import soundfile as sf
        arr = np.asarray(dados, dtype="float32")
        if arr.ndim == 1:
            arr = arr.reshape(-1, 1)
        if arr.shape[1] == 1:
            arr = np.repeat(arr, 2, axis=1)
        elif arr.shape[1] > 2:
            arr = arr[:, :2]
        if ganho != 1.0:
            arr = arr * float(ganho)
        fd, caminho = tempfile.mkstemp(".wav", "aviso-")
        os.close(fd)
        sf.write(caminho, np.ascontiguousarray(arr, dtype="float32"),
                 int(taxa), subtype="PCM_16")
    except Exception as e:
        log.warning("nao consegui preparar o WAV do aviso: %r", e)
        return False
    for exe in ("pw-play", "paplay", "aplay", "ffplay", "gst-play-1.0",
                "mpv", "xdg-open"):
        import shutil as _sh
        if _sh.which(exe) is None:
            continue
        args = [exe, "--quiet", caminho] if exe == "ffplay" else [exe, caminho]
        try:
            subprocess.Popen(args, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        except OSError:
            continue
    log.warning("nenhum player do sistema para tocar o aviso")
    return False

def fechar_sons():
    """Fecha o fluxo dos avisos (ao encerrar o programa)."""
    global _saida
    with _trava_saida:
        if _saida is not None:
            _saida.fechar()
            _saida = None


atexit.register(fechar_sons)
