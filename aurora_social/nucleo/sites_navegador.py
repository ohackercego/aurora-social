# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""O que o navegador interno lembra de cada site: a exibicao (celular ou
computador), o que a pessoa marcou ou preencheu nos formularios e o usuario e
a senha que ela mandou guardar.

Tudo fica num arquivo da pasta de dados. Valores de campos e senhas sao
cifrados com o DPAPI do Windows (so o mesmo usuario, neste computador, os
le), como as chaves de IA (nucleo/ia/cofre.py). Nada vai no log.
"""
import base64
import hashlib
import json
import logging
import os
import re
from urllib.parse import urlsplit

from aurora_social.nucleo.ia.cofre import _dpapi

log = logging.getLogger("aurora_social.sites")

CELULAR = "celular"
COMPUTADOR = "computador"

# Segundo nivel de dominios nacionais (com.br, co.uk...): ai o "site" tem 3
# partes. Nao e a lista publica de sufixos, mas cobre o uso comum.
_SEGUNDO_NIVEL = {"com", "net", "org", "gov", "edu", "co", "ac", "mil"}


def host_do_site(url):
    """Endereco sem o "www." ("" se nao for http/https)."""
    try:
        partes = urlsplit(url)
    except ValueError:
        return ""
    if partes.scheme.lower() not in ("http", "https"):
        return ""
    host = (partes.hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def dominio_do_site(url):
    """O dominio "de verdade" (trip.uber.com e m.uber.com -> uber.com):
    vale para a exibicao, que e do site todo."""
    host = host_do_site(url)
    if not host or re.fullmatch(r"[\d.]+", host) or ":" in host:
        return host
    rotulos = host.split(".")
    if len(rotulos) >= 3 and rotulos[-2] in _SEGUNDO_NIVEL \
            and len(rotulos[-1]) == 2:
        return ".".join(rotulos[-3:])
    return ".".join(rotulos[-2:])


def caminho_da_pagina(url):
    try:
        return urlsplit(url).path or "/"
    except ValueError:
        return "/"


def _cifrar(texto):
    return base64.b64encode(_dpapi(texto.encode("utf-8"), True)).decode("ascii")


def _decifrar(bruto):
    try:
        return _dpapi(base64.b64decode(bruto), False).decode("utf-8")
    except (OSError, ValueError, AttributeError, TypeError):
        return None


# ---------------------------------------------------- frase-senha (portatil)
# Com a frase ligada, os valores novos usam uma chave tirada da frase (PBKDF2
# + AES-GCM) e levam o prefixo abaixo; os do DPAPI continuam sem prefixo.
# Assim a pasta de dados abre em qualquer computador, desde que se saiba a
# frase. A chave fica tambem guardada pelo DPAPI no computador de origem, e
# la a frase nem e pedida.
_PREFIXO = "p1:"
_ITERACOES = 200_000
FRASE_MINIMA = 8
# chave ja aberta nesta execucao, por arquivo (a frase e pedida uma vez)
_CHAVES_ABERTAS = {}


def frase_valida(frase):
    """'' se a frase serve; senao, o motivo."""
    if len(frase or "") < FRASE_MINIMA:
        return "A frase precisa ter pelo menos %d caracteres." % FRASE_MINIMA
    return ""


def _chave_da_frase(frase, sal):
    return hashlib.pbkdf2_hmac("sha256", frase.encode("utf-8"), sal,
                               _ITERACOES, 32)


def _cifrar_com(chave, texto):
    from Cryptodome.Cipher import AES
    c = AES.new(chave, AES.MODE_GCM)
    cifrado, marca = c.encrypt_and_digest(texto.encode("utf-8"))
    return _PREFIXO + base64.b64encode(
        c.nonce + marca + cifrado).decode("ascii")


def _decifrar_com(chave, bruto):
    try:
        from Cryptodome.Cipher import AES
        dados = base64.b64decode(bruto[len(_PREFIXO):])
        c = AES.new(chave, AES.MODE_GCM, nonce=dados[:16])
        return c.decrypt_and_verify(dados[32:], dados[16:32]).decode("utf-8")
    except (ValueError, KeyError, TypeError):
        return None


class SitesDoNavegador:
    def __init__(self, caminho):
        self.caminho = caminho
        self._chave = _CHAVES_ABERTAS.get(caminho)
        if self._chave is None:
            self._chave = self._chave_do_computador()

    # -- cifra: DPAPI, ou a frase quando ela esta ligada
    def _cab(self):
        cab = self._ler().get("portatil")
        return cab if isinstance(cab, dict) else None

    def portatil_ligado(self):
        return self._cab() is not None

    def bloqueado(self):
        """True se a frase esta ligada e ainda nao foi aberta."""
        return self.portatil_ligado() and self._chave is None

    def _chave_do_computador(self):
        """A chave guardada pelo DPAPI do computador de origem, se este for
        ele (mesma conta do Windows)."""
        cab = self._cab()
        if not cab or not cab.get("chave_local"):
            return None
        bruto = _decifrar(cab["chave_local"])
        if bruto is None:
            return None
        try:
            chave = base64.b64decode(bruto)
        except ValueError:
            return None
        if _decifrar_com(chave, cab.get("teste", "")) != "ok":
            return None
        _CHAVES_ABERTAS[self.caminho] = chave
        return chave

    def desbloquear(self, frase):
        """True se a frase abre; guarda a chave nesta execucao."""
        cab = self._cab()
        if not cab or not isinstance(frase, str) or not frase:
            return False
        try:
            chave = _chave_da_frase(frase, base64.b64decode(cab["sal"]))
        except (KeyError, ValueError, TypeError):
            return False
        if _decifrar_com(chave, cab.get("teste", "")) != "ok":
            return False
        self._chave = chave
        _CHAVES_ABERTAS[self.caminho] = chave
        return True

    def _enc(self, texto):
        """Cifra o valor; None se a frase esta ligada e fechada."""
        if self.portatil_ligado():
            return None if self._chave is None else \
                _cifrar_com(self._chave, texto)
        return _cifrar(texto)

    def _dec(self, bruto):
        if not isinstance(bruto, str):
            return None
        if bruto.startswith(_PREFIXO):
            return None if self._chave is None else \
                _decifrar_com(self._chave, bruto)
        return _decifrar(bruto)

    def _valores(self, dados):
        """Cada valor cifrado do arquivo: (dicionario, chave) de onde mora."""
        for por_pagina in dados.get("campos", {}).values():
            for pagina in por_pagina.values():
                for k in list(pagina):
                    yield pagina, k
        for contas in dados.get("senhas", {}).values():
            for conta in contas:
                for k in ("u", "s"):
                    if k in conta:
                        yield conta, k

    def _converter(self, dados, de, para):
        """Recifra tudo com de(bruto) -> texto e para(texto) -> bruto.
        Devolve (convertidos, perdidos); o que nao abre sai do arquivo."""
        ok = perdidos = 0
        for lugar, k in list(self._valores(dados)):
            texto = de(lugar[k])
            if texto is None:
                perdidos += 1
                lugar[k] = None
            else:
                lugar[k] = para(texto)
                ok += 1
        for por_pagina in dados.get("campos", {}).values():
            for pagina in por_pagina.values():
                for k in [k for k, v in pagina.items() if v is None]:
                    del pagina[k]
        for contas in dados.get("senhas", {}).values():
            contas[:] = [c for c in contas
                         if c.get("u") is not None and c.get("s") is not None]
        return ok, perdidos

    def ativar_portatil(self, frase):
        """Passa tudo o que ja foi guardado para a chave da frase, aqui, onde
        o DPAPI ainda abre. Deixa ao lado a copia do arquivo antigo.
        Devolve (convertidos, perdidos)."""
        motivo = frase_valida(frase)
        if motivo:
            raise ValueError(motivo)
        dados = self._ler()
        if dados.get("portatil"):
            raise ValueError("A frase já está ligada.")
        if os.path.exists(self.caminho):
            try:
                with open(self.caminho, "rb") as f, \
                        open(self.caminho + ".antes-da-frase", "wb") as g:
                    g.write(f.read())
            except OSError:
                log.exception("não consegui copiar o arquivo antes da frase")
        sal = os.urandom(16)
        chave = _chave_da_frase(frase, sal)
        convertidos, perdidos = self._converter(
            dados, _decifrar, lambda txt: _cifrar_com(chave, txt))
        cab = {"sal": base64.b64encode(sal).decode("ascii"),
               "teste": _cifrar_com(chave, "ok")}
        try:
            cab["chave_local"] = _cifrar(
                base64.b64encode(chave).decode("ascii"))
        except (TypeError, OSError):
            pass            # sem DPAPI: a frase sera pedida sempre
        dados["portatil"] = cab
        self._gravar(dados)
        self._chave = chave
        _CHAVES_ABERTAS[self.caminho] = chave
        return convertidos, perdidos

    def desativar_portatil(self):
        """Volta ao DPAPI (so deste computador). Precisa da frase aberta.
        Devolve (convertidos, perdidos)."""
        if not self.portatil_ligado():
            return 0, 0
        if self._chave is None:
            raise ValueError("A frase precisa estar aberta.")
        chave = self._chave
        dados = self._ler()
        resultado = self._converter(
            dados,
            lambda b: _decifrar_com(chave, b) if b.startswith(_PREFIXO)
            else _decifrar(b),
            _cifrar)
        dados.pop("portatil", None)
        self._gravar(dados)
        self._chave = None
        _CHAVES_ABERTAS.pop(self.caminho, None)
        return resultado

    # -- arquivo
    def _ler(self):
        try:
            with open(self.caminho, encoding="utf-8") as f:
                dados = json.load(f)
            return dados if isinstance(dados, dict) else {}
        except (OSError, ValueError):
            return {}

    def _gravar(self, dados):
        try:
            tmp = self.caminho + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dados, f)
            os.replace(tmp, self.caminho)
        except OSError:
            log.exception("não consegui gravar as preferências dos sites")

    # -- exibicao (por dominio)
    def exibicao(self, url):
        """"celular", "computador" ou "" (nunca escolheu: o padrao)."""
        v = self._ler().get("exibicao", {}).get(dominio_do_site(url), "")
        return v if v in (CELULAR, COMPUTADOR) else ""

    def definir_exibicao(self, url, modo):
        dom = dominio_do_site(url)
        if not dom:
            return
        dados = self._ler()
        mapa = dados.setdefault("exibicao", {})
        if modo in (CELULAR, COMPUTADOR):
            mapa[dom] = modo
        else:
            mapa.pop(dom, None)
        self._gravar(dados)

    # -- campos de formulario (por site e pagina)
    def campos(self, url):
        """{campo: valor} guardado para esta pagina."""
        host = host_do_site(url)
        bruto = self._ler().get("campos", {}).get(host, {}).get(
            caminho_da_pagina(url))
        saida = {}
        for chave, valor in (bruto or {}).items():
            texto = self._dec(valor)
            if texto is not None:
                saida[chave] = texto
        return saida

    def guardar_campos(self, url, novos):
        """Junta os campos mexidos pela pessoa aos ja guardados."""
        host = host_do_site(url)
        if not host or not isinstance(novos, dict) or not novos:
            return
        if self.bloqueado():
            return
        dados = self._ler()
        pagina = dados.setdefault("campos", {}).setdefault(
            host, {}).setdefault(caminho_da_pagina(url), {})
        for chave, valor in list(novos.items())[:200]:
            if isinstance(chave, str) and isinstance(valor, str) \
                    and len(valor) <= 5000:
                pagina[chave[:200]] = self._enc(valor)
        self._gravar(dados)

    # -- senhas (por endereco exato)
    def senha_guardada(self, url):
        """(usuario, senha) da ultima conta guardada para este site, ou None."""
        contas = self._ler().get("senhas", {}).get(host_do_site(url)) or []
        if not isinstance(contas, list) or not contas:
            return None
        ultima = contas[-1]
        usuario = self._dec(ultima.get("u", ""))
        senha = self._dec(ultima.get("s", ""))
        if usuario is None or senha is None:
            return None
        return usuario, senha

    def guardar_senha(self, url, usuario, senha):
        host = host_do_site(url)
        if not host or not senha or self.bloqueado():
            return
        dados = self._ler()
        contas = dados.setdefault("senhas", {}).setdefault(host, [])
        contas[:] = [c for c in contas if self._dec(c.get("u", "")) != usuario]
        contas.append({"u": self._enc(usuario), "s": self._enc(senha)})
        dados.get("nunca", {}).pop(host, None)
        self._gravar(dados)

    def nunca_guardar(self, url, valor=True):
        host = host_do_site(url)
        if not host:
            return
        dados = self._ler()
        mapa = dados.setdefault("nunca", {})
        if valor:
            mapa[host] = True
        else:
            mapa.pop(host, None)
        self._gravar(dados)

    def nunca_guarda(self, url):
        return bool(self._ler().get("nunca", {}).get(host_do_site(url)))

    def mesma_senha(self, url, usuario, senha):
        """True se ja ha exatamente esta conta e senha guardadas."""
        contas = self._ler().get("senhas", {}).get(host_do_site(url)) or []
        for c in contas:
            if self._dec(c.get("u", "")) == usuario \
                    and self._dec(c.get("s", "")) == senha:
                return True
        return False

    # -- esquecer
    def apagar_tudo(self):
        """Apaga tudo o que foi guardado, de todos os sites."""
        cab = self._cab()
        try:
            os.remove(self.caminho)
        except FileNotFoundError:
            pass
        except OSError:
            log.exception("não consegui apagar as preferências dos sites")
        if cab:                     # a frase continua ligada, so sem dados
            self._gravar({"portatil": cab})

    def esquecer_site(self, url):
        """Apaga campos, senhas e a recusa de guardar do endereco; a exibicao
        (do dominio) tambem volta ao padrao."""
        host = host_do_site(url)
        dados = self._ler()
        for chave in ("campos", "senhas", "nunca"):
            dados.get(chave, {}).pop(host, None)
        dados.get("exibicao", {}).pop(dominio_do_site(url), None)
        self._gravar(dados)


def definir_pasta_de_downloads(pasta_do_perfil, destino):
    """Grava no perfil do WebView2 a pasta onde ele salva os downloads, sem
    perguntar a cada arquivo. `destino` vazio: volta ao padrao do Windows.
    So vale quando o navegador abre de novo (o Edge reescreve o arquivo ao
    fechar). Devolve True se o arquivo ficou como pedido."""
    arquivo = os.path.join(pasta_do_perfil, "EBWebView", "Default",
                           "Preferences")
    try:
        os.makedirs(os.path.dirname(arquivo), exist_ok=True)
        try:
            with open(arquivo, encoding="utf-8") as f:
                prefs = json.load(f)
            if not isinstance(prefs, dict):
                prefs = {}
        except (OSError, ValueError):
            prefs = {}
        baixar = prefs.setdefault("download", {})
        salvar = prefs.setdefault("savefile", {})
        if destino:
            os.makedirs(destino, exist_ok=True)
            baixar["default_directory"] = destino
            baixar["prompt_for_download"] = False
            salvar["default_directory"] = destino
        else:
            for dic, chave in ((baixar, "default_directory"),
                               (baixar, "prompt_for_download"),
                               (salvar, "default_directory")):
                dic.pop(chave, None)
        temporario = arquivo + ".tmp"
        with open(temporario, "w", encoding="utf-8") as f:
            json.dump(prefs, f)
        os.replace(temporario, arquivo)
        return True
    except OSError:
        log.exception("não consegui gravar a pasta de downloads do navegador")
        return False
