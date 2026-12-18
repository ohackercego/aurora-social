# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor Microsoft Teams usando a CLI Rust oficial (rvben/teams-cli).

A CLI é um processo externo independente: este provedor NUNCA reescreve,
copia ou reaproveita o código dela. Toda a comunicação é por subprocesso
com ``--output json`` (o contrato do ``teams schema``, CLI Spec v0.3).

O que a CLI (2026) efetivamente suporta, segundo o ``teams capabilities``:
  contas pessoais e institucionais, identidade, equipes, canais, conversas
  privadas e em grupo, mensagens (chat e canal), busca de pessoas, envio e TUI.
  NÃO suporta: chamadas de áudio/vídeo e compartilhamento de tela (exigem
  APIs de bot/aplicação), contas pessoais via Graph, nem administração de
  tenant. As chamadas ficam de fora e a interface avisa.

Configuração (uma vez, fora do app ou pela janela do Teams):
    teams init                  # escolhe conta pessoal ou institucional
    teams auth login            # login delegado (navegador ou device-code)
    teams auth login --channel-history   # histórico de canais (admin consent)
Depois disso o Aurora Social reusa a sessão salva pela própria CLI (ela
guarda as credenciais no cofre do sistema operacional).
"""

import json
import logging
import os
import shutil
import subprocess
import threading
import webbrowser
from pathlib import Path

from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.modelos import Conversa, Mensagem
from aurora_social.provedores.base import Provedor

log = logging.getLogger("aurora_social.provedores.teams")

# Sem janela de console no Windows: é uma chamada que roda em segundo plano.
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _encontrar_cli():
    """Localiza o executável da CLI (PATH, pipx/uvx ou pasta do app)."""
    for nome in ("teams.exe", "teams-cli.exe", "teams", "teams-cli"):
        achado = shutil.which(nome)
        if achado:
            return achado
    base = Path(__file__).resolve().parent
    for candidato in (base / "bin" / "teams.exe", base / "bin" / "teams",
                      Path.home() / ".local" / "bin" / "teams.exe",
                      Path.home() / ".local" / "bin" / "teams"):
        if candidato.is_file():
            return str(candidato)
    return ""


def _json_de_saida(texto):
    """A CLI emite JSON quando o stdout é um pipe; se vier texto, devolve
    None em vez de estourar."""
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return json.loads(texto)
    except ValueError:
        return None


class ProvedorTeams(Provedor):
    """Microsoft Teams pela CLI oficial (subprocesso JSON)."""

    servico = "teams"

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 cli="", perfil="", motor=None):
        super().__init__(conta, barramento, banco, pedir)
        self.pasta_sessoes = pasta_sessoes or "."
        self._cli = cli or _encontrar_cli()
        self._perfil = perfil
        # MotorNavegador compartilhado com o Meet (Chrome oculto + CDP): a
        # chamada do Teams é a página real dele no navegador.
        self.motor = motor
        self._rodando = False
        self._thread = None
        self._lock = threading.Lock()
        self._conversas = {}       # id -> Conversa (chats e canais)
        self._eu = ""

    # ------------------------------------------------------------ processo
    def _comando(self, *args):
        cmd = [self._cli, "--output", "json", "--quiet"]
        if self._perfil:
            cmd += ["--profile", self._perfil]
        return cmd + [str(a) for a in args]
    def _rodar(self, *args, timeout=120):
        """Executa a CLI e devolve o JSON da saída (None em erro)."""
        if not self._cli or not os.path.isfile(self._cli):
            log.error("CLI do Teams não encontrada: %r", self._cli)
            return None
        try:
            r = subprocess.run(
                self._comando(*args),
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, creationflags=_SEM_JANELA,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("teams %s falhou: %s", " ".join(str(a) for a in args), exc)
            return None
        dados = _json_de_saida(r.stdout)
        if r.returncode != 0:
            # erro estruturado da CLI: kind + mensagem estáveis
            erro = dados or {}
            log.warning("teams %s saiu %s: %s", " ".join(str(a) for a in args), r.returncode,
                        (erro.get("message") or r.stderr or "")[:300])
            return None
        return dados

    # ------------------------------------------------------ ciclo de vida
    def iniciar(self):
        if self._rodando:
            return
        self._rodando = True
        self._thread = threading.Thread(target=self._acompanhar,
                                       name="teams-%s" % self.conta.id,
                                       daemon=True)
        self._thread.start()

    # ------------------------------------------------- sessao e perfis
    def status_da_sessao(self):
        """Mapa da sessão (backend, configurado, perfil…), como a CLI informa."""
        return self._rodar("auth", "status") or {}

    def perfis(self):
        return _lista(self._rodar("profile", "list"), "profiles")

    def usar_perfil(self, nome):
        return self._rodar("profile", "use", nome) is not None

    def remover_perfil(self, nome):
        return self._rodar("profile", "remove", nome) is not None

    def configuracao(self):
        return self._rodar("config", "show") or {}

    def caminho_da_configuracao(self):
        dados = self._rodar("config", "path")
        if isinstance(dados, dict):
            return dados.get("path") or ""
        return str(dados or "")

    def capacidades(self):
        return self._rodar("capabilities") or {}

    def diagnostico(self):
        return self._rodar("doctor") or {}

    def iniciar_sessao(self, device_code=False, channel_history=False):
        """Login delegado. device_code mostra o código/URL em vez do navegador."""
        args = ["auth", "login"]
        if device_code:
            args.append("--device-code")
        if channel_history:
            args.append("--channel-history")
        return self._rodar(*args) is not None

    def sair(self):
        return self._rodar("auth", "logout") is not None

    def _acompanhar(self):
        if not self._cli or not os.path.isfile(self._cli):
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "A CLI do Teams não está instalada"))
            return
        if self._sessao_ok():
            self.barramento.publicar(ev.EstadoConta(self.conta.id, ev.CONECTADA))
            self.atualizar_conversas()
        else:
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.PRECISA_LOGIN,
                "Entre pelo Teams: teams init / teams auth login"))

    def _sessao_ok(self):
        """A CLI tem sessão válida? (auth status / whoami)"""
        dados = self._rodar("auth", "status")
        if isinstance(dados, dict):
            estado = str(dados.get("status") or dados.get("state") or "").lower()
            if estado in ("signed_out", "logged_out", "expired", "unauthenticated"):
                return False
            if dados.get("signed_in") is False:
                return False
        quem = self._rodar("whoami")
        if isinstance(quem, dict):
            self._eu = (quem.get("displayName") or quem.get("display_name")
                        or quem.get("userPrincipalName") or "")
            if self._eu:
                self.barramento.publicar(ev.ContaPronta(self.conta.id, self._eu, ""))
            return True
        return False

    def parar(self):
        self._rodando = False
        self._thread = None

    # ----------------------------------------------------------- conversas
    def equipes(self, limite=50):
        return _lista(self._rodar("list", "--limit", limite), "teams")

    def canais(self, equipe_id, limite=50):
        return _lista(self._rodar("channels", "list", "--team", equipe_id,
                                  "--limit", limite), "channels")

    def buscar_pessoas(self, texto, limite=20):
        return _lista(self._rodar("people", "search", texto, "--limit", limite),
                      "people")

    def chats(self, limite=50):
        return _lista(self._rodar("chats", "list", "--limit", limite), "chats")

    def criar_chat(self, destinatario):
        """Abre (ou reusa) uma conversa 1:1 com a pessoa."""
        return self._rodar("chats", "create", "--recipient", destinatario)

    def mensagens(self, conversa_id, limite=50, cursor=""):
        if conversa_id.startswith("chat:"):
            args = ["messages", "list", "--chat", conversa_id[5:],
                    "--limit", limite]
        else:
            _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
            args = ["messages", "list", "--team", tid, "--channel", cid,
                    "--limit", limite]
        if cursor:
            args += ["--cursor", cursor]
        return self._rodar(*args) or {}

    def gravacoes(self, conversa_id, paginas=1):
        """Gravações de uma conversa (chat)."""
        dados = self._rodar("messages", "recordings", "--chat",
                            conversa_id[5:] if conversa_id.startswith("chat:")
                            else conversa_id, "--pages", paginas)
        return dados or {}

    def estado_do_envio(self, conversa_id, client_message_id):
        """Confere se uma mensagem enviada chegou (evita reenvio cego)."""
        return self._rodar("messages", "status", "--chat",
                           conversa_id[5:] if conversa_id.startswith("chat:")
                           else conversa_id,
                           "--client-message-id", client_message_id) or {}

    def atualizar_conversas(self):
        conversas = []
        for c in self.chats(limite=50):
            cid = "chat:" + str(c.get("id") or "")
            nome = (c.get("topic") or c.get("title")
                    or c.get("displayName") or _participantes(c) or cid)
            conv = Conversa(conta_id=self.conta.id, id=cid, nome=nome,
                            servico="teams",
                            tipo="grupo" if c.get("chatType") in ("group", "meeting")
                            else "privada",
                            data=_timestamp(c.get("lastUpdatedDateTime") or ""),
                            nao_lidas=int(c.get("unreadCount") or 0))
            conversas.append(conv)
            self._conversas[cid] = conv
        for t in self.equipes():
            tid = t.get("id") or t.get("displayName") or ""
            for ch in self.canais(tid):
                cid = "canal:%s:%s" % (tid, ch.get("id"))
                conv = Conversa(conta_id=self.conta.id, id=cid,
                                nome="%s / %s" % (t.get("displayName") or tid,
                                                 ch.get("displayName") or ch.get("id")),
                                servico="teams", tipo="canal")
                conversas.append(conv)
                self._conversas[cid] = conv
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id, conversas))

    def carregar_mensagens(self, conversa_id, limite=50):
        mensagens = []
        dados = self.mensagens(conversa_id, limite)
        for m in _lista(dados, "messages"):
            autor = ((m.get("from") or {}).get("user") or {}).get("displayName") \
                if isinstance(m.get("from"), dict) else (m.get("sender") or "")
            mensagens.append(Mensagem(
                conta_id=self.conta.id, conversa_id=conversa_id,
                id=str(m.get("id") or ""), autor=autor or "",
                minha=bool(autor and self._eu and autor == self._eu),
                data=_timestamp(m.get("createdDateTime") or ""),
                texto=(m.get("body") or {}).get("content", "")
                if isinstance(m.get("body"), dict) else str(m.get("body") or ""),
            ))
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, mensagens))

    # ------------------------------------------------------------- envio
    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False):
        """Envia pelo `messages send`.

        O corpo vai pelo STDIN (`--body -`): mensagens longas não estouram
        o limite de argumento do Windows. Em `unconfirmed` a mensagem PODE
        ter chegado: devolve o erro (o chamador decide pelo `estado_do_envio`),
        nunca reenvia sozinho.
        """
        if conversa_id.startswith("chat:"):
            args = ["messages", "send", "--chat", conversa_id[5:]]
        else:
            _, tid, cid = (conversa_id.split(":", 2) + ["", ""])[:3]
            args = ["messages", "send", "--team", tid, "--channel", cid]
        args += ["--body", "-", "--yes"]
        dados, erro = self._rodar_com_stdin(texto, *args)
        if dados is None:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, conversa_id, texto,
                erro or "A CLI do Teams recusou o envio"))
            return
        msg = Mensagem(conta_id=self.conta.id, conversa_id=conversa_id,
                       id=str((dados or {}).get("id") or ""), minha=True,
                       autor=self._eu, texto=texto)
        self.barramento.publicar(ev.MensagemNova(msg, enviada_daqui=True))

    def _rodar_com_stdin(self, entrada, *args, timeout=120):
        """Como _rodar, mas manda [entrada] pelo stdin. (dados, erro)."""
        if not self._cli or not os.path.isfile(self._cli):
            return None, "A CLI do Teams não está instalada"
        try:
            r = subprocess.run(
                self._comando(*args), input=entrada,
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, creationflags=_SEM_JANELA,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("teams %s falhou: %s", " ".join(str(a) for a in args), exc)
            return None, str(exc)
        dados = _json_de_saida(r.stdout)
        if r.returncode == 0:
            return dados, ""
        erro = ((dados or {}).get("error") or {}).get("message") \
            if isinstance(dados, dict) else ""
        erro = erro or (r.stderr or "").strip()[:300]
        log.warning("teams %s saiu %s: %s", " ".join(str(a) for a in args), r.returncode, erro)
        return None, erro

    def marcar_como_lida(self, conversa_id):
        # a CLI não expõe marcação de leitura em 2026: nada a fazer
        return

    # a chamada do Teams não tem mídia pela CLI (ver capabilities): o link
    # abre no navegador, onde a chamada funciona de verdade
    @property
    def suporta_chamada_por_link(self):
        return True

    def criar_link_de_chamada(self, video=False):
        """A CLI não cria reunião; o link é o da página do Teams."""
        return "https://teams.microsoft.com/", ""

    def entrar_chamada_por_link(self, codigo, video=False, microfone="",
                                saida=""):
        texto = (codigo or "").strip()
        if not texto:
            return
        if not texto.startswith("http"):
            texto = "https://teams.microsoft.com/l/meetup-join/" + texto
        if self.motor is not None:
            self.motor.abrir(texto)
        else:
            webbrowser.open(texto)

    # ------------------------------------------------ instalação da CLI
    @staticmethod
    def instalar_cli():
        """Instala a CLI pelo PyPI (pipx/uvx) se ela não estiver presente.
        Devolve o caminho encontrado ou \"\"."""
        achado = _encontrar_cli()
        if achado:
            return achado
        for cmd in (["pipx", "install", "teams-cli"],
                    ["uvx", "teams-cli", "--help"]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=600, creationflags=_SEM_JANELA)
                except (OSError, subprocess.TimeoutExpired):
                    continue
                achado = _encontrar_cli()
                if achado:
                    return achado
        return ""


# ------------------------------------------------------------ utilidades
def _lista(dados, chave):
    """A CLI devolve a coleção ora como lista pura, ora {chave: [...]}."""
    if isinstance(dados, list):
        return dados
    if isinstance(dados, dict):
        for k in (chave, "items", "value", "data"):
            valor = dados.get(k)
            if isinstance(valor, list):
                return valor
    return []


def _timestamp(valor):
    """ISO 8601 da Microsoft -> epoch; qualquer outra coisa -> 0."""
    if not valor:
        return 0.0
    import datetime
    try:
        texto = str(valor).replace("Z", "+00:00")
        return datetime.datetime.fromisoformat(texto).timestamp()
    except ValueError:
        return 0.0


def _participantes(chat):
    nomes = []
    for m in chat.get("members") or []:
        nome = (m.get("displayName") or m.get("display_name")
                or m.get("email") or "")
        if nome:
            nomes.append(nome)
    return ", ".join(nomes[:4])
