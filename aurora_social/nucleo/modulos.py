# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Os modulos do Aurora Social: o que a pessoa pode escolher instalar.

O nucleo (janela, banco, configuracoes, som e fala) sempre vai. Cada modulo
junta o que um servico ou um recurso pesado precisa. Esta lista e a fonte
unica: o instalador monta as caixas de escolha a partir dela e o programa
pergunta `instalado("whatsapp")` antes de mostrar um menu ou ligar um
servico. So o projeto define modulos; nao ha modulo de terceiros.

Um modulo conta como instalado quando TODAS as suas pecas (`pecas`, nomes
de pacotes ou de modulos Python) podem ser encontradas, e quando os modulos
de que ele depende tambem estao instalados. A busca nao importa nada, entao
e rapida e nao carrega as bibliotecas pesadas.

Sem wx nem rede.
"""
import importlib.util
import logging
import os
import sys
from collections import namedtuple

log = logging.getLogger("aurora_social.modulos")

Modulo = namedtuple("Modulo", "codigo nome descricao depende pecas aviso binarios",
                    defaults=("", ()))

# A ordem e a das caixas do instalador. As chamadas ficam em modulos a parte
# porque ha quem nao as use. O motor das chamadas do WhatsApp vem dentro da
# DLL do neonize e nao sai dela; o que sai e o codigo Python e o livekit.
MODULOS = (
    Modulo("whatsapp", "WhatsApp",
           "Conversar pelo WhatsApp: mensagens, grupos, canais e status.",
           (), ("neonize", "aurora_social.provedores.whatsapp")),
    Modulo("chamadas_whatsapp", "Chamadas do WhatsApp",
           "Ligar e atender chamadas de voz e vídeo do WhatsApp, em grupo e "
           "por link, com cancelamento de eco.",
           ("whatsapp",),
           ("aurora_social.provedores.chamadas_whatsapp", "livekit")),
    Modulo("telegram", "Telegram",
           "Conversar pelo Telegram: mensagens, grupos, canais e robôs.",
           (), ("telethon", "aurora_social.provedores.telegram")),
    Modulo("signal", "Signal",
           "Conversar pelo Signal: mensagens, grupos, anexos e reações.",
           (), ("aurora_social.provedores.signal",), "",
           ("presage-bridge", "libcrypto-4-x64")),
    Modulo("chamadas_telegram", "Chamadas e chat de voz do Telegram",
           "Ligar e atender chamadas do Telegram e entrar nos chats de voz.",
           ("telegram",),
           ("aurora_social.provedores.chamadas_telegram",
            "aurora_social.provedores.chat_de_voz_telegram", "pytgcalls")),
    Modulo("discord", "Discord (experimental)",
           "Conversar pelo Discord pela sua própria conta: servidores, "
           "canais de texto e voz, DMs e entrada em canais de voz.",
           (), ("aurora_social.provedores.discord", "discord"),
           "AVISO: o Discord proíbe automação de contas de usuário "
           "(self-bots). Este módulo usa a sua conta com o seu token e "
           "o risco de suspensão é de quem ativa."),
    Modulo("teams", "Microsoft Teams",
           "Conversar pelo Teams: chats, equipes, canais e mensagens. "
           "Usa a CLI oficial teams-cli (instalada automaticamente).",
           (), ("aurora_social.provedores.teams",), "", ("teams",)),
    Modulo("meet", "Google Meet",
           "Criar, agendar e participar de reuniões do Google Meet, com "
           "chamada de áudio pelo navegador.",
           (), ("aurora_social.provedores.meet",)),
    Modulo("imagem_video", "Imagem e vídeo (OpenCV)",
           "Ler código QR (arquivo e câmera), preparar fotos de perfil e de "
           "grupo, mostrar o vídeo das chamadas e descrever vídeos com IA.",
           (), ("cv2",),
           "Este módulo é compartilhado entre o WhatsApp e o Telegram: sem "
           "ele, os dois perdem a leitura de QR, a troca de foto de perfil e "
           "de grupo, o vídeo das chamadas e a descrição de vídeo por IA."),
)

_POR_CODIGO = {m.codigo: m for m in MODULOS}

# Substitui a busca real (testes e simulacao de pacotes menores). None = busca.
_forcados = None


def codigos():
    return [m.codigo for m in MODULOS]


def modulo(codigo):
    return _POR_CODIGO[codigo]


def definir_instalados(codigos_instalados):
    """Testes e simulacao: so estes modulos contam como instalados. None
    volta a busca de verdade. As dependencias continuam valendo."""
    global _forcados
    if codigos_instalados is None:
        _forcados = None
        return
    desconhecidos = set(codigos_instalados) - set(_POR_CODIGO)
    if desconhecidos:
        raise KeyError(sorted(desconhecidos))
    _forcados = set(codigos_instalados)


def _peca_existe(nome):
    try:
        return importlib.util.find_spec(nome) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def _raizes_do_programa():
    """Onde procurar os executaveis que vem junto: a pasta do programa (a
    que tem o `aurora_social/`) e a pasta temporaria do PyInstaller."""
    raizes = []
    try:
        import aurora_social
        raizes.append(os.path.dirname(os.path.dirname(
            os.path.abspath(aurora_social.__file__))))
    except Exception:
        pass
    mp = getattr(sys, "_MEIPASS", "")
    if mp:
        raizes.append(mp)
    return raizes


def _binario_existe(nome):
    """True se o executavel `nome` (com ou sem .exe) esta na pasta do
    programa, em aurora_social/provedores/bin ou no PATH do sistema (a CLI
    do Teams, por exemplo, e instalada externamente pelo pipx/uv tool).

    Os mesmos lugares em que o provedor procura o presage-bridge."""
    alvos = (nome, nome + ".exe", nome + ".dll") if os.name == "nt" else (nome,)
    for raiz in _raizes_do_programa():
        for sub in ("", os.path.join("aurora_social", "provedores", "bin")):
            for alvo in alvos:
                if os.path.isfile(os.path.join(raiz, sub, alvo)):
                    return True
    import shutil
    return any(shutil.which(a) for a in alvos)


def _proprio_presente(m):
    if _forcados is not None:
        return m.codigo in _forcados
    if not all(_peca_existe(p) for p in m.pecas):
        return False
    # executaveis que vem junto (o presage-bridge do Signal): o modulo so
    # conta como instalado se o binario tambem estiver na pasta.
    return all(_binario_existe(b) for b in getattr(m, "binarios", ()))


def instalado(codigo):
    """True se o modulo e os de que ele depende estao instalados."""
    m = _POR_CODIGO.get(codigo)
    if m is None:
        return False
    return _proprio_presente(m) and all(instalado(d) for d in m.depende)


def instalados():
    return [m.codigo for m in MODULOS if instalado(m.codigo)]


def faltando(codigo):
    """Os modulos que faltam para `codigo` funcionar (ele mesmo, se for o
    caso, e os de que depende), na ordem das caixas. Vazio se esta tudo."""
    m = _POR_CODIGO[codigo]
    falta = []
    for d in m.depende:
        for c in faltando(d):
            if c not in falta:
                falta.append(c)
    if not _proprio_presente(m) and codigo not in falta:
        falta.append(codigo)
    return falta


def aviso_de_remocao(codigo):
    """O que a pessoa precisa saber antes de remover o modulo ("" se nada)."""
    return _POR_CODIGO[codigo].aviso


def aviso_de_ausente(codigo):
    """A frase para quem tenta usar algo de um modulo que nao instalou."""
    nomes = [_POR_CODIGO[c].nome for c in faltando(codigo)]
    if not nomes:
        return ""
    if len(nomes) == 1:
        quem = f"do módulo {nomes[0]}, que não está instalado"
        marcar = "o módulo"
    else:
        quem = ("dos módulos " + ", ".join(nomes[:-1]) + " e " + nomes[-1]
                + ", que não estão instalados")
        marcar = "os módulos"
    return (f"Isto precisa {quem}. Para instalar, execute o instalador do "
            f"Aurora Social de novo e marque {marcar}.")
