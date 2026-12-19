# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Quais provedores existem, o que cada um aceita e os limites. Uma tabela
so: a configuracao, o servico e o menu das mensagens leem dela."""
from dataclasses import dataclass

# As tarefas que a pessoa liga, cada uma com o seu provedor
AUDIO, IMAGEM, VIDEO, PDF = "audio", "imagem", "video", "pdf"
TEXTO = "texto"             # redigir, resumir e corrigir textos (sem midia)
TRADUCAO = "traducao"       # traduzir textos (os mesmos provedores do texto)
TAREFAS = (AUDIO, IMAGEM, VIDEO, PDF, TEXTO, TRADUCAO)
NOMES_DE_TAREFA = {AUDIO: "Transcrição de voz e áudio",
                   IMAGEM: "Descrição de imagens e figurinhas",
                   VIDEO: "Descrição de vídeos",
                   PDF: "PDF em texto acessível",
                   TEXTO: "Redigir, resumir e corrigir textos",
                   TRADUCAO: "Traduzir textos"}
# O que a midia e para o provedor: figurinha e imagem
GENEROS = ("audio", "imagem", "figurinha", "video", "pdf")
TAREFA_DO_GENERO = {"audio": AUDIO, "imagem": IMAGEM, "figurinha": IMAGEM,
                    "video": VIDEO, "pdf": PDF}


@dataclass(frozen=True)
class Provedor:
    chave: str
    nome: str
    modelo: str                 # modelo padrao (a pessoa pode trocar)
    capacidades: frozenset      # audio, imagem, pdf, video
    url_chave: str
    url_privacidade: str
    modelo_transcricao: str = ""    # endpoint proprio de transcricao
    # outros modelos, na ordem, para o modo automatico: se o padrao nao
    # existir mais ou o limite do uso acabar, tenta o proximo
    alternativos: tuple = ()


PROVEDORES = {
    "gemini": Provedor(
        "gemini", "Google Gemini", "gemini-3.8-flash",
        frozenset({"texto", "audio", "imagem", "pdf", "video"}),
        "https://aistudio.google.com/api-keys",
        "https://ai.google.dev/gemini-api/terms",
        alternativos=("gemini-3.6-flash", "gemini-3.5-flash-lite")),
    "openai": Provedor(
        "openai", "OpenAI", "gpt-6-luna",
        frozenset({"texto", "audio", "imagem", "pdf"}),
        "https://platform.openai.com/api-keys",
        "https://developers.openai.com/api/docs/guides/your-data",
        modelo_transcricao="gpt-transcribe"),
    "claude": Provedor(
        "claude", "Claude (Anthropic)", "claude-haiku-5-5",
        frozenset({"texto", "imagem", "pdf"}),
        "https://console.anthropic.com/settings/keys",
        "https://www.anthropic.com/legal/privacy"),
    "groq": Provedor(
        "groq", "Groq", "qwen/qwen3.8-27b", frozenset({"texto", "audio", "imagem"}),
        "https://console.groq.com/keys", "https://groq.com/privacy-policy",
        modelo_transcricao="whisper-large-v3-turbo"),
    "mistral": Provedor(
        "mistral", "Mistral", "mistral-small-latest",
        frozenset({"texto", "audio", "imagem"}),
        "https://console.mistral.ai/api-keys",
        "https://legal.mistral.ai/terms/privacy-policy",
        modelo_transcricao="voxtral-mini-latest"),
    "openrouter": Provedor(
        "openrouter", "OpenRouter", "google/gemini-3.5-flash-lite",
        frozenset({"texto", "imagem", "pdf"}), "https://openrouter.ai/settings/keys",
        "https://openrouter.ai/privacy"),
    # qualquer servico que fale o dialeto de chat da OpenAI (DeepSeek, Together,
    # Fireworks, Ollama, LM Studio...): o endereco e o modelo vem da pessoa
    "personalizado": Provedor(
        "personalizado", "Provedor personalizado (compatível com OpenAI)", "",
        frozenset({"texto", "imagem"}), "", ""),
}
PERSONALIZADO = "personalizado"

# O detalhe das descricoes
PERFIS = (("curto", "Curto: um parágrafo"),
          ("medio", "Médio: dois ou três parágrafos"),
          ("detalhado", "Detalhado e organizado"))

# Maior arquivo quando nao se sabe para qual provedor vai (tudo embutido num
# pedido so). Cada provedor tem o seu limite, em ia/limites.py
LIMITE_BYTES = {"audio": 14 * 1024 * 1024, "imagem": 14 * 1024 * 1024,
                "figurinha": 14 * 1024 * 1024, "video": 14 * 1024 * 1024,
                "pdf": 14 * 1024 * 1024}


def limite_bytes(genero, provedor=""):
    """O maior arquivo desse tipo que o provedor recebe: o da documentacao
    dele, ou menos se ele ja recusou um arquivo menor (ia/limites.py)."""
    if provedor in PROVEDORES or provedor == "meta":
        from aurora_social.nucleo.ia import limites
        return limites.limite(provedor, genero)[0]
    return LIMITE_BYTES[genero]


# Maior resposta guardada e orcamento pedido ao provedor
MAX_CARACTERES = {"audio": 50_000, "imagem": 12_000, "figurinha": 12_000,
                  "video": 12_000, "pdf": 100_000, "texto": 20_000}
MAX_TOKENS = {"audio": 8000, "imagem": 1800, "figurinha": 1200,
              "video": 2200, "pdf": 16000, "texto": 4000}
# O tom ao redigir (chave, o que a pessoa le) e os idiomas da traducao (nome
# em ingles, que vai ao provedor, e o que a pessoa le)
TONS = (("natural", "Natural, no tom da conversa"),
        ("amigavel", "Amigável e simpático"),
        ("formal", "Formal e educado"),
        ("direto", "Direto e objetivo"),
        ("descontraido", "Descontraído, com leveza"))
IDIOMAS = (("Brazilian Portuguese", "Português do Brasil"),
           ("English", "Inglês"), ("Spanish", "Espanhol"),
           ("French", "Francês"), ("German", "Alemão"),
           ("Italian", "Italiano"))
# Como achar o botao de um idioma num bot tradutor que pede para escolher:
# grupos de pedacos (sem acento, em minusculas) que tem de aparecer todos no
# nome do botao; vale o primeiro grupo que algum botao satisfaz. Os nomes
# vem em portugues, espanhol e ingles, e a bandeira tambem serve.
PADROES_DE_BOTAO = {
    "Brazilian Portuguese": (
        ("portugu", "brasil"), ("portugu", "brazil"), ("portugu",),
        ("brasil",), ("brazil",), ("\U0001f1e7\U0001f1f7",)),
    "English": (("ingl",), ("english",), ("\U0001f1fa\U0001f1f8",),
                ("\U0001f1ec\U0001f1e7",)),
    "Spanish": (("espan",), ("spanish",), ("castell",),
                ("\U0001f1ea\U0001f1f8",)),
    "French": (("franc",), ("french",), ("\U0001f1eb\U0001f1f7",)),
    "German": (("alem",), ("german",), ("deutsch",),
               ("\U0001f1e9\U0001f1ea",)),
    "Italian": (("ital",), ("\U0001f1ee\U0001f1f9",)),
}


def _sem_acento(texto):
    import unicodedata
    base = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in base if not unicodedata.combining(c)).lower()


def botao_do_idioma(rotulos, idioma):
    """(linha, coluna) do botao do `idioma` (nome em ingles, como em
    IDIOMAS) entre os `rotulos` (lista de linhas de textos de botao), ou
    None se nenhum serve."""
    for grupo in PADROES_DE_BOTAO.get(idioma, ()):
        for i, linha in enumerate(rotulos):
            for j, texto in enumerate(linha):
                if all(p in _sem_acento(texto) for p in grupo):
                    return i, j
    return None


# Mais que isso do texto da pessoa ou da conversa nao viaja (fica o final)
MAX_ENTRADA_TEXTO = 24_000
MAX_RESPOSTA_BYTES = 8 * 1024 * 1024


def capacidade(genero):
    """O que o provedor precisa aceitar para esse genero de midia."""
    return "imagem" if genero == "figurinha" else genero


def video_nativo(provedor):
    """O provedor recebe o video inteiro (so o Gemini); os outros veem os
    quadros do video, como uma imagem."""
    return provedor in PROVEDORES and "video" in \
        PROVEDORES[provedor].capacidades


def aceita(provedor, genero):
    if provedor not in PROVEDORES:
        return False
    if genero == "video":
        # quem le imagens descreve o video por quadros
        return video_nativo(provedor) or "imagem" in \
            PROVEDORES[provedor].capacidades
    return capacidade(genero) in PROVEDORES[provedor].capacidades


def provedores_da_tarefa(tarefa):
    """[(chave, nome)] dos provedores que fazem a tarefa."""
    genero = {AUDIO: "audio", IMAGEM: "imagem", VIDEO: "video",
              PDF: "pdf", TEXTO: "texto", TRADUCAO: "texto"}[tarefa]
    return [(p.chave, p.nome) for p in PROVEDORES.values()
            if aceita(p.chave, genero)]


# Modelos que o provedor aposentou, com o substituto recomendado por ele.
# Quem escolheu um destes a mao tem o nome guardado na configuracao e, sem
# esta traducao, continuaria pedindo um modelo que nao existe mais. A
# configuracao da pessoa nao e reescrita: o nome guardado e interpretado
# aqui, na hora de usar. Casamento exato (sem prefixo): "gpt-4o-mini" nao
# pode capturar "gpt-4o-mini-transcribe" nem modelo de outro provedor.
# Proxima aposentadoria e so acrescentar linhas.
MODELOS_APOSENTADOS = {
    # OpenAI: serie GPT-4 fora da API em 14/01/2027, substituto gpt-6-luna
    "openai": {
        "gpt-4o": "gpt-6-luna",
        "gpt-4o-2024-08-06": "gpt-6-luna",
        "gpt-4o-2024-11-20": "gpt-6-luna",
        "gpt-4o-mini": "gpt-6-luna",
        "gpt-4o-mini-2024-07-18": "gpt-6-luna",
        "gpt-4.1": "gpt-6-luna",
        "gpt-4.1-2025-04-14": "gpt-6-luna",
        "gpt-4.1-mini": "gpt-6-luna",
        "gpt-4.1-mini-2025-04-14": "gpt-6-luna",
    },
}


def _escolhido(provedor, modelos):
    """O modelo guardado na configuracao, ja traduzido se aposentado."""
    escolhido = (modelos or {}).get(provedor, "").strip()
    aposentados = MODELOS_APOSENTADOS.get(provedor, {})
    return aposentados.get(escolhido.lower(), escolhido)


def cadeia_de_modelos(provedor, modelos):
    """Os modelos a tentar, em ordem: so o escolhido pela pessoa, ou (modo
    automatico, campo vazio) o padrao e depois os alternativos."""
    escolhido = _escolhido(provedor, modelos)
    p = PROVEDORES[provedor]
    if escolhido:
        return [escolhido]
    return [p.modelo, *p.alternativos]


def modelo_de(provedor, modelos):
    """O modelo que vale: o escolhido pela pessoa ou o padrao."""
    return _escolhido(provedor, modelos) or PROVEDORES[provedor].modelo
