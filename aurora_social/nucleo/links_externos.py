# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O que um link do Telegram ou do WhatsApp pede para o Aurora Social fazer.

Sem wx nem rede. `interpretar` devolve um dicionario, ou None para o que nao
e destes servicos (ou que o Aurora Social nao sabe abrir): esse segue para o
navegador. Chaves:
  servico   "telegram" ou "whatsapp"
  acao      "entrar" (grupo ou canal por convite), "usuario" (Telegram: uma
            pessoa, robo, grupo ou canal pelo @), "telefone" (WhatsApp, ou Telegram por
            tg://resolve?phone=) ou
            "chamada" (WhatsApp: entrar numa chamada por link)
  convite   "entrar": a acao no formato de nucleo.grupo e do provedor
  usuario, start, startapp, app, texto   "usuario"; start e startapp ficam
            None quando o link nao os traz (startapp pode vir vazio)
  telefone, texto   "telefone"
  codigo, video     "chamada" (WhatsApp: call.whatsapp.com/voice|video/CODIGO)
"""
import re
from urllib.parse import parse_qs, unquote, urlsplit

from aurora_social.nucleo import grupo as ng

HOSTS_TELEGRAM = {"t.me", "www.t.me", "telegram.me", "www.telegram.me"}
HOSTS_WHATSAPP_CONVERSA = {"wa.me", "www.wa.me", "api.whatsapp.com",
                           "web.whatsapp.com", "www.whatsapp.com"}
HOSTS_WHATSAPP_CONVITE = {"chat.whatsapp.com", "whatsapp.com",
                          "www.whatsapp.com"}
HOST_WHATSAPP_CHAMADA = "call.whatsapp.com"
RE_CODIGO_DE_CHAMADA = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
# caminhos de t.me que nao sao o @ de ninguem
RESERVADOS = {"joinchat", "addstickers", "addemoji", "share", "proxy", "socks",
              "login", "setlanguage", "addtheme", "bg", "boost", "iv",
              "invoice", "contact", "c", "s", "m", "giftcode", "confirmphone",
              "addlist", "nft"}
RE_USUARIO = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
RE_APP = re.compile(r"^[A-Za-z0-9_]{1,64}$")
RE_CONVITE = re.compile(r"^[A-Za-z0-9_-]{10,}$")
LIMITE = 4096


def _um(q, chave):
    """O valor do parametro; None se o link nao o traz."""
    valores = q.get(chave)
    return valores[0] if valores else None


def _convite_telegram(codigo):
    if not RE_CONVITE.match(codigo or ""):
        return None
    return {"servico": "telegram", "acao": "entrar",
            "convite": {"tipo": "entrar", "modo": "convite", "codigo": codigo,
                        "rotulo": "Entrar no grupo ou canal (convite)"}}


def _usuario(usuario, q, app=""):
    if not RE_USUARIO.match(usuario or "") or usuario.lower() in RESERVADOS:
        return None
    if app and not RE_APP.match(app):
        app = ""
    return {"servico": "telegram", "acao": "usuario", "usuario": usuario,
            "start": _um(q, "start"), "startapp": _um(q, "startapp"),
            "app": app, "texto": _um(q, "text") or ""}


def _telegram_web(partes, q):
    if not partes:
        return None
    primeiro = partes[0]
    if primeiro.startswith("+"):
        return _convite_telegram(primeiro[1:])
    if primeiro == "joinchat" and len(partes) > 1:
        return _convite_telegram(partes[1])
    # t.me/robo/aplicativo; t.me/canal/123 e o link de uma postagem
    segundo = partes[1] if len(partes) > 1 else ""
    return _usuario(primeiro, q, "" if segundo.isdigit() else segundo)


def _telegram_tg(host, q):
    if host == "join":
        return _convite_telegram(_um(q, "invite"))
    if host == "resolve":
        if not _um(q, "domain") and _um(q, "phone"):
            # tg://resolve?phone=: a pessoa pelo telefone (so acha quem esta
            # nos contatos da conta)
            return _telefone(_um(q, "phone"), q, "telegram")
        return _usuario(_um(q, "domain"), q, _um(q, "appname") or "")
    return None


def _telefone(numero, q, servico="whatsapp"):
    digitos = re.sub(r"\D", "", numero or "")
    if not 8 <= len(digitos) <= 15:
        return None
    return {"servico": servico, "acao": "telefone", "telefone": digitos,
            "texto": _um(q, "text") or ""}


def _chamada_por_link(partes):
    """call.whatsapp.com/voice/CODIGO ou /video/CODIGO."""
    if len(partes) != 2 or partes[0] not in ("voice", "video") or \
            not RE_CODIGO_DE_CHAMADA.match(partes[1]):
        return None
    return {"servico": "whatsapp", "acao": "chamada", "codigo": partes[1],
            "video": partes[0] == "video"}


def _convite_do_codigo(codigo, canal=False):
    """Convite de grupo (ou de canal) a partir so do codigo."""
    codigo = (codigo or "").strip()
    if canal:
        if not re.fullmatch(r"[A-Za-z0-9_-]{10,64}", codigo):
            return None
        convite = {"codigo": codigo, "modo": "canal"}
    else:
        if not re.fullmatch(r"[A-Za-z0-9]{10,64}", codigo):
            return None
        convite = {"codigo": codigo}
    return {"servico": "whatsapp", "acao": "entrar", "convite": convite}


def _whatsapp_app(host, partes, q):
    """Links whatsapp://. A pagina de convite do navegador ("Continuar para
    o chat") abre whatsapp://chat?code=CODIGO; canais, whatsapp://channel/
    CODIGO; e o de conversa, whatsapp://send?phone=."""
    if host == "send":
        return _telefone(_um(q, "phone"), q)
    if host == "chat":
        return _convite_do_codigo(_um(q, "code"))
    if host == "channel":
        return _convite_do_codigo(partes[0] if partes else _um(q, "code"),
                                  canal=True)
    return None


def _whatsapp_web(host, partes, q, url):
    if host == HOST_WHATSAPP_CHAMADA:
        return _chamada_por_link(partes)
    if host in HOSTS_WHATSAPP_CONVITE and (
            host == "chat.whatsapp.com" or partes[:1] == ["channel"]):
        convite = ng.acao_do_link(url)
        return {"servico": "whatsapp", "acao": "entrar", "convite": convite} \
            if convite else None
    if host not in HOSTS_WHATSAPP_CONVERSA:
        return None
    if partes[:1] == ["accept"]:        # api.whatsapp.com/accept?code=CODIGO
        return _convite_do_codigo(_um(q, "code"))
    if host in ("wa.me", "www.wa.me"):
        return _telefone(partes[0], q) if partes else None
    if partes[:1] == ["send"]:
        return _telefone(_um(q, "phone"), q)
    return None


def interpretar(url):
    url = (url or "").strip()
    if not url or len(url) > LIMITE:
        return None
    try:
        partes_url = urlsplit(url)
    except ValueError:
        return None
    esquema = partes_url.scheme.lower()
    host = (partes_url.hostname or "").lower()
    q = parse_qs(partes_url.query, keep_blank_values=True)
    partes = [unquote(p) for p in partes_url.path.split("/") if p]
    if esquema == "tg":
        return _telegram_tg(host, q)
    if esquema == "whatsapp":
        return _whatsapp_app(host, partes, q)
    if esquema not in ("http", "https"):
        return None
    if host in HOSTS_TELEGRAM:
        return _telegram_web(partes, q)
    return _whatsapp_web(host, partes, q, url)


def resumo_para_log(url):
    """O endereco sem o que identifica alguem: so o servico e o formato
    (esquema, host, se tem caminho e se tem parametros)."""
    try:
        from urllib.parse import urlsplit
        p = urlsplit(str(url or "").strip())
    except ValueError:
        return "endereço ilegível"
    return "esquema %s, host %s, %s, %s" % (
        p.scheme or "(nenhum)", p.netloc or "(nenhum)",
        "com caminho" if p.path.strip("/") else "sem caminho",
        "com parâmetros" if p.query else "sem parâmetros")


def motivo_de_nao_achar(erro):
    """Por que o @usuario de um link nao foi achado, em uma frase para dizer
    em voz alta. O erro vem do Telethon (ou de outro lugar); a classe diz o
    que houve."""
    nome = type(erro).__name__
    if nome in ("UsernameNotOccupiedError", "ValueError"):
        return ("Esse nome não existe: o robô ou canal pode ter sido apagado "
                "ou trocado de nome.")
    if nome == "UsernameInvalidError":
        return "O nome do link não é um nome válido do Telegram."
    if nome == "FloodWaitError":
        segundos = getattr(erro, "seconds", 0)
        return ("O Telegram pediu para esperar%s antes de buscar de novo." %
                (" %d segundos" % segundos if segundos else ""))
    if nome in ("TimeoutError", "ConnectionError", "RuntimeError"):
        return "O Telegram não respondeu. Tente de novo em instantes."
    return ""
