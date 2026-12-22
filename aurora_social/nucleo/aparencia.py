# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Aparencia da janela: o modo de exibicao e o tamanho da letra.

O modo "para leitor de tela" e a janela de sempre, feita para ser ouvida. O
modo "visual" e para quem le na tela. No automatico, vale o que o sistema
diz ao abrir: no Windows, a API SPI_GETSCREENREADER; no Linux, a presenca de
um leitor registrado no barramento AT-SPI (por exemplo ORCA).
"""
import ctypes
import logging
import os
import sys

log = logging.getLogger("aurora_social.aparencia")

AUTOMATICO = "automatico"
LEITOR = "leitor"
VISUAL = "visual"

LETRA_NORMAL = 100
SPI_GETSCREENREADER = 0x0046


_LEITORES_ATSPI = ("orca", "nvda", "jaws", "speakup", "linda")

# O Linda (leitor de tela desta máquina) é um processo Python: o comm dele
# é "python3". A detecção por processo lê o cmdline quando o comm é
# genérico — ver _leitor_por_processo. Não confundir com a fala direta por
# speech-dispatcher, que o Aurora não usa mais (saiu do código): aqui
# "linda" só marca presença de leitor do sistema para calar a voz própria.

# Processos de leitores de tela no Linux.
# "linda" é o leitor de tela da sua máquina (Linda, o NVDA do Linux).
_PROCESSOS_LEITORES = ("orca", "nvda", "jaws", "speakup", "yasr", "linda")

# O Linda roda como "/usr/bin/python3 -I -B /usr/share/linda/linda.py": o
# comm dele é "python3", então a varredura por comm nunca casa. O cmdline
# denuncia o leitor do mesmo jeito que o comm denuncia o Orca.
_LINHA_DE_COMANDO_LEITORES = ("/linda/linda.py", "linda.py",
                             "/usr/share/linda/", "orca", "linda-keyd")


def _leitor_por_processo(proc="/proc"):
    """No Linux, procura um leitor de tela rodando em /proc/<pid>/comm
    (e, para o Linda, em /proc/<pid>/cmdline).

    Cobre o caso do Orca ligado sem o barramento AT-SPI anunciado no ambiente
    (ou sem gi disponível): a presença do processo já basta para não dobrar a
    voz. Qualquer falha => False; nunca atrasa nem quebra a abertura.
    """
    if sys.platform == "win32":
        return False
    try:
        with os.scandir(proc) as entradas:
            for entrada in entradas:
                if not entrada.name.isdigit():
                    continue
                try:
                    with open(os.path.join(entrada.path, "comm"), "r",
                              encoding="utf-8", errors="replace") as f:
                        nome = f.read().strip().lower()
                except OSError:
                    continue
                if any(leitor in nome for leitor in _PROCESSOS_LEITORES):
                    return True
                # comm "python3" pode ser um leitor Python (Linda): o
                # cmdline é a única prova. Só lê quando o comm é genérico.
                if nome in ("python3", "python"):
                    try:
                        with open(os.path.join(entrada.path, "cmdline"),
                                  "rb") as f:
                            linha = f.read(4096).decode(
                                "utf-8", "replace").lower()
                    except OSError:
                        continue
                    if any(marca in linha
                           for marca in _LINHA_DE_COMANDO_LEITORES):
                        return True
    except Exception:
        log.debug("varredura de processos por leitor de tela indisponível",
                  exc_info=True)
    return False


def _leitor_atspi():
    """No Linux, procura um leitor de tela no barramento AT-SPI. Só liga o
    barramento se o desktop já sinalizou acessibilidade (evita abrir o D-Bus
    em quem não usa leitor). Qualquer falha => False, nunca quebra a abertura."""
    ambiente = " ".join(os.environ.get(k, "") for k in (
        "GTK_MODULES", "ACCESSIBILITY_ENABLED", "QT_ACCESSIBILITY",
        "QT_LINUX_ACCESSIBILITY_ALWAYS_ON", "AT_SPI_BUS_ADDRESS")).lower()
    if not any(p in ambiente for p in ("gail", "atk-bridge", "atspi",
                                       "at-spi", "accessibility", "1")):
        return False
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        Atspi.init()
        for i in range(min(Atspi.get_desktop_count(), 8)):
            mesa = Atspi.get_desktop(i)
            if mesa is None:
                continue
            for j in range(min(mesa.get_child_count(), 64)):
                app = mesa.get_child_at_index(j)
                nome = (app.get_name() or "").lower() if app is not None else ""
                if any(leitor in nome for leitor in _LEITORES_ATSPI):
                    return True
    except Exception:
        log.debug("AT-SPI indisponível", exc_info=True)
    return False


def leitor_de_tela_ligado():
    """O sistema avisa que ha um leitor de tela em uso? No Windows é o
    SPI_GETSCREENREADER (NVDA, JAWS e Narrador ligam esse aviso); no Linux é um
    leitor rodando (processo) ou registrado via AT-SPI. Com erro ou sem leitor:
    False."""
    if sys.platform != "win32":
        return _leitor_por_processo() or _leitor_atspi()
    try:
        valor = ctypes.c_int(0)
        if not ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETSCREENREADER, 0, ctypes.byref(valor), 0):
            return False
        return bool(valor.value)
    except Exception:
        return False


# O modo visual esta pronto, mas fica escondido ate quem enxerga dar
# retorno (decisao do responsavel, 03/11/2026): com False, vale sempre o
# modo para leitor de tela e a opcao nao aparece nas Configuracoes.
MODO_VISUAL_DISPONIVEL = False


def modo(escolha, leitor_ligado=None):
    """O modo que vale: LEITOR ou VISUAL. `escolha` e a opcao guardada; no
    automatico (ou valor desconhecido), conta se ha leitor de tela ligado."""
    if not MODO_VISUAL_DISPONIVEL:
        return LEITOR
    if escolha in (LEITOR, VISUAL):
        return escolha
    if leitor_ligado is None:
        leitor_ligado = leitor_de_tela_ligado()
    return LEITOR if leitor_ligado else VISUAL


def rotulo_do_dia(ts, agora=None):
    """"Hoje", "Ontem" ou "02/11/2026": o separador de dia da lista visual."""
    import time
    if not ts:
        return ""
    agora = time.time() if agora is None else agora
    try:
        dia = time.localtime(ts)
    except (OSError, OverflowError, ValueError):
        return ""
    hoje = time.localtime(agora)
    ontem = time.localtime(agora - 86400)
    if (dia.tm_year, dia.tm_yday) == (hoje.tm_year, hoje.tm_yday):
        return "Hoje"
    if (dia.tm_year, dia.tm_yday) == (ontem.tm_year, ontem.tm_yday):
        return "Ontem"
    return time.strftime("%d/%m/%Y", dia)


def quebrar_linhas(texto, largura, medir):
    """Divide o texto em linhas que cabem em `largura`, medida por
    `medir(trecho) -> pixels`. Quebra entre palavras; palavra maior que a
    linha (um link longo) e cortada onde couber. Sempre ao menos uma linha."""
    linhas = []
    for paragrafo in (texto or "").split("\n"):
        atual = ""
        for palavra in paragrafo.split(" "):
            tentativa = palavra if not atual else atual + " " + palavra
            if medir(tentativa) <= largura:
                atual = tentativa
                continue
            if atual:
                linhas.append(atual)
            atual = palavra
            while len(atual) > 1 and medir(atual) > largura:
                corte = len(atual) - 1
                while corte > 1 and medir(atual[:corte]) > largura:
                    corte -= 1
                linhas.append(atual[:corte])
                atual = atual[corte:]
        linhas.append(atual)
    return linhas or [""]


def tamanho_da_letra(base, porcento):
    """Tamanho em pontos da letra para `porcento` do tamanho `base`."""
    try:
        porcento = int(porcento)
    except (TypeError, ValueError):
        porcento = LETRA_NORMAL
    porcento = max(LETRA_NORMAL, min(porcento, 300))
    return round(float(base) * porcento / LETRA_NORMAL, 1)
