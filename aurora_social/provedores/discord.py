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

discord.py-self 2.x: o Client/Bot NÃO aceita mais `intents` nem
`self_bot` (a conta já é do usuário); o construtor fica
`commands.Bot(command_prefix="...")`.
"""
import asyncio
import json
import logging
import os
import threading
from collections import deque

from aurora_social.provedores.base import (Provedor, ErroMidia,
                                           DownloadCancelado)
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import modelos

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
        self._conversas = {}       # id da conversa -> Conversa (cache)
        self._trava = threading.Lock()
        self._enviadas = deque(maxlen=200)   # ids publicados naqui (eco vira)
        self._voz = None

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
        self._client = commands.Bot(command_prefix=">")

        @self._client.event
        async def on_ready():
            log.info("Discord conectado como %s (%s)", self._client.user,
                     getattr(self._client.user, "id", ""))
            self._carregar_guilds()
            self._pronto.set()
            self.barramento.publicar(ev.EstadoConta(
                self.conta.id, ev.CONECTADA))

        @self._client.event
        async def on_message(mensagem):
            try:
                self._publicar_mensagem(mensagem)
            except Exception:
                log.exception("erro ao tratar a mensagem do Discord")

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
        if self._client is None:
            return
        self._guilds = {}
        for guild in self._client.guilds:
            canais = []
            for canal in guild.text_channels:
                canais.append({"id": str(canal.id), "nome": canal.name,
                               "tipo": "texto"})
            for canal in guild.voice_channels:
                canais.append({"id": str(canal.id), "nome": canal.name,
                               "tipo": "voz"})
            self._guilds[str(guild.id)] = {
                "nome": guild.name, "canais": canais}
        self._publicar_conversas()

    def atualizar_conversas(self):
        """Busca a lista de conversas -> ConversasAtualizadas (o contrato
        abstrato da base)."""
        if not self._pronto.is_set():
            return
        self._carregar_guilds()

    def _publicar_conversas(self):
        """Os canais de texto como conversas do Aurora (a lista de conversas
        da interface usa o mesmo caminho dos outros serviços). Preserva
        data, não lidas e fixada das conversas já salvas."""
        salvos = {}
        try:
            salvos = {c.id: c for c in self.banco.conversas(self.conta.id)}
        except Exception:
            log.exception("erro ao ler as conversas salvas")
        with self._trava:
            self._conversas.update(salvos)
        convs = []
        for gid, g in self._guilds.items():
            for canal in g["canais"]:
                if canal["tipo"] != "texto":
                    continue
                cid = canal["id"]
                nome = "%s #%s" % (g["nome"], canal["nome"])
                conv = self._conversas.get(cid)
                if conv is None:
                    conv = modelos.Conversa(
                        conta_id=self.conta.id, id=cid, nome=nome,
                        servico="discord", tipo="grupo")
                    self._conversas[cid] = conv
                else:
                    conv.nome = nome
                    conv.tipo = "grupo"
                    conv.servico = "discord"
                convs.append(conv)
        if convs:
            try:
                self.banco.salvar_conversas(convs)
            except Exception:
                log.exception("erro ao salvar as conversas do Discord")
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id))

    def _conversa_de(self, cid, nome, tipo, data=None):
        """A conversa do canal (do cache, ou do banco, ou nova)."""
        with self._trava:
            conv = self._conversas.get(cid)
            if conv is None:
                try:
                    for c in self.banco.conversas(self.conta.id):
                        self._conversas.setdefault(c.id, c)
                except Exception:
                    log.exception("erro ao ler as conversas")
                conv = self._conversas.get(cid)
            if conv is None:
                conv = modelos.Conversa(conta_id=self.conta.id, id=cid,
                                        nome=nome, servico="discord",
                                        tipo=tipo, data=data or 0.0)
                try:
                    self.banco.salvar_conversas([conv])
                except Exception:
                    log.exception("erro ao salvar a conversa")
                self._conversas[cid] = conv
            return conv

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
        msgs = [self._mensagem_do_discord(conversa_id, m)
                for m in reversed(brutas)]
        try:
            self.banco.salvar_mensagens(msgs)
        except Exception:
            log.exception("erro ao salvar o histórico")
        return msgs

    async def _ler_historico(self, canal, limite):
        return [m async for m in canal.history(limit=limite)]

    async def _enviar_async(self, canal, texto, anexo=None, resposta_a=""):
        referencia = None
        if resposta_a:
            try:
                referencia = await canal.fetch_message(int(resposta_a))
            except Exception:
                log.info("resposta_a %s não achado; envia sem citação",
                         resposta_a)
        if anexo and getattr(anexo, "caminho", None):
            return await canal.send(content=texto or None,
                                    file=discord.File(anexo.caminho,
                                                      filename=anexo.nome
                                                      or None),
                                    reference=referencia)
        return await canal.send(content=texto, reference=referencia)

    def enviar_texto(self, conversa_id, texto, resposta_a="", mencoes=None,
                     encaminhada=False, anexo=None, **extras):
        canal = self._canal(int(conversa_id)) if self._pronto.is_set() else None
        if canal is None:
            self._envio_falhou(conversa_id, texto or "",
                               "sem conexão ou canal não achado")
            return
        futuro = asyncio.run_coroutine_threadsafe(
            self._enviar_async(canal, texto, anexo, resposta_a), self._loop)
        try:
            enviado = futuro.result(30)
        except Exception as e:
            log.exception("erro ao enviar mensagem no Discord")
            self._envio_falhou(conversa_id, texto or "", e)
            return
        if enviado is None:
            return
        msg = self._mensagem_do_discord(conversa_id, enviado)
        msg.minha = True
        with self._trava:
            self._enviadas.append(str(msg.id))
        try:
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao salvar a mensagem enviada")
        conv = self._conversas.get(conversa_id)
        self.barramento.publicar(ev.MensagemNova(
            msg, conversa=conv, enviada_daqui=True))

    def _envio_falhou(self, conversa_id, texto, motivo):
        try:
            self.barramento.publicar(ev.EnvioFalhou(
                self.conta.id, str(conversa_id), texto, str(motivo)))
        except Exception:
            log.exception("erro ao publicar o envio que falhou")

    def enviar_arquivo(self, conversa_id, anexo, legenda="", resposta_a="",
                       **extras):
        self.enviar_texto(conversa_id, legenda, resposta_a=resposta_a,
                          anexo=anexo)

    def _publicar_mensagem(self, m):
        """Mensagem que chegou pelo Gateway: guarda no banco e publica.
        As minhas próprias mensagens chegam de novo pelo eco do gateway —
        o que já foi publicado naqui não volta (a msg daqui já foi); as
        enviadas do celular/publicador entram como novidade."""
        cid = str(m.channel.id)
        if getattr(m, "guild", None) is not None:
            nome = "%s #%s" % (m.guild.name, m.channel.name)
            tipo_conv = "grupo"
        else:
            destinatario = getattr(m.channel, "recipient", None)
            nome = (getattr(destinatario, "display_name", None)
                    or "Conversa direta")
            tipo_conv = "privada"
        conv = self._conversa_de(cid, nome, tipo_conv,
                                 m.created_at.timestamp())
        msg = self._mensagem_do_discord(cid, m)
        minha_nesta_janela = msg.minha and str(msg.id) in self._enviadas
        if minha_nesta_janela:
            return          # já publicada naqui; o eco não volta
        if msg.minha:
            with self._trava:
                self._enviadas.append(str(msg.id))
        conv.data = max(conv.data, msg.data)
        if not msg.minha:
            conv.nao_lidas += 1
        try:
            self.banco.salvar_conversas([conv])
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao guardar a mensagem")
        self.barramento.publicar(ev.MensagemNova(
            msg, conversa=conv, enviada_daqui=False))

    def _mensagem_do_discord(self, conversa_id, m):
        tipo = modelos.TEXTO
        nome_arquivo = ""
        tamanho = 0
        url = ""
        anexos = list(getattr(m, "attachments", None) or [])
        if anexos:
            a = anexos[0]
            mime = getattr(a, "content_type", "") or ""
            if mime.startswith("image/"):
                tipo = modelos.FOTO
            elif mime.startswith("video/"):
                tipo = modelos.VIDEO
            elif mime.startswith("audio/"):
                tipo = modelos.AUDIO
            else:
                tipo = modelos.DOCUMENTO
            nome_arquivo = getattr(a, "filename", "") or ""
            tamanho = getattr(a, "size", 0) or 0
            url = getattr(a, "url", "") or ""
        extras = json.dumps({"url": url}) if url else ""
        autor = getattr(m.author, "display_name", None) or ""
        minha = False
        if self._client is not None and getattr(self._client, "user", None):
            minha = m.author == self._client.user
        return modelos.Mensagem(
            conta_id=self.conta.id, conversa_id=conversa_id, id=str(m.id),
            autor=autor, minha=minha,
            data=m.created_at.timestamp(), tipo=tipo,
            texto=m.content or "", nome_arquivo=nome_arquivo,
            tamanho=tamanho, extras=extras)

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

    # ------------------------------------------------------------ mídia
    def baixar_arquivo(self, msg, base, progresso, cancelado):
        """Baixa o anexo da mensagem (a URL do CDN do Discord) para o
        destino; devolve o caminho final."""
        try:
            extras = json.loads(msg.extras) if msg.extras else {}
        except Exception:
            extras = {}
        url = (extras or {}).get("url") or ""
        if not url:
            raise ErroMidia("Esta mensagem não tem mídia para baixar.")
        from aurora_social.midia import armazem
        caminho = armazem.com_extensao(base, armazem.extensao(
            "", msg.tipo, msg.nome_arquivo))
        parcial = caminho + ".parte"
        progresso(0)
        import urllib.request
        try:
            if cancelado():
                raise DownloadCancelado()
            pedido = urllib.request.Request(
                url, headers={
                    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; "
                                   "x64) AppleWebKit/537.36 (KHTML, like "
                                   "Gecko) Chrome/131.0.0.0 Safari/537.36")})
            with urllib.request.urlopen(pedido, timeout=60) as resposta, \
                    open(parcial, "wb") as arq:
                total = int(resposta.headers.get("Content-Length") or 0)
                recebido = 0
                while True:
                    if cancelado():
                        raise DownloadCancelado()
                    pedaco = resposta.read(64 * 1024)
                    if not pedaco:
                        break
                    arq.write(pedaco)
                    recebido += len(pedaco)
                    if total:
                        progresso(int(recebido * 100 / total))
            os.replace(parcial, caminho)
        except (DownloadCancelado, ErroMidia):
            raise
        except Exception as e:
            try:
                os.remove(parcial)
            except OSError:
                pass
            log.warning("download do Discord falhou: %s", type(e).__name__)
            raise ErroMidia("O Discord não entregou a mídia (%s)."
                            % type(e).__name__)
        progresso(100)
        return caminho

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
            self._voz = voz
            log.info("entrou no canal de voz %s", canal.name)
            return voz
        except Exception:
            log.exception("erro ao entrar no canal de voz")
            return None

    def encerrar_chamada(self, conversa_id):
        voz = self._voz
        if voz:
            futuro = asyncio.run_coroutine_threadsafe(
                voz.disconnect(), self._loop)
            try:
                futuro.result(15)
            except Exception:
                log.exception("erro ao sair do canal de voz")
            finally:
                self._voz = None

    def silenciar_chamada(self, conversa_id, silenciar):
        voz = self._voz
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
