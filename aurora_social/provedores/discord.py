# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor do Discord, pela CONTA do usuário (API de usuário, discord.py-self).

ATENÇÃO — TERMO DE USO: o Discord proíbe automação de contas de usuário
("self-bots"; regra 14 das Community Guidelines). Este módulo usa a própria
conta de quem instala, com o token dela, e o risco de suspensão é de quem
ativa. O diálogo de ativação avisa isso antes de ligar.

O que o módulo entrega, pela conta do usuário:
- A lista de servidores (guilds) com os canais de texto e voz
- As mensagens dos canais de texto, com anexos e respostas
- As DMs (conversas privadas)
- Entrar e sair de canais de voz (o áudio do microfone e da sala)

Como o Discord não oferece API de usuário oficial, usa-se a biblioteca
discord.py-self (MIT, ativa), que empacota as mesmas rotas que o próprio
client usa. Ela é opcional: sem ela, o módulo fica desligado e o resto do
aplicativo segue igual (o mesmo padrão do py-tgcalls do Telegram).
"""
import asyncio
import logging
import threading

from aurora_social.provedores.base import Provedor
from aurora_social.nucleo import eventos as ev

log = logging.getLogger("aurora_social.discord")

try:
    import discord
    from discord.ext import commands
    DISCORD_SELF_OK = True
except ImportError:
    DISCORD_SELF_OK = False
    log.info("discord.py-self não instalado: módulo Discord desligado")


class ProvedorDiscord(Provedor):
    """A conta do Discord do usuário. A "conversa" aqui é o canal de texto
    (de um servidor ou DM); o identificador é o id do canal."""

    servico = "discord"
    ENTRA_POR_LINK = False

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 token=""):
        super().__init__(conta, barramento, banco, pedir)
        self.token = (token or "").strip()
        self._client = None
        self._thread = None
        self._loop = None
        self._pronto = threading.Event()
        self._guilds = {}          # id -> {"nome", "canais": [...]}
        self._conversas = {}

    # ------------------------------------------------------------ ciclo
    def iniciar(self):
        if not DISCORD_SELF_OK:
            log.warning("módulo Discord sem a biblioteca; desligado")
            return
        if not self.token:
            log.warning("módulo Discord sem token; desligado")
            return
        self._thread = threading.Thread(target=self._rodar, daemon=True,
                                        name="discord-gateway")
        self._thread.start()

    def _rodar(self):
        """O client discord.py-self num event loop próprio (a biblioteca é
        assíncrona e o resto do Aurora é wx/threads)."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        intents = discord.Intents.default()
        intents.messages = True
        intents.guilds = True
        intents.members = True
        self._client = commands.Bot(command_prefix=">", self_bot=True,
                                    intents=intents)

        @self._client.event
        async def on_ready():
            log.info("Discord conectado como %s", self._client.user)
            self._carregar_guilds()
            self._pronto.set()
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.CONECTADA))

        @self._client.event
        async def on_message(mensagem):
            self._publicar_mensagem(mensagem)

        @self._client.event
        async def on_guild_channel_create(canal):
            self._carregar_guilds()

        @self._client.event
        async def on_guild_channel_delete(canal):
            self._carregar_guilds()

        try:
            self._loop.run_until_complete(self._client.start(self.token))
        except Exception:
            log.exception("o gateway do Discord caiu")
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.DESCONECTADA))

    def parar(self):
        if self._client and self._loop:
            try:
                asyncio.run_coroutine_threadsafe(
                    self._client.close(), self._loop)
            except Exception:
                log.exception("erro ao fechar o gateway do Discord")

    # ---------------------------------------------------------- guilds
    def _carregar_guilds(self):
        """A árvore servidores -> canais (texto e voz), do estado do bot."""
        self._guilds = {}
        for guild in self._client.guilds:
            canais = []
            for canal in guild.channels:
                tipo = ("texto" if getattr(canal, "type", None)
                        in (discord.ChannelType.text,
                            discord.ChannelType.private) else "voz")
                canais.append({"id": str(canal.id), "nome": canal.name,
                               "tipo": tipo})
            self._guilds[str(guild.id)] = {
                "nome": guild.name, "canais": canais}
        self._publicar_conversas()

    def _publicar_conversas(self):
        """Os canais de texto como conversas do Aurora (a lista de conversas
        da interface usa o mesmo caminho dos outros serviços)."""
        convs = []
        with self.banco.trava_leitura() if hasattr(self.banco,
                                                   "trava_leitura") else _nada():
            pass
        for gid, g in self._guilds.items():
            for canal in g["canais"]:
                if canal["tipo"] != "texto":
                    continue
                cid = canal["id"]
                conv = self.banco.conversa(self.conta.id, cid) if hasattr(
                    self.banco, "conversa") else None
                nome = f"{g['nome']} #{canal['nome']}"
                if conv is None:
                    from aurora_social.nucleo import modelos
                    conv = modelos.Conversa(
                        conta_id=self.conta.id, id=cid, nome=nome,
                        servico="discord", tipo="grupo", data=0.0)
                    self.banco.salvar_conversas([conv])
                else:
                    conv.nome = nome
                    convs.append(conv)
        if convs:
            self.banco.salvar_conversas(convs)
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id))

    # -------------------------------------------------------- mensagens
    def carregar_mensagens(self, conversa_id, limite=50):
        if not self._pronto.is_set():
            return []
        canal = self._canal(int(conversa_id))
        if canal is None:
            return []
        futuro = asyncio.run_coroutine_threadsafe(
            self._ler_historico(canal, limite), self._loop)
        try:
            brutas = futuro.result(20)
        except Exception:
            log.exception("erro ao ler o histórico do canal")
            return []
        msgs = []
        for m in reversed(brutas):
            msgs.append(self._mensagem_do_discord(conversa_id, m))
        self.banco.salvar_mensagens(msgs)
        return msgs

    async def _ler_historico(self, canal, limite):
        return [m async for m in canal.history(limit=limite)]

    async def _enviar_async(self, canal, texto, anexo=None):
        if anexo and getattr(anexo, "caminho", None):
            await canal.send(content=texto or None,
                             file=discord.File(anexo.caminho,
                                               filename=anexo.nome or None))
        else:
            await canal.send(content=texto)

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     anexo=None, **extras):
        canal = self._canal(int(conversa_id))
        if canal is None or not self._pronto.is_set():
            return
        futuro = asyncio.run_coroutine_threadsafe(
            self._enviar_async(canal, texto, anexo), self._loop)
        try:
            futuro.result(30)
        except Exception:
            log.exception("erro ao enviar mensagem no Discord")

    def enviar_arquivo(self, conversa_id, anexo, legenda="", resposta_a="",
                       **extras):
        self.enviar_texto(conversa_id, legenda, anexo=anexo)

    def _publicar_mensagem(self, m):
        """Mensagem que chegou pelo Gateway: guarda no banco e publica."""
        cid = str(m.channel.id)
        if getattr(m, "guild", None) is not None:
            nome = f"{m.guild.name} #{m.channel.name}"
        else:
            nome = f"DM {m.channel}"
        from aurora_social.nucleo import modelos
        conv = self.banco.conversa(self.conta.id, cid) if hasattr(
            self.banco, "conversa") else None
        if conv is None:
            conv = modelos.Conversa(conta_id=self.conta.id, id=cid, nome=nome,
                                    servico="discord", tipo="privada",
                                    data=m.created_at.timestamp())
            self.banco.salvar_conversas([conv])
        anexo_caminho = ""
        anexo_nome = ""
        tamanho = 0
        if m.attachments:
            a = m.attachments[0]
            anexo_caminho = a.url
            anexo_nome = a.filename
            tamanho = a.size or 0
        msg = modelos.Mensagem(
            conta_id=self.conta.id, conversa_id=cid, id=str(m.id),
            autor=m.author.display_name, remetente=str(m.author.id),
            minha=m.author == self._client.user,
            data=m.created_at.timestamp(),
            tipo="texto" if not m.attachments else "foto",
            texto=m.content or "", nome_arquivo=anexo_nome,
            tamanho=tamanho, extras=json_anexo(anexo_caminho))
        self.banco.salvar_mensagens([msg])
        self.barramento.publicar(ev.MensagemNova(
            msg, conversa=conv, silenciosa=False, enviada_daqui=False))

    def _mensagem_do_discord(self, conversa_id, m):
        from aurora_social.nucleo import modelos
        return modelos.Mensagem(
            conta_id=self.conta.id, conversa_id=conversa_id, id=str(m.id),
            autor=m.author.display_name, remetente=str(m.author.id),
            minha=m.author == getattr(self._client, "user", None),
            data=m.created_at.timestamp(), tipo="texto",
            texto=m.content or "", nome_arquivo="",
            tamanho=0, extras="")

    def _canal(self, canal_id):
        for guild in self._client.guilds:
            canal = guild.get_channel_or_thread(canal_id) or \
                    guild.get_channel(canal_id)
            if canal is not None:
                return canal
        return None

    # ------------------------------------------------------------ lidas
    def marcar_como_lida(self, conversa_id):
        try:
            self.banco.atualizar_conversa(self.conta.id, conversa_id,
                                          nao_lidas=0)
            self._publicar_conversas()
        except Exception:
            log.exception("erro ao zerar não lidas do Discord")

    # -------------------------------------------------------------- voz
    def ligar(self, conversa_id, microfone="", saida=""):
        """O Discord não faz chamadas 1 a 1 por bot; a voz do módulo é
        entrar num canal de voz do servidor (voice channel), como o
        painel de voz da interface pede."""
        return self._entrar_voz(conversa_id, microfone)

    def atender_chamada(self, conversa_id, microfone="", saida=""):
        return self._entrar_voz(conversa_id, microfone)

    def _entrar_voz(self, canal_id, microfone=""):
        canal = self._canal(canal_id)
        if canal is None or not hasattr(canal, "connect"):
            log.warning("canal %s não é de voz", canal_id)
            return None
        futuro = asyncio.run_coroutine_threadsafe(
            canal.connect(self_deafened=False), self._loop)
        try:
            voz = futuro.result(30)
            log.info("entrou no canal de voz %s", canal.name)
            return voz
        except Exception:
            log.exception("erro ao entrar no canal de voz")
            return None

    def encerrar_chamada(self, conversa_id):
        voz = getattr(self, "_voz", None)
        if voz:
            futuro = asyncio.run_coroutine_threadsafe(
                voz.disconnect(), self._loop)
            try:
                futuro.result(15)
            except Exception:
                log.exception("erro ao sair do canal de voz")

    def silenciar_chamada(self, conversa_id, silenciar):
        voz = getattr(self, "_voz", None)
        if voz:
            futuro = asyncio.run_coroutine_threadsafe(
                voz.main_voice_ws.voice_state_update(
                    self_mute=silenciar), self._loop)
            try:
                futuro.result(10)
            except Exception:
                log.exception("erro ao silenciar no canal de voz")

    def permanecer_na_chamada(self, conversa_id):
        return None


def json_anexo(caminho):
    import json
    return json.dumps({"url": caminho}) if caminho else ""


class _nada:
    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return False
