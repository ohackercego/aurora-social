"""Os bots de descricao, transcricao e traducao (Telegram e WhatsApp), que
aparecem nas listas de provedores: os de descrever e transcrever (e a Meta AI,
pela conta do WhatsApp) nas listas de audio, imagem e video; o tradutor na de
traducao. Ficam na ordem que a pessoa
escolher junto com os provedores de IA. Sem wx.

Na lista (`ia_ordem[tarefa]`) cada um tem uma chave com prefixo "bot:";
estar marcado na lista e o que o liga. O @nome e o numero dos bots ficam nas
opcoes (config.py), em OPCAO_DO_BOT. OPCAO_LIGA guarda as antigas opcoes
"Tentar primeiro por...", so lidas na migracao."""
from aurora_social.nucleo.ia import catalogo

TELEGRAM, WHATSAPP = "bot:telegram", "bot:whatsapp"
TRADUCAO = "bot:traducao"
META = "bot:meta"           # a Meta AI: sem @nome nem numero, usa a conta
CHAVES = (TELEGRAM, WHATSAPP, META, TRADUCAO)
NOMES = {TELEGRAM: "Bot do Telegram", WHATSAPP: "Bot do WhatsApp",
         META: "Meta AI (pela conta do WhatsApp)",
         TRADUCAO: "Bot tradutor do Telegram (só traduz)"}
OPCAO_LIGA = {TELEGRAM: "ia_bot_primeiro", WHATSAPP: "ia_bot_whatsapp_primeiro",
              META: "ia_meta_primeiro", TRADUCAO: "ia_bot_traduzir"}
# a opcao que guarda o @nome (ou o numero) de cada bot
OPCAO_DO_BOT = {TELEGRAM: "ia_bot_nome", WHATSAPP: "ia_bot_whatsapp_numero",
                TRADUCAO: "ia_bot_traducao_nome"}
TAREFAS = (catalogo.AUDIO, catalogo.IMAGEM, catalogo.VIDEO)
TAREFAS_DE = {TELEGRAM: TAREFAS, WHATSAPP: TAREFAS, META: TAREFAS,
              TRADUCAO: (catalogo.TRADUCAO,)}


def e_externo(chave):
    return chave in NOMES


def da_tarefa(tarefa):
    """[(chave, nome)] dos que fazem a tarefa."""
    return [(c, NOMES[c]) for c in CHAVES if tarefa in TAREFAS_DE[c]]


def migrar(ordens, ligado, chaves=(TELEGRAM, WHATSAPP, META)):
    """Quem ja estava ligado nas opcoes (antes de os bots irem para as
    listas) entra na frente da lista de cada tarefa, como era. `ligado(chave)`
    diz se a opcao esta marcada; `chaves` e quais bots olhar. Devolve o
    dicionario novo, ou None se nada muda."""
    novo = {t: list(v) for t, v in (ordens or {}).items()}
    mudou = False
    for tarefa in catalogo.TAREFAS:
        lista = novo.get(tarefa, [])
        entrar = [c for c, _ in da_tarefa(tarefa)
                  if c in chaves and ligado(c) and c not in lista]
        if entrar:
            novo[tarefa] = entrar + lista
            mudou = True
    return novo if mudou else None
