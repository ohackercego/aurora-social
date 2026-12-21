# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Provedor do Discord, pela CONTA do usuário (API de usuário, discord.py-self).

ATENÇÃO — TERMO DE USO: o Discord proíbe automação de contas de usuário
("self-bots"; regra 14 das Community Guidelines). Este módulo usa a própria
conta de quem instala, com o token dela, e o risco de suspensão é de quem
ativa. O diálogo de ativação avisa isso antes de ligar.

O que o módulo entrega, pela conta do usuário:
- A árvore servidores -> canais (texto e voz), direto na janela principal
- As mensagens dos canais de texto, com anexos, respostas e reações
- As DMs (conversas privadas, sincronizadas da lista privada da conta)
- Reagir, responder, editar, apagar, fixar (com sincronia das fixadas)
- Mídia: enviar (foto, vídeo, áudio, documento), baixar e ver/ouvir
- Não lidas sincronizadas com o read-state do Discord; silenciados lidos
  das configurações do servidor; marcar como lida (ack) ao abrir
- Entrar e sair de canais de voz (a entrada na sala; o áudio vem depois)

discord.py-self 2.x: o Client/Bot NÃO aceita mais `intents` nem
`self_bot` (a conta já é do usuário); o construtor fica
`commands.Bot(command_prefix="...")`.
"""
import asyncio
import json
import logging
import os
import threading
import time
from collections import deque

from aurora_social import config as config_global

from aurora_social.provedores.base import (Provedor, ErroMidia,
                                           DownloadCancelado)
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo.chamadas import CONECTADO as _CH_CONECTADO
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
    PODE_REAGIR = True
    PODE_FIXAR = True
    MENCIONA_TODOS = True
    # o nome (global_name) e o recado (bio) da conta editam pela API
    PODE_EDITAR_PERFIL = True
    # a chamada por DM entra na sala de voz da conversa (com transmissão
    # do microfone); os estados chegam como ev.EstadoChamada
    suporta_chamadas = True
    # os comandos de barra do Discord: os application commands do servidor
    COMANDOS_DO_ROBO = True
    # o Discord deixa editar a qualquer hora; o Aurora só limita as que
    # ainda existem na lista
    JANELA_EDICAO = 60 * 60 * 24 * 365
    FAVORITA_NA_CONTA = False
    APAGA_PARA_TODOS = True

    def __init__(self, conta, barramento, banco, pedir=None, pasta_sessoes="",
                 token=""):
        super().__init__(conta, barramento, banco, pedir)
        self.token = (token or "").strip()
        self._client = None
        self._thread = None
        self._loop = None
        self._voz = None
        self._voz_tarefa = None
        self._voz_mudo = False
        self._voz_surdo = False
        self._chamada_canal = ""
        self._ultimos_participantes = ()
        self._ultimo_mudo = None
        self._pronto = threading.Event()
        self._guilds = {}          # id -> {"nome", "canais": [...]}
        self._canal_guild = {}     # id do canal -> id do servidor (todos)
        self._conversas = {}       # id da conversa -> Conversa (cache)
        self._trava = threading.Lock()
        self._enviadas = deque(maxlen=200)   # ids publicados naqui (eco vira)
        self._voz = None
        self._nomes = {}           # id do usuário -> nome (cache p/ reações)
        self._membros = {}         # id do servidor -> [{id, nome, cargo, bot}]
        self._admin = {}           # id do servidor -> bool
        self._servidor_mudo = {}   # id do servidor -> bool (mute do servidor)
        self._nivel_servidor = {}  # id do servidor -> nível de notificação
        self._nivel_canal = {}     # id do canal -> nível (override)
        self._voz_tarefa = None    # o FFmpegOpusAudio do microfone em jogo
        self._canais_dm = {}       # id -> canal privado buscado (fetch)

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
            try:
                await self._recarregar()
            except Exception:
                log.exception("erro ao carregar servidores e DMs")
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
        async def on_voice_state_update(membro, antes, depois):
            try:
                self._ao_mudar_estado_de_voz(membro, antes, depois)
            except Exception:
                log.exception("erro no evento de estado de voz")

        @self._client.event
        async def on_raw_message_edit(payload):
            try:
                self._editar_veio(payload)
            except Exception:
                log.exception("erro ao tratar a edição do Discord")

        @self._client.event
        async def on_raw_message_delete(payload):
            try:
                self._apagada_veio(payload)
            except Exception:
                log.exception("erro ao tratar o apagado do Discord")

        @self._client.event
        async def on_raw_reaction_add(payload):
            try:
                self._reacao_veio(payload, True)
            except Exception:
                log.exception("erro ao tratar a reação do Discord")

        @self._client.event
        async def on_raw_reaction_remove(payload):
            try:
                self._reacao_veio(payload, False)
            except Exception:
                log.exception("erro ao tratar a reação do Discord")

        @self._client.event
        async def on_guild_channel_create(canal):
            try:
                await self._recarregar()
            except Exception:
                log.exception("erro ao recarregar os canais")

        @self._client.event
        async def on_guild_channel_delete(canal):
            try:
                await self._recarregar()
            except Exception:
                log.exception("erro ao recarregar os canais")

        @self._client.event
        async def on_guild_channel_update(antes, depois):
            try:
                await self._recarregar()
            except Exception:
                log.exception("erro ao recarregar os canais")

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

    # ---------------------------------------------------------- atualizar
    async def _recarregar(self):
        """(no event loop) Recarrega tudo: servidores, DMs, não lidas e
        silenciados — sem esperar futuros do próprio loop."""
        try:
            self._carregar_guilds()
            canais = await self._dm_canais_async()
            self._sincronizar_dms(canais)
            self._sincronizar_lidas()
            self._sincronizar_silenciados()
        except Exception:
            log.exception("erro ao carregar servidores e DMs")

    def atualizar_conversas(self):
        """Busca a lista de conversas -> ConversasAtualizadas (o contrato
        abstrato da base). Busca servidores, DMs e a sincronia de não
        lidas e silenciados."""
        if not self._pronto.is_set():
            return
        try:
            self._carregar_tudo()
        except Exception:
            log.exception("erro ao atualizar as conversas do Discord")

    def _carregar_tudo(self):
        """Servidores + DMs + não lidas (read-state) + silenciados."""
        self._carregar_guilds()
        self._sincronizar_dms()
        self._sincronizar_lidas()
        self._sincronizar_silenciados()

    def _canal_visivel(self, canal, eu):
        """O canal respeita as permissões da conta: o view_channel do canal
        E, quando o canal não tem overwrites próprios (sincronizado), os da
        categoria — a lib não herda as overwrites da categoria sozinha."""
        if eu is None:
            return True
        try:
            if not bool(canal.permissions_for(eu).view_channel):
                return False
            if not getattr(canal, "overwrites", None):
                categoria = getattr(canal, "category", None)
                if categoria is not None and \
                        not bool(categoria.permissions_for(eu).view_channel):
                    return False
            return True
        except Exception:
            return True

    def _carregar_guilds(self):
        """A árvore servidores -> canais (texto e voz), do estado do bot."""
        if self._client is None:
            return
        self._guilds = {}
        self._canal_guild = {}
        for guild in self._client.guilds:
            canais = []
            eu = getattr(guild, "me", None)
            for canal in list(guild.text_channels) + \
                    list(guild.voice_channels):
                # o mapa canal->servidor vale para TODOS os canais (visíveis
                # e ocultos): o mute do servidor e as fixadas consultam por
                # qualquer canal da conta
                with self._trava:
                    self._canal_guild[str(canal.id)] = str(guild.id)
            for thread in list(getattr(guild, "threads", []) or []):
                # threads herdam o mute/silêncio do servidor: sem isto a
                # mensagem da thread escapa do silenciamento
                with self._trava:
                    self._canal_guild[str(thread.id)] = str(guild.id)
            for canal in guild.text_channels:
                if not self._canal_visivel(canal, eu):
                    continue        # canal que a conta não vê: nem aparece
                posso = True
                try:
                    posso = bool(canal.permissions_for(eu).send_messages)
                except Exception:
                    posso = True
                canais.append({"id": str(canal.id), "nome": canal.name,
                               "tipo": "texto", "posso_enviar": posso})
            for canal in guild.voice_channels:
                if not self._canal_visivel(canal, eu):
                    continue
                pode_falar = False
                try:
                    permissoes = canal.permissions_for(eu)
                    pode_falar = bool(permissoes.connect
                                      and permissoes.speak)
                except Exception:
                    pode_falar = False
                canais.append({"id": str(canal.id), "nome": canal.name,
                               "tipo": "voz", "pode_falar": pode_falar})
            self._guilds[str(guild.id)] = {
                "nome": guild.name, "canais": canais}
        self._carregar_membros()
        self._publicar_conversas()

    async def _dm_canais_async(self):
        """(no event loop) A lista de canais privados da conta."""
        from discord import http as http_mod
        return await self._client.http.request(http_mod.Route(
            "GET", "/users/@me/channels"))

    def _sincronizar_dms(self, canais=None):
        """As DMs da conta, pela rota REST de canais privados (o READY da
        biblioteca não traz a lista completa). `canais`: a lista já lida
        quando a chamada vem do event loop (evita o deadlock do _rest)."""
        if canais is None:
            if not self._pronto.is_set():
                return
            canais = self._rest("GET", "/users/@me/channels")
        if canais is None:
            return
        novas = []
        with self._trava:
            for canal in canais or []:
                if canal.get("type") not in (1, 3):
                    continue
                cid = str(canal.get("id") or "")
                if not cid:
                    continue
                destinatarios = canal.get("recipients") or []
                nome = ""
                if destinatarios:
                    nome = (destinatarios[0].get("global_name")
                            or destinatarios[0].get("username") or "")
                if canal.get("type") == 3 and len(destinatarios) > 1:
                    nomes = ", ".join(
                        d.get("global_name") or d.get("username", "")
                        for d in destinatarios[:3])
                    nome = "Grupo: %s" % nomes
                if not nome:
                    nome = "Conversa direta"
                conv = self._conversas.get(cid)
                if conv is None:
                    try:
                        salvos = {c.id: c
                                  for c in self.banco.conversas(self.conta.id)}
                        self._conversas.update(salvos)
                    except Exception:
                        log.exception("erro ao ler as conversas")
                    conv = self._conversas.get(cid)
                if conv is None:
                    conv = modelos.Conversa(conta_id=self.conta.id, id=cid,
                                            nome=nome, servico="discord",
                                            tipo="privada")
                    novas.append(conv)
                    self._conversas[cid] = conv
                else:
                    conv.nome = nome
                    conv.tipo = "privada"
        if novas:
            try:
                self.banco.salvar_conversas(novas)
            except Exception:
                log.exception("erro ao salvar as DMs")
            self._publicar_conversas()

    def _sincronizar_lidas(self):
        """As não lidas do read-state do Discord (last_acked_id): o canal
        só tem novidade quando o last_message_id dele passou do ack; a
        contagem no banco roda só nesses."""
        if not config_global.Config().get("discord_sincronizar_lidas"):
            return
        if self._client is None:
            return
        try:
            estado = self._client._connection
        except Exception:
            return
        alvo = []
        with self._trava:
            alvo = list(self._conversas.values())
        if not alvo:
            return
        mudaram = []
        for conv in alvo:
            try:
                leitura = estado.get_read_state(
                    int(conv.id), discord.ReadStateType.channel)
            except Exception:
                leitura = None
            if leitura is None:
                continue
            ultimo = int(getattr(leitura, "last_acked_id", 0) or 0)
            if ultimo <= 0:
                continue
            nova = 0
            canal = self._canal(int(conv.id))
            ultima = int(getattr(canal, "last_message_id", 0) or 0) \
                if canal is not None else 0
            if ultima > ultimo:
                contar = getattr(self.banco, "nao_lidas_apos", None)
                if contar is not None:
                    try:
                        nova = contar(self.conta.id, conv.id, ultimo)
                    except Exception:
                        continue
            if nova != conv.nao_lidas:
                conv.nao_lidas = nova
                mudaram.append(conv)
        if mudaram:
            try:
                self.banco.salvar_conversas(mudaram)
            except Exception:
                log.exception("erro ao salvar as não lidas")
            log.info("Discord: não lidas sincronizadas em %d conversas",
                     len(mudaram))
            self._publicar_conversas()

    def _rest(self, metodo, rota, corpo=None, **params):
        """Uma chamada REST do Discord pela biblioteca, no event loop dela
        (o http do 2.x é assíncrono; do resto do Aurora tudo é thread)."""
        if self._client is None or self._loop is None:
            return None
        from discord import http as http_mod

        async def trabalho():
            pedido = http_mod.Route(metodo, rota, **params)
            if corpo is None:
                return await self._client.http.request(pedido)
            return await self._client.http.request(pedido, json=corpo)

        futuro = asyncio.run_coroutine_threadsafe(trabalho(), self._loop)
        try:
            resposta = futuro.result(20)
            # sucesso com corpo vazio (204 do banir/expulsar) devolve {}:
            # o "resposta is not None" dos chamadores precisa dele
            return {} if resposta is None else resposta
        except Exception:
            log.exception("erro na chamada REST %s %s", metodo, rota)
            return None

    def _lib_http(self, metodo, **kwargs):
        """Chama um método do HTTPClient da biblioteca no event loop.
        Devolve (ok, resultado) — ok falso com o erro quando falha (os
        métodos da lib podem voltar None no sucesso, então o par desambigua)."""
        if self._client is None or self._loop is None:
            return False, None

        async def trabalho():
            return await getattr(self._client.http, metodo)(**kwargs)

        futuro = asyncio.run_coroutine_threadsafe(trabalho(), self._loop)
        try:
            return True, futuro.result(20)
        except Exception as e:
            log.warning("Discord: %s falhou: %s", metodo, e)
            return False, str(e)[:120]

    def canais_do_servidor(self, gid):
        """Os canais do servidor (texto) para a lista de # na caixa."""
        dados = self._guilds.get(str(gid))
        if not dados:
            return []
        return [{"id": c["id"], "nome": c["nome"], "tipo": c["tipo"]}
                for c in dados["canais"]]

    def _ajustes_do_servidor(self, gid):
        """O GuildSettings do servidor, lido do estado do gateway (a rota
        REST de settings é só PATCH — a leitura vem do READY e dos
        USER_GUILD_SETTINGS_UPDATE que a biblioteca guarda)."""
        if self._client is None:
            return None
        try:
            estado = self._client._connection
            return dict(getattr(estado, "guild_settings", {}) or {}).get(
                int(gid))
        except Exception:
            return None

    def _sincronizar_silenciados(self):
        """Os silenciados da conta, lidos das configurações do gateway
        (mute do servidor + overrides por canal). Tudo local: roda igual
        na thread do provedor e no event loop."""
        if not config_global.Config().get("discord_sincronizar_silenciados"):
            return
        mudaram = []
        mutados = 0
        for gid, convs in self._guilds_com_conversas().items():
            gs = self._ajustes_do_servidor(gid)
            if gs is None:
                continue
            mudo_g = bool(getattr(gs, "muted", False))
            mutados += 1 if mudo_g else 0
            mudaram.extend(self._aplicar_silenciados(gid, gs, convs))
        try:
            ajustes_todos = dict(getattr(self._client._connection,
                                         "guild_settings", {}) or {})
            mutados = sum(1 for gs in ajustes_todos.values()
                          if bool(getattr(gs, "muted", False)))
            overrides = sum(len(getattr(gs, "channel_overrides", []) or [])
                            for gs in ajustes_todos.values())
            log.info("Discord: silenciados do gateway: %d servidores com "
                     "mute, %d overrides de canal; %d conversas mudaram",
                     mutados, overrides, len(mudaram))
        except Exception:
            log.info("Discord: %d conversas mudaram de estado de silêncio",
                     len(mudaram))
        self._salvar_silenciados(mudaram)
        self._silenciar_padrao()

    def _aplicar_silenciados(self, gid, gs, convs):
        """Aplica o mute lido das configurações nas conversas do servidor;
        devolve as que mudaram. O mute do SERVIDOR inteiro fica em
        `_servidor_mudo`; os níveis (todas/menções/nenhuma) do servidor e
        dos overrides ficam em `_nivel_canal` para a chegada decidir o
        aviso (level none silencia; only_mentions silencia sem menção)."""
        servidor_mudo = bool(getattr(gs, "muted", False))
        self._servidor_mudo[gid] = servidor_mudo
        with self._trava:
            self._nivel_servidor[gid] = int(getattr(
                getattr(gs, "level", None), "value", 3))
        overrides = {}
        mudados_no_override = 0
        for override in getattr(gs, "channel_overrides", []) or []:
            cid_o = str(getattr(override, "_channel_id", "") or "")
            if cid_o:
                overrides[cid_o] = override
                with self._trava:
                    self._nivel_canal[cid_o] = int(getattr(
                        getattr(override, "level", None), "value", 3))
                if bool(override.muted):
                    mudados_no_override += 1
        if servidor_mudo or mudados_no_override:
            log.info("Discord: servidor %s tem mute=%s com %d/%d canais "
                     "silenciados nos overrides; %d conversas aqui",
                     gid, servidor_mudo, mudados_no_override,
                     len(overrides), len(convs))
        mudaram = []
        for conv in convs:
            por_canal = overrides.get(conv.id)
            mudo = servidor_mudo or bool(por_canal.muted) \
                if por_canal is not None else servidor_mudo
            if por_canal is not None and int(getattr(
                    getattr(por_canal, "level", None), "value", 3)) == 2:
                mudo = True
            ate = -1.0 if mudo else 0.0
            if ate != conv.silenciada_ate:
                conv.silenciada_ate = ate
                mudaram.append(conv)
        return mudaram

    def _nivel_efetivo(self, cid, gid):
        """O nível de notificação efetivo do canal: 0 = todas, 1 = só
        menções, 2 = nenhuma, 3 = sem informação."""
        with self._trava:
            nivel = self._nivel_canal.get(cid)
        if nivel is not None and nivel != 3:
            return nivel
        with self._trava:
            return self._nivel_servidor.get(gid, 3)

    def _guilds_com_conversas(self):
        """{id do servidor: [conversas de canal]} dos canais de texto."""
        com_canal = {}
        with self._trava:
            alvo = list(self._conversas.values())
        for conv in alvo:
            if conv.tipo != "grupo":
                continue
            gid = self._guild_do_canal(conv.id)
            if gid:
                com_canal.setdefault(gid, []).append(conv)
        return com_canal

    def _salvar_silenciados(self, mudaram):
        if not mudaram:
            return
        try:
            self.banco.salvar_conversas(mudaram)
        except Exception:
            log.exception("erro ao salvar os silenciados")
        self._publicar_conversas()

    def _guild_do_canal(self, cid):
        # o mapa completo (canal -> servidor) cobre também os canais
        # ocultos, que não estão na árvore
        with self._trava:
            gid = self._canal_guild.get(str(cid))
        if gid:
            return gid
        # threads, fóruns e canais fora da árvore: pergunta ao canal vivo
        if self._client is not None:
            try:
                canal = self._client.get_channel(int(cid))
                guild = getattr(canal, "guild", None) if canal else None
                if guild is not None:
                    with self._trava:
                        self._canal_guild[str(cid)] = str(guild.id)
                    return str(guild.id)
            except Exception:
                pass
        for gid, g in self._guilds.items():
            if any(c["id"] == cid for c in g["canais"]):
                return gid
        return ""

    # ------------------------------------------------------ servidor/membros
    def _guild_obj(self, gid):
        if self._client is None:
            return None
        try:
            return self._client.get_guild(int(gid))
        except (ValueError, TypeError):
            return None

    def _carregar_membros(self):
        """A lista de membros por servidor (com o cargo principal) e se a
        conta é administradora — para a árvore e para os menus. Servidores
        sem membros no cache pedem o chunk ao gateway."""
        self._membros = {}
        self._admin = {}
        if self._client is None:
            return
        for guild in self._client.guilds:
            gid = str(guild.id)
            try:
                self._admin[gid] = bool(guild.me.guild_permissions
                                        .administrator or
                                        guild.me.guild_permissions
                                        .manage_guild)
            except Exception:
                self._admin[gid] = False
            membros = []
            for membro in list(getattr(guild, "members", []) or [])[:2000]:
                cargo = ""
                try:
                    cargo = getattr(membro.top_role, "name", "") or ""
                    if cargo == "@everyone":
                        cargo = ""
                except Exception:
                    cargo = ""
                nome = getattr(membro, "display_name", "") or ""
                status = str(getattr(membro, "status", "") or "")
                with self._trava:
                    self._nomes[str(membro.id)] = nome
                membros.append({"id": str(membro.id), "nome": nome,
                                "cargo": cargo, "status": status,
                                "bot": bool(getattr(membro, "bot", False))})
            self._membros[gid] = membros
        # NOTA: a lista completa de membros não é alcançável por conta de
        # usuário (chunk é do gateway de bot; o REST devolve 403) — a lista
        # aqui é o que o gateway acumula da conta

    def membros_do_servidor(self, gid):
        """[(id, nome, cargo, bot)] dos membros do servidor."""
        return list(self._membros.get(str(gid), []))

    def sou_admin_do_servidor(self, gid):
        return bool(self._admin.get(str(gid)))

    def e_dono_do_servidor(self, gid):
        """Você é o dono? (para o dono, a rota de sair apaga o servidor —
        a janela esconde o item)."""
        guild = self._guild_obj(gid)
        if guild is None or self._client is None:
            return False
        return str(getattr(guild, "owner_id", "")) == \
            str(getattr(self._client.user, "id", ""))

    def permissoes_do_servidor(self, gid):
        """O dicionário de permissões da conta no servidor, para os menus
        mostrarem só o que a conta pode (com administrador, tudo)."""
        guild = self._guild_obj(gid)
        if guild is None or getattr(guild, "me", None) is None:
            return {}
        p = guild.me.guild_permissions
        admin = bool(getattr(p, "administrator", False))
        chaves = ("manage_guild", "manage_channels", "manage_roles",
                  "kick_members", "ban_members", "create_instant_invite",
                  "change_nickname", "view_audit_log", "mute_members",
                  "move_members", "moderate_members", "manage_messages",
                  "mention_everyone", "connect", "speak", "view_channel")
        return {chave: bool(admin or getattr(p, chave, False))
                for chave in chaves}

    def _esquecer_servidor(self, gid):
        """Depois de sair: o servidor sai da árvore, do cache e as
        conversas dos canais dele saem do banco (as DMs ficam)."""
        g = self._guilds.pop(gid, None)
        self._membros.pop(gid, None)
        self._admin.pop(gid, None)
        self._servidor_mudo.pop(gid, None)
        ids = []
        with self._trava:
            for cid in [k for k in self._conversas]:
                if cid in {c["id"] for c in (g or {}).get("canais", [])}:
                    conv = self._conversas.pop(cid)
                    ids.append((cid, conv))
        for cid, conv in ids:
            try:
                self.banco.apagar_conversa(self.conta.id, cid, conv.data)
            except Exception:
                log.exception("erro ao apagar a conversa do servidor saído")
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id))

    def marcar_servidor_lido(self, gid):
        """Marca TUDO do servidor como lido (ack da guilda)."""
        resposta = self._rest("POST", "/guilds/{guild_id}/ack",
                              guild_id=int(gid))
        return resposta is not None

    def definir_notificacao_servidor(self, gid, nivel):
        """O nível de notificação do servidor: 'todas', 'mencoes' ou
        'nenhuma' (message_notifications do Discord, por número)."""
        mapa = {"todas": 0, "mencoes": 1, "nenhuma": 2}
        resposta = self._rest(
            "PATCH", "/users/@me/guilds/{guild_id}/settings",
            corpo={"message_notifications": mapa.get(nivel, 1)},
            guild_id=int(gid))
        if resposta is not None:
            # aplica já no estado local (as conversas acalmam na hora)
            with self._trava:
                self._nivel_servidor[str(gid)] = mapa.get(nivel, 1)
        return resposta is not None

    def definir_apelido(self, gid, nick):
        """O apelido DA CONTA no servidor (o próprio)."""
        resposta = self._rest(
            "PATCH", "/guilds/{guild_id}/members/@me",
            corpo={"nick": nick or ""}, guild_id=int(gid))
        return resposta is not None

    def criar_convite(self, conversa_id):
        """Cria um convite para o canal: devolve o link completo ou \"\"."""
        resposta = self._rest("POST", "/channels/{channel_id}/invites",
                              corpo={}, channel_id=int(conversa_id))
        if resposta is None:
            return ""
        codigo = (resposta or {}).get("code") or ""
        return "https://discord.gg/%s" % codigo if codigo else ""

    def criar_canal_no_servidor(self, gid, nome, tipo="texto"):
        resposta = self._rest(
            "POST", "/guilds/{guild_id}/channels",
            corpo={"name": nome, "type": 0 if tipo == "texto" else 2},
            guild_id=int(gid))
        return resposta is not None

    def criar_cargo_no_servidor(self, gid, nome):
        resposta = self._rest("POST", "/guilds/{guild_id}/roles",
                              corpo={"name": nome}, guild_id=int(gid))
        return resposta is not None

    def editar_servidor(self, gid, nome="", descricao=""):
        corpo = {}
        if nome:
            corpo["name"] = nome
        if descricao:
            corpo["description"] = descricao
        if not corpo:
            return False
        resposta = self._rest("PATCH", "/guilds/{guild_id}", corpo=corpo,
                              guild_id=int(gid))
        return resposta is not None

    def banidos_do_servidor(self, gid):
        ok, resposta = self._lib_http("get_bans", guild_id=int(gid))
        if not ok:
            return None
        saida = []
        for b in resposta or []:
            usuario = b.get("user") or {}
            saida.append({"id": str(usuario.get("id", "")),
                          "nome": usuario.get("username", ""),
                          "motivo": b.get("reason", "")})
        return saida

    def criar_convite(self, conversa_id, max_age=86400, max_uses=0,
                      temporary=False):
        """Cria um convite para o canal com as opções da API (prazo em
        segundos, usos e entrada temporária): devolve o link ou \"\"."""
        ok, resposta = self._lib_http(
            "create_invite", channel_id=int(conversa_id),
            max_age=max_age, max_uses=max_uses, temporary=temporary)
        if not ok:
            return ""
        codigo = (resposta or {}).get("code") or ""
        return "https://discord.gg/%s" % codigo if codigo else ""

    def categorias_do_servidor(self, gid):
        """As categorias do servidor (para escolher onde nasce o canal)."""
        guild = self._guild_obj(gid)
        if guild is None:
            return []
        return [{"id": str(c.id), "nome": c.name}
                for c in getattr(guild, "categories", []) or []]

    def criar_canal_no_servidor(self, gid, nome, tipo="texto", topico="",
                                categoria=None, nsfw=False, privado=False):
        tipos = {"texto": "text", "voz": "voice", "anuncio": "news",
                 "palco": "stage", "forum": "forum"}
        campos = {"name": nome, "type": tipos.get(tipo, "text")}
        if topico:
            campos["topic"] = topico
        if categoria:
            campos["parent_id"] = int(categoria)
        if nsfw:
            campos["nsfw"] = True
        if privado:
            campos["permission_overwrites"] = [{
                "id": self._client.user.id,
                "type": 1,
                "allow": "1024",
            }]
        ok, _ = self._lib_http("create_channel", guild_id=int(gid),
                               **campos)
        return ok

    def criar_cargo_no_servidor(self, gid, nome, cor=None, hoist=False,
                                mentionable=False, permissoes=None):
        campos = {"name": nome, "hoist": bool(hoist),
                  "mentionable": bool(mentionable)}
        if cor:
            campos["colour"] = int(cor.lstrip("#"), 16)
        if permissoes:
            valor = 0
            PESOS = {
                "administrator": 1 << 3, "manage_guild": 1 << 5,
                "manage_roles": 1 << 28, "manage_channels": 1 << 4,
                "manage_messages": 1 << 13, "kick_members": 1 << 1,
                "ban_members": 1 << 2, "moderate_members": 1 << 40,
                "view_audit_log": 1 << 6, "mention_everyone": 1 << 17,
                "connect": 1 << 20, "speak": 1 << 21,
                "move_members": 1 << 24,
            }
            for chave in permissoes:
                valor |= PESOS.get(chave, 0)
            campos["permissions"] = valor
        ok, _ = self._lib_http("create_role", guild_id=int(gid), **campos)
        return ok

    def editar_servidor(self, gid, nome="", descricao="", verificacao=None,
                        filtro_conteudo=None):
        campos = {}
        if nome:
            campos["name"] = nome
        if descricao:
            campos["description"] = descricao
        if verificacao is not None:
            campos["verification_level"] = int(verificacao)
        if filtro_conteudo is not None:
            campos["explicit_content_filter"] = int(filtro_conteudo)
        if not campos:
            return False
        ok, _ = self._lib_http("edit_guild", guild_id=int(gid), **campos)
        return ok

    def convites_do_servidor(self, gid):
        ok, resposta = self._lib_http("get_guild_invites", guild_id=int(gid))
        if not ok:
            return None
        return [{"codigo": i.get("code", ""),
                 "canal": (i.get("channel") or {}).get("name", ""),
                 "usos": "%s/%s" % (i.get("uses", 0),
                                    i.get("max_uses", 0))}
                for i in resposta or []]

    ACOES_AUDITORIA = {
        1: "servidor editado",
        10: "canal criado", 11: "canal editado", 12: "canal apagado",
        13: "permissão de canal criada", 14: "permissão de canal editada",
        15: "permissão de canal apagada",
        20: "membro expulso", 21: "membros podados", 22: "membro banido",
        23: "membro desbanido", 24: "membro editado",
        25: "cargos de membro editados", 26: "membro movido de sala",
        27: "membros desconectados da sala", 28: "bot adicionado",
        30: "cargo criado", 31: "cargo editado", 32: "cargo apagado",
        40: "convite criado", 41: "convite editado", 42: "convite apagado",
        50: "webhook criado", 51: "webhook editado", 52: "webhook apagado",
        60: "emoji criado", 61: "emoji editado", 62: "emoji apagado",
        72: "mensagem apagada", 73: "mensagens apagadas em lote",
        74: "mensagem fixada", 75: "mensagem desafixada",
        80: "integração criada", 81: "integração editada",
        82: "integração apagada",
        83: "palco criado", 84: "palco editado", 85: "palco apagado",
        90: "figurinha criada", 91: "figurinha editada",
        92: "figurinha apagada",
        100: "evento agendado criado", 101: "evento agendado editado",
        102: "evento agendado apagado",
        110: "tópico criado", 111: "tópico editado", 112: "tópico apagado",
        121: "membro de tópico atualizado",
        130: "permissão de comando atualizada",
        131: "permissão de comando criada",
        132: "permissão de comando apagada",
    }

    def auditoria_do_servidor(self, gid):
        ok, resposta = self._lib_http("get_audit_logs", guild_id=int(gid),
                                      limit=100)
        if not ok:
            return None
        nomes = {u.get("id"): (u.get("global_name") or
                               u.get("username", ""))
                 for u in (resposta or {}).get("users", [])}
        nomes_canais = {}
        for g in self._guilds.values():
            for canal in g["canais"]:
                nomes_canais[canal["id"]] = canal["nome"]
        saida = []
        for e in (resposta or {}).get("audit_log_entries", [])[:100]:
            acao = self.ACOES_AUDITORIA.get(
                e.get("action_type"), "ação %s" % e.get("action_type"))
            alvo = str(e.get("target_id", "") or "")
            alvo = nomes_canais.get(alvo, nomes.get(alvo, alvo))
            mudancas = []
            for c in (e.get("changes") or [])[:2]:
                chave = c.get("key", "")
                novo = c.get("new_value")
                if novo is None:
                    novo = "(vazio)"
                mudancas.append("%s→%s" % (chave, str(novo)[:40]))
            motivo = e.get("reason") or ""
            saida.append({
                "acao": acao,
                "quem": nomes.get(e.get("user_id"), ""),
                "alvo": alvo,
                "mudancas": "; ".join(mudancas),
                "motivo": motivo,
            })
        return saida

    def editar_canal(self, conversa_id, nome=""):
        ok, _ = self._lib_http("edit_channel", channel_id=int(conversa_id),
                               name=nome)
        return ok

    def apagar_canal(self, conversa_id):
        canal = self._canal(int(conversa_id))
        if canal is None:
            return False
        futuro = asyncio.run_coroutine_threadsafe(canal.delete(), self._loop)
        try:
            futuro.result(15)
            return True
        except Exception:
            log.exception("erro ao apagar o canal")
            return False

    def fixadas_do_canal(self, conversa_id):
        """As mensagens fixadas do canal, prontas para a caixa de leitura:
        [(id, autor, texto)]."""
        if not self._pronto.is_set():
            return None
        futuro = asyncio.run_coroutine_threadsafe(
            self._fixadas_async(conversa_id), self._loop)
        try:
            brutas = futuro.result(20)
        except Exception:
            log.exception("erro ao ler as fixadas do canal")
            return None
        if brutas is None:
            return None
        return [(str(m.id), getattr(m.author, "display_name", ""),
                 m.content or "") for m in brutas]

    def timeout_do_membro(self, gid, user_id, minutos=10):
        """Silencia o membro (timeout) por `minutos` (0 = remover)."""
        guild = self._guild_obj(gid)
        if guild is None:
            return False
        membro = guild.get_member(int(user_id))
        if membro is None:
            return False

        async def trabalho():
            from datetime import datetime, timedelta, timezone
            if minutos:
                await membro.timeout(datetime.now(timezone.utc) +
                                     timedelta(minutes=int(minutos)))
            else:
                await membro.timeout(None)

        futuro = asyncio.run_coroutine_threadsafe(trabalho(), self._loop)
        try:
            futuro.result(15)
            return True
        except Exception as e:
            log.warning("Discord: timeout do membro falhou: %s", str(e)[:120])
            return False

    def perfil_do_membro(self, gid, user_id):
        guild = self._guild_obj(gid)
        if guild is None:
            return None
        membro = guild.get_member(int(user_id))
        if membro is None:
            return None
        cargos = [r.name for r in getattr(membro, "roles", [])
                  if getattr(r, "name", "") != "@everyone"]
        saida = {
            "nome": getattr(membro, "display_name", "") or "",
            "id": str(getattr(membro, "id", "") or ""),
            "bot": bool(getattr(membro, "bot", False)),
            "cargos": ", ".join(cargos) or "nenhum",
        }
        try:
            saida["entrou_em"] = membro.joined_at.strftime("%d/%m/%Y")
        except Exception:
            pass
        return saida

    def sair_do_servidor(self, gid):
        """Sai (deixa) o servidor: leave da biblioteca — você sai; o
        servidor NÃO é apagado (e se você é o dono, o Discord recusa —
        a janela nem mostra o item para o dono)."""
        ok, _ = self._lib_http("leave_guild", guild_id=int(gid))
        if ok:
            self._esquecer_servidor(gid)
        return ok

    def _esquecer_membro(self, gid, user_id):
        """Tira o membro do cache local na hora (a lista de membros
        aberta não espera o gateway nem o F5)."""
        with self._trava:
            atual = list(self._membros.get(str(gid), []))
            self._membros[str(gid)] = [
                m for m in atual if str(m.get("id")) != str(user_id)]

    def expulsar_do_servidor(self, gid, user_id):
        """Expulsa o membro do servidor (precisa ser administrador)."""
        resposta = self._rest(
            "DELETE", "/guilds/{guild_id}/members/{user_id}",
            guild_id=int(gid), user_id=int(user_id))
        if resposta is not None:
            self._esquecer_membro(gid, user_id)
        return resposta is not None

    def banir_do_servidor(self, gid, user_id, motivo=""):
        """Bane o membro do servidor (precisa ser administrador)."""
        resposta = self._rest(
            "PUT", "/guilds/{guild_id}/bans/{user_id}",
            corpo={"reason": motivo or ""} if motivo else None,
            guild_id=int(gid), user_id=int(user_id))
        if resposta is not None:
            self._esquecer_membro(gid, user_id)
        return resposta is not None

    def silenciar_membro_na_sala(self, gid, user_id, mudo):
        """Silencia (server mute) o membro na sala de voz."""
        guild = self._guild_obj(gid)
        if guild is None:
            return False
        membro = guild.get_member(int(user_id))
        if membro is None:
            return False

        async def trabalho():
            await membro.edit(mute=bool(mudo))

        futuro = asyncio.run_coroutine_threadsafe(trabalho(), self._loop)
        try:
            futuro.result(15)
            return True
        except Exception as e:
            log.warning("Discord: mute do membro falhou: %s", str(e)[:120])
            return False

    def mover_membro_de_sala(self, gid, user_id, canal_id):
        """Move o membro para outro canal de voz (precisa mover membros)."""
        resposta = self._rest(
            "PATCH", "/guilds/{guild_id}/members/{user_id}",
            corpo={"channel_id": int(canal_id)} if canal_id else None,
            guild_id=int(gid), user_id=int(user_id))
        return resposta is not None

    def silenciado_servidor(self, gid):
        """O mute atual do servidor, do estado do gateway."""
        gs = self._ajustes_do_servidor(gid)
        mudo = bool(getattr(gs, "muted", False)) if gs is not None else False
        log.info("Discord: mute do servidor %s: %s (settings %s)", gid, mudo,
                 "presente" if gs is not None else "AUSENTE no gateway")
        return mudo

    def notificacao_servidor(self, gid):
        """O nível de notificação do servidor, do estado do gateway:
        'todas', 'mencoes' ou 'nenhuma'."""
        gs = self._ajustes_do_servidor(gid)
        if gs is None:
            return "mencoes"
        try:
            valor = int(getattr(gs, "level", 1))
        except (TypeError, ValueError):
            valor = 1
        return {0: "todas", 1: "mencoes", 2: "nenhuma"}.get(valor, "mencoes")

    def silenciar_servidor(self, gid, silenciar):
        """Muda o mute do servidor todo nas configurações do usuário."""
        resposta = self._rest(
            "PATCH", "/users/@me/guilds/{guild_id}/settings",
            corpo={"muted": bool(silenciar),
                   "mute_config": {"selected_time_window": 0}
                   if silenciar else None},
            guild_id=int(gid))
        if resposta is not None:
            # aplica AGORA no estado local (o gateway pode demorar a
            # espelhar) — as notificações deste servidor param na hora
            with self._trava:
                if silenciar:
                    self._servidor_mudo[str(gid)] = True
                else:
                    self._servidor_mudo.pop(str(gid), None)
        return resposta is not None

    def silenciar_todos_os_servidores(self):
        """Silencia na conta TODOS os servidores que ainda não estão
        (a opção 'silenciar todos por padrão' e o item do menu)."""
        ok = 0
        for gid in list(self._guilds.keys()):
            try:
                if not self.silenciado_servidor(gid):
                    if self.silenciar_servidor(gid, True):
                        ok += 1
            except Exception:
                log.exception("erro ao silenciar o servidor %s", gid)
        log.info("Discord: silenciados %d servidores de uma vez", ok)
        return ok

    def marcar_tudo_como_lido(self, progresso=None):
        """Marca como lidas TODAS as conversas da conta (canais de texto
        dos servidores e DMs) pelo ack-bulk (lotes de 100). Retorna quantos
        canais foram marcados."""
        if not self._pronto.is_set():
            return 0
        marcos = []
        for cid in list(self._conversas):
            try:
                canal = self._canal(int(cid))
                mid = getattr(canal, "last_message_id", None)
            except Exception:
                mid = None
            if not mid:
                continue
            marcos.append({"channel_id": str(cid), "message_id": str(mid),
                           "read_state_type": 0})
            if progresso:
                progresso(len(marcos))
        feitos = 0
        for i in range(0, len(marcos), 100):
            lote = marcos[i:i + 100]
            resposta = self._rest("POST", "/read-states/ack-bulk",
                                  corpo={"read_states": lote})
            if resposta is not None:
                feitos += len(lote)
            time.sleep(0.3)
        log.info("Discord: ack-bulk em %d canais", feitos)
        return feitos

    def sair_de_servidores(self, ids, progresso=None):
        """Sai dos servidores indicados (IDs), um a um, com pausa. Retorna
        os que deu para deixar."""
        feitos = []
        for gid in ids:
            try:
                resposta = self._rest(
                    "DELETE", "/users/@me/guilds/{guild_id}",
                    guild_id=int(gid))
                if resposta is not None:
                    feitos.append(str(gid))
            except Exception:
                log.exception("não consegui sair do servidor %s", gid)
            time.sleep(0.5)
            if progresso:
                progresso(len(feitos))
        log.info("Discord: saí de %d servidores", len(feitos))
        return feitos

    def _silenciar_padrao(self):
        """A opção 'silenciar todos os servidores por padrão' ligada:
        aplica ao conectar."""
        try:
            if config_global.Config().get("discord_silenciar_todos_padrao"):
                self.silenciar_todos_os_servidores()
        except Exception:
            log.exception("erro no silenciar por padrão")

    def estatisticas_do_servidor(self, gid):
        """As contagens do servidor, para a caixa de estatísticas."""
        guild = self._guild_obj(gid)
        if guild is None:
            return None
        dono = ""
        try:
            dono = getattr(guild.owner, "display_name", "") or ""
        except Exception:
            dono = ""
        membros = int(getattr(guild, "member_count", 0) or 0) or \
            len(getattr(guild, "members", []) or [])
        return {
            "nome": guild.name,
            "membros": membros,
            "canais_texto": len(getattr(guild, "text_channels", []) or []),
            "canais_voz": len(getattr(guild, "voice_channels", []) or []),
            "cargos": len(getattr(guild, "roles", []) or []),
            "dono": dono,
            "criado_em": (guild.created_at.strftime("%d/%m/%Y")
                          if getattr(guild, "created_at", None) else ""),
            "descricao": getattr(guild, "description", "") or "",
        }

    async def _dm_async(self, user_id):
        usuario = await self._client.fetch_user(int(user_id))
        canal = await usuario.create_dm()
        return canal

    def abrir_dm_com(self, user_id):
        """Abre (ou acha) a conversa direta com a pessoa. Devolve
        (ok, conversa_id, nome) — ok falso quando o Discord recusou."""
        if not self._pronto.is_set():
            return False, "", ""
        futuro = asyncio.run_coroutine_threadsafe(
            self._dm_async(user_id), self._loop)
        try:
            canal = futuro.result(20)
        except Exception:
            log.exception("erro ao abrir a conversa direta no Discord")
            return False, "", ""
        if canal is None:
            return False, "", ""
        cid = str(canal.id)
        nome = (getattr(getattr(canal, "recipient", None),
                        "display_name", None)
                or getattr(self, "_nomes", {}).get(str(user_id))
                or "Conversa direta")
        self._conversa_de(cid, nome, "privada")
        return True, cid, nome

    def meu_perfil(self):
        """O perfil da conta: {'nome', 'recado'} para o editor, mais as
        contagens para a caixa de leitura."""
        if self._client is None or self._client.user is None:
            raise ErroPerfil("A conta não está conectada.")
        usuario = self._client.user
        perfil = {
            "nome": getattr(usuario, "global_name", None)
            or getattr(usuario, "display_name", "") or "",
            "recado": getattr(usuario, "bio", "") or "",
            "usuario": getattr(usuario, "name", "") or "",
            "id": str(getattr(usuario, "id", "") or ""),
            "servidores": len(self._client.guilds),
            "canais_texto": sum(len(g["canais"]) for g in
                                self._guilds.values()),
        }
        try:
            perfil["criado_em"] = usuario.created_at.strftime("%d/%m/%Y")
        except Exception:
            perfil["criado_em"] = ""
        return perfil

    def salvar_perfil(self, mudancas, foto=None):
        """Grava o nome (global_name) e o recado (bio) na conta. A foto
        ainda não troca por aqui."""
        feitos, erros = [], []
        if "nome" in mudancas:
            resposta = self._rest("PATCH", "/users/@me",
                                  corpo={"global_name": mudancas["nome"]})
            if resposta is None:
                erros.append(("nome", "o Discord recusou a mudança"))
            else:
                feitos.append("nome")
        if "recado" in mudancas:
            resposta = self._rest("PATCH", "/users/@me/profile",
                                  corpo={"bio": mudancas["recado"]})
            if resposta is None:
                erros.append(("recado", "o Discord recusou a mudança"))
            else:
                feitos.append("recado")
        if foto:
            erros.append(("foto", "a foto do Discord ainda não troca por "
                                  "aqui"))
        return feitos, erros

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
                    conv.somente_leitura = not canal.get("posso_enviar", True)
                convs.append(conv)
        if convs:
            try:
                self.banco.salvar_conversas(convs)
            except Exception:
                log.exception("erro ao salvar as conversas do Discord")
        try:
            todas = self.banco.conversas(self.conta.id)
        except Exception:
            todas = []
        self.barramento.publicar(ev.ConversasAtualizadas(self.conta.id,
                                                         todas))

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
    async def _canal_async(self, conversa_id):
        """O canal da conversa, incluindo DMs (fetch_channel como último
        recurso e guardado em cache — o READY da lib não traz todos)."""
        canal = self._canal(int(conversa_id))
        if canal is not None:
            return canal
        try:
            canal = await self._client.fetch_channel(int(conversa_id))
        except Exception:
            log.exception("canal %s não achado no Discord", conversa_id)
            return None
        with self._trava:
            self._canais_dm[int(conversa_id)] = canal
        return canal

    def _canal_guardado(self, conversa_id):
        with self._trava:
            return self._canais_dm.get(int(conversa_id))

    def carregar_mensagens(self, conversa_id, limite=50):
        """As mensagens guardadas na hora; a leitura do canal roda em
        segundo plano e chega como ev.MensagensCarregadas (o gateway segue
        ouvindo em tempo real durante isso)."""
        guardadas = []
        try:
            guardadas = self.banco.mensagens(self.conta.id, conversa_id,
                                             limite)
        except Exception:
            log.exception("erro ao ler as mensagens guardadas")
        if self._pronto.is_set():
            threading.Thread(
                target=self._historico_em_segundo_plano,
                args=(conversa_id, limite), daemon=True,
                name="discord-historico").start()
        return guardadas

    def _historico_em_segundo_plano(self, conversa_id, limite):
        """A leitura do histórico fora da interface; o resultado chega como
        ev.MensagensCarregadas (sem 403 silencioso: avisa a pessoa)."""
        futuro = asyncio.run_coroutine_threadsafe(
            self._ler_historico_async(conversa_id, limite), self._loop)
        try:
            brutas = futuro.result(30)
        except discord.errors.Forbidden:
            log.warning("sem acesso ao histórico do canal %s", conversa_id)
            self.barramento.publicar(ev.Aviso(
                self.conta.id, "A conta não pode ler o histórico deste "
                "canal no Discord."))
            return
        except Exception:
            log.exception("erro ao ler o histórico do canal")
            self.barramento.publicar(ev.Aviso(
                self.conta.id, "Não consegui ler o histórico deste canal."))
            return
        if brutas is None:
            return
        msgs = [self._mensagem_do_discord(conversa_id, m)
                for m in reversed(brutas)]
        try:
            self.banco.salvar_mensagens(msgs)
        except Exception:
            log.exception("erro ao salvar o histórico")
        self.barramento.publicar(ev.MensagensCarregadas(
            self.conta.id, conversa_id, msgs))

    async def _ler_historico_async(self, conversa_id, limite):
        canal = await self._canal_async(conversa_id)
        if canal is None:
            return None
        return [m async for m in canal.history(limit=limite)]

    async def _ler_historico(self, canal, limite):
        return [m async for m in canal.history(limit=limite)]

    async def _enviar_async(self, conversa_id, texto, anexo=None,
                            resposta_a=""):
        canal = await self._canal_async(conversa_id)
        if canal is None:
            return None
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
        if not self._pronto.is_set():
            self._envio_falhou(conversa_id, texto or "",
                               "sem conexão com o Discord")
            return
        futuro = asyncio.run_coroutine_threadsafe(
            self._enviar_async(conversa_id, texto, anexo, resposta_a),
            self._loop)
        try:
            enviado = futuro.result(60)
        except Exception as e:
            log.exception("erro ao enviar mensagem no Discord")
            self._envio_falhou(conversa_id, texto or "", e)
            return
        if enviado is None:
            self._envio_falhou(conversa_id, texto or "",
                               "canal não achado no Discord")
            return
        msg = self._mensagem_do_discord(conversa_id, enviado)
        msg.minha = True
        with self._trava:
            self._enviadas.append(str(msg.id))
        try:
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao salvar a mensagem enviada")
        if anexo and getattr(anexo, "caminho", None) and \
                os.path.isfile(anexo.caminho):
            # a cópia da mídia enviada: sem registrar, a mensagem fica
            # "não abrível" (o gerente de mídias acha que falta baixar)
            try:
                from aurora_social.midia import armazem
                destino = armazem.guardar_enviada(
                    msg, anexo.caminho,
                    mover=bool(getattr(anexo, "temporario", False)))
                self.banco.registrar_midia(
                    msg.conta_id, msg.conversa_id, msg.id, msg.tipo, destino,
                    os.path.getsize(destino), time.time())
            except Exception:
                log.exception("não consegui guardar a cópia da mídia enviada",
                              exc_info=True)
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
        mudo = (conv.silenciada()
                or self._servidor_mudo.get(self._guild_do_canal(cid), False))
        nivel = self._nivel_efetivo(cid, self._guild_do_canal(cid))
        menciona = bool(getattr(m, "mention_everyone", False)) or (
            self._client.user in (getattr(m, "mentions", None) or [])
            if self._client is not None and getattr(self._client, "user",
                                                    None) else False)
        if nivel == 2:
            mudo = True
        elif nivel == 1 and not menciona and not msg.minha:
            mudo = True
        self.barramento.publicar(ev.MensagemNova(
            msg, conversa=conv, enviada_daqui=False,
            silenciosa=bool(mudo)))

    def _mensagem_do_discord(self, conversa_id, m):
        import re
        tipo = modelos.TEXTO
        nome_arquivo = ""
        tamanho = 0
        url = ""
        anexos = list(getattr(m, "attachments", None) or [])
        if anexos:
            a = anexos[0]
            nota = False
            try:
                nota = bool(a.is_voice_message())
            except Exception:
                nota = False
            mime = getattr(a, "content_type", "") or ""
            if nota or mime.startswith("audio/"):
                tipo = modelos.VOZ if nota else modelos.AUDIO
            elif mime.startswith("image/"):
                tipo = modelos.FOTO
            elif mime.startswith("video/"):
                tipo = modelos.VIDEO
            else:
                tipo = modelos.DOCUMENTO
            nome_arquivo = getattr(a, "filename", "") or ""
            tamanho = getattr(a, "size", 0) or 0
            url = getattr(a, "url", "") or ""
        else:
            stickers = list(getattr(m, "stickers", None) or [])
            if stickers:
                s = stickers[0]
                tipo = modelos.FIGURINHA
                nome_arquivo = getattr(s, "name", "") or "figurinha"
                tamanho = getattr(s, "size", 0) or 0
                url = getattr(s, "url", "") or ""
        # o texto legível: emojis custom (<:nome:id>) viram :nome: e as
        # menções de usuário/canal resolvem pelo que a conta conhece
        texto = m.content or ""
        # mensagens de sistema do Discord (tipo diferente de 0, como "tal
        # pessoa fixou uma mensagem neste canal") vêm SEM conteúdo: sem
        # isto a linha na lista fica só com a hora ("15:17")
        if not texto:
            try:
                tipo_msg = int(getattr(m.type, "value", m.type or 0))
            except Exception:
                tipo_msg = 0
            texto = {
                1: "entrou na conversa",
                2: "saiu da conversa",
                3: "iniciou uma chamada",
                4: "mudou o nome do canal",
                5: "mudou o ícone do canal",
                6: "fixou uma mensagem neste canal",
                7: "entrou no servidor",
                8: "impulsionou o servidor",
                9: "impulsionou o servidor",
                10: "impulsionou o servidor",
                11: "impulsionou o servidor",
                12: "seguiu este canal",
                18: "criou um tópico",
                27: "iniciou uma apresentação",
                28: "encerrou a apresentação",
                46: "encerrou uma enquete",
            }.get(tipo_msg, "") if tipo_msg else ""
        texto = re.sub(r"<a?:([^\W\d_][\w]*):\d+>", r":\1:", texto)

        def _nome_da_mencao(match):
            uid = match.group(1)
            nome = self._nomes.get(uid)
            if nome:
                return "@%s" % nome
            if self._client is not None:
                for guild in self._client.guilds:
                    membro = guild.get_member(int(uid)) if uid.isdigit() \
                        else None
                    if membro is not None:
                        return "@%s" % (getattr(membro, "display_name", "")
                                        or uid)
            return "@%s" % uid

        texto = re.sub(r"<@!?(\d+)>", _nome_da_mencao, texto)

        def _canal_da_mencao(match):
            cid_m = match.group(1)
            canal = self._canal(cid_m)
            nome = getattr(canal, "name", "") if canal is not None else ""
            return "#%s" % (nome or cid_m)

        texto = re.sub(r"<#(\d+)>", _canal_da_mencao, texto)

        # a prévia de link: o primeiro embed de link da mensagem, no mesmo
        # formato do WhatsApp/Telegram ({url, titulo, descricao, site})
        previa = None
        for embed in (getattr(m, "embeds", None) or []):
            if getattr(embed, "title", "") or getattr(embed, "description",
                                                      ""):
                site = ""
                autor = getattr(embed, "author", None)
                if autor is not None and getattr(autor, "name", ""):
                    site = autor.name
                elif getattr(embed, "url", None):
                    site = (embed.url.split("/")[2]
                            if len(embed.url.split("/")) > 2 else "")
                previa = modelos.previa_de_link(
                    getattr(embed, "url", "") or "",
                    getattr(embed, "title", "") or "",
                    getattr(embed, "description", "") or "", site)
                break

        extras_dados = {}
        if url:
            extras_dados["url"] = url
        # o nome técnico da gravação (voz-<timestamp>.ogg) não entra na
        # mensagem: a linha leria "áudio, voz-1797353210348.ogg, 7 KB"
        if tipo in (modelos.VOZ, modelos.AUDIO) and \
                nome_arquivo.startswith("voz-"):
            nome_arquivo = ""
        autor = getattr(m.author, "display_name", None) or ""
        minha = False
        if self._client is not None and getattr(self._client, "user", None):
            minha = m.author == self._client.user
        fixada = False
        try:
            fixada = bool(m.pinned)
        except Exception:
            fixada = False
        if fixada:
            extras_dados["fixada"] = True
        if previa:
            extras_dados["previa"] = previa
        extras = (json.dumps(extras_dados, ensure_ascii=False)
                  if extras_dados else "")
        return modelos.Mensagem(
            conta_id=self.conta.id, conversa_id=conversa_id, id=str(m.id),
            autor=autor, minha=minha,
            data=m.created_at.timestamp(), tipo=tipo,
            texto=texto, nome_arquivo=nome_arquivo,
            tamanho=tamanho, extras=extras)

    def _canal(self, canal_id):
        if self._client is None:
            return None
        for guild in self._client.guilds:
            canal = guild.get_channel_or_thread(canal_id) or \
                    guild.get_channel(canal_id)
            if canal is not None:
                return canal
        try:
            privadas = dict(self._client.private_channels)
            if int(canal_id) in privadas:
                return privadas[int(canal_id)]
        except Exception:
            pass
        return None

    # ------------------------------------------------------------ lidas
    async def _ack_async(self, conversa_id):
        canal = await self._canal_async(conversa_id)
        if canal is None:
            return False
        await canal.ack()
        return True

    def marcar_como_lida(self, conversa_id):
        try:
            self.banco.atualizar_conversa(self.conta.id, conversa_id,
                                          nao_lidas=0)
        except Exception:
            log.exception("erro ao zerar não lidas do Discord")
        if not self._pronto.is_set():
            return
        futuro = asyncio.run_coroutine_threadsafe(
            self._ack_async(conversa_id), self._loop)
        try:
            futuro.result(15)
        except Exception:
            log.exception("erro ao marcar como lida no Discord")

    # ---------------------------------------------------------- edições
    def editar_mensagem(self, msg, texto):
        if not self._pronto.is_set():
            return
        canal = self._canal(int(msg.conversa_id))
        if canal is None:
            return
        futuro = asyncio.run_coroutine_threadsafe(
            canal.fetch_message(int(msg.id)), self._loop)
        try:
            alvo = futuro.result(15)
            if alvo is None:
                return
            fut2 = asyncio.run_coroutine_threadsafe(
                alvo.edit(content=texto), self._loop)
            fut2.result(15)
        except Exception:
            log.exception("erro ao editar no Discord")
            return
        msg.texto = texto
        modelos.atualizar_extras(msg, editada=True)
        try:
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao salvar a edição")
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, msg.conversa_id, msg, "editada"))

    def _editar_veio(self, payload):
        """Uma mensagem mudou no Discord (de outro lado): atualiza e avisa."""
        dados = payload.data if hasattr(payload, "data") else {}
        mid = str((dados or {}).get("id") or "")
        if not mid:
            return
        conteudo = (dados or {}).get("content")
        if conteudo is None:
            return
        canal_id = str((dados or {}).get("channel_id") or "")
        msg = self.banco.mensagem(self.conta.id, canal_id, mid)
        if msg is None:
            return
        msg.texto = conteudo or ""
        modelos.atualizar_extras(msg, editada=True)
        try:
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao salvar a edição do gateway")
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, canal_id, msg, "editada"))

    def _apagada_veio(self, payload):
        """A mensagem saiu no Discord (outro aparelho): avisa a janela."""
        dados = payload.data if hasattr(payload, "data") else {}
        canal_id = str((dados or {}).get("channel_id") or "")
        mid = str((dados or {}).get("id") or "")
        if canal_id and mid:
            self.barramento.publicar(ev.MensagemApagadaNoCelular(
                self.conta.id, canal_id, mid))

    # ----------------------------------------------------------- apagar
    def apagar_mensagem(self, mensagem, para_todos=False):
        if not self._pronto.is_set():
            return False
        canal = self._canal(int(mensagem.conversa_id))
        if canal is None:
            return False
        futuro = asyncio.run_coroutine_threadsafe(
            canal.fetch_message(int(mensagem.id)), self._loop)
        try:
            alvo = futuro.result(15)
            if alvo is None:
                return False
            apagar = asyncio.run_coroutine_threadsafe(
                alvo.delete(), self._loop)
            apagar.result(15)
            return True
        except Exception:
            log.exception("erro ao apagar a mensagem no Discord")
            return False

    # ---------------------------------------------------------- reações
    def reagir(self, mensagem, emoji):
        if not self._pronto.is_set():
            return
        canal = self._canal(int(mensagem.conversa_id))
        if canal is None:
            return

        def trabalho():
            futuro = asyncio.run_coroutine_threadsafe(
                canal.fetch_message(int(mensagem.id)), self._loop)
            try:
                alvo = futuro.result(15)
                if alvo is None:
                    return
                if emoji:
                    fut2 = asyncio.run_coroutine_threadsafe(
                        alvo.add_reaction(emoji), self._loop)
                else:
                    fut2 = asyncio.run_coroutine_threadsafe(
                        alvo.remove_reaction(emoji, self._client.user),
                        self._loop)
                fut2.result(15)
            except Exception:
                log.exception("erro ao reagir no Discord")
                self.barramento.publicar(ev.Aviso(
                    self.conta.id, "Não consegui reagir no Discord."))
                return
            atualizada = modelos.Mensagem(
                conta_id=mensagem.conta_id,
                conversa_id=mensagem.conversa_id, id=mensagem.id,
                autor=mensagem.autor, minha=mensagem.minha,
                data=mensagem.data, tipo=mensagem.tipo, texto=mensagem.texto,
                extras=mensagem.extras)
            reacoes = list(modelos.extras_de(mensagem)["reacoes"])
            if emoji:
                reacoes.append({"id": emoji, "quem": "Você", "emoji": emoji,
                                "minha": True})
            else:
                reacoes = [r for r in reacoes
                           if not (r.get("minha") or r.get("quem") == "Você")]
            modelos.atualizar_extras(atualizada, reacoes=reacoes)
            try:
                self.banco.salvar_mensagens([atualizada])
            except Exception:
                log.exception("erro ao salvar a reação")
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, mensagem.conversa_id, atualizada, "reacao",
                "Você", emoji))

        threading.Thread(target=trabalho, daemon=True,
                         name="discord-reagir").start()

    def _reacao_veio(self, payload, entrou):
        """Reação de qualquer pessoa que chegou pelo gateway."""
        dados = getattr(payload, "data", None) or {}
        canal_id = str(dados.get("channel_id") or "")
        mid = str(dados.get("message_id") or "")
        emoji = getattr(getattr(payload, "emoji", None), "name", None) or ""
        user_id = str(dados.get("user_id") or "")
        if not (canal_id and mid and emoji):
            return
        msg = self.banco.mensagem(self.conta.id, canal_id, mid)
        if msg is None:
            return
        minha = (self._client is not None
                 and str(getattr(self._client.user, "id", "")) == user_id)
        quem = ("Você" if minha
                else self._nome_de(user_id, dados.get("guild_id")))
        reacoes = [r for r in modelos.extras_de(msg)["reacoes"]
                   if r.get("id") != "%s|%s" % (emoji, user_id)]
        if entrou:
            reacoes.append({"id": "%s|%s" % (emoji, user_id),
                            "quem": quem, "emoji": emoji, "minha": minha})
        modelos.atualizar_extras(msg, reacoes=reacoes)
        try:
            self.banco.salvar_mensagens([msg])
        except Exception:
            log.exception("erro ao salvar a reação do gateway")
        self.barramento.publicar(ev.MensagemAtualizada(
            self.conta.id, canal_id, msg, "reacao", quem,
            emoji if entrou else ""))

    def _nome_de(self, user_id, guild_id=""):
        if not user_id:
            return ""
        with self._trava:
            nome = self._nomes.get(user_id)
        if nome:
            return nome
        nome = ""
        if self._client is not None:
            for guild in self._client.guilds:
                membro = guild.get_member(int(user_id)) if \
                    str(user_id).isdigit() else None
                if membro is not None:
                    nome = getattr(membro, "display_name", "") or \
                        getattr(membro, "name", "")
                    break
            if not nome and str(user_id).isdigit():
                try:
                    futuro = asyncio.run_coroutine_threadsafe(
                        self._client.fetch_user(int(user_id)), self._loop)
                    usuario = futuro.result(10)
                    nome = getattr(usuario, "display_name", "") or \
                        getattr(usuario, "name", "")
                except Exception:
                    nome = ""
        if not nome:
            nome = user_id
        with self._trava:
            self._nomes[user_id] = nome
        return nome

    # ------------------------------------------------------------- fixas
    def fixar_mensagem(self, mensagem, fixar, segundos=0):
        if not self._pronto.is_set():
            return
        canal = self._canal(int(mensagem.conversa_id))
        if canal is None:
            return

        def trabalho():
            futuro = asyncio.run_coroutine_threadsafe(
                canal.fetch_message(int(mensagem.id)), self._loop)
            try:
                alvo = futuro.result(15)
                if alvo is None:
                    return
                fut2 = asyncio.run_coroutine_threadsafe(
                    alvo.pin() if fixar else alvo.unpin(), self._loop)
                fut2.result(15)
            except Exception:
                log.exception("erro ao fixar no Discord")
                self.barramento.publicar(ev.Aviso(
                    self.conta.id, "Não consegui fixar a mensagem no Discord."))
                return
            msg = mensagem
            modelos.atualizar_extras(msg, fixada=True if fixar else False)
            try:
                self.banco.salvar_mensagens([msg])
            except Exception:
                log.exception("erro ao salvar a fixada")
            self.barramento.publicar(ev.MensagemAtualizada(
                self.conta.id, msg.conversa_id, msg, "fixada",
                quem="Você"))
            log.info("Discord: fixar mensagem %s fixar=%s ok",
                     msg.id, fixar)

        threading.Thread(target=trabalho, daemon=True,
                         name="discord-fixar").start()

    def fixadas_no_servico(self, conversa_id):
        """As mensagens fixadas do canal, prontas para a caixa de leitura:
        [(id, autor, texto)]."""
        if not self._pronto.is_set():
            return None
        futuro = asyncio.run_coroutine_threadsafe(
            self._fixadas_async(conversa_id), self._loop)
        try:
            brutas = futuro.result(20)
        except Exception:
            log.exception("erro ao ler as fixadas do canal")
            return None
        if brutas is None:
            return None
        ids = {str(m.id) for m in brutas}
        fora = []
        for m in brutas:
            x = self.banco.mensagem(self.conta.id, conversa_id, str(m.id))
            if x is None:
                nova = self._mensagem_do_discord(conversa_id, m)
                modelos.atualizar_extras(nova, fixada=True)
                fora.append(nova)
            elif not modelos.extras_de(x)["fixada"]:
                modelos.atualizar_extras(x, fixada=True)
                try:
                    self.banco.salvar_mensagens([x])
                except Exception:
                    log.exception("erro ao salvar a fixada")
        for x in self.banco.mensagens_fixadas(self.conta.id, conversa_id):
            if x.id not in ids:
                modelos.atualizar_extras(x, fixada=False)
                try:
                    self.banco.salvar_mensagens([x])
                except Exception:
                    log.exception("erro ao desafixar")
        return fora

    async def _fixadas_async(self, conversa_id):
        canal = await self._canal_async(conversa_id)
        if canal is None:
            return None
        return await canal.pins()

    # ---------------------------------------------------------- silenciar
    def silenciar_conversa(self, conversa_id, silenciar, segundos=0):
        """Silencia o canal nas configurações do usuário do servidor: os
        overrides atuais vêm do gateway (a rota REST de leitura não
        existe) e o PATCH manda o mapa com o canal mudado."""
        if not self._pronto.is_set():
            return False
        gid = self._guild_do_canal(conversa_id)
        if not gid:
            return False
        gs = self._ajustes_do_servidor(gid)
        if gs is None:
            return False
        overrides = {}
        for override in getattr(gs, "channel_overrides", []) or []:
            cid_o = str(getattr(override, "_channel_id", "") or "")
            if cid_o:
                overrides[cid_o] = {"muted": bool(override.muted)}
        overrides[str(conversa_id)] = {"muted": bool(silenciar)}
        resposta = self._rest(
            "PATCH", "/users/@me/guilds/{guild_id}/settings",
            corpo={"channel_overrides": overrides}, guild_id=int(gid))
        return resposta is not None

    # ---------------------------------------------------------- grupo
    def pode_fixar_no_canal(self, conversa_id):
        """Fixar mensagem depende de gerenciar mensagens no canal (só
        aparece no menu quando a conta tem o cargo com essa permissão)."""
        canal = self._canal(int(conversa_id)) if self._pronto.is_set() else None
        guild = getattr(canal, "guild", None) if canal is not None else None
        eu = getattr(guild, "me", None) if guild is not None else None
        if eu is None:
            return False
        try:
            return bool(canal.permissions_for(eu).manage_messages)
        except Exception:
            return False

    def comandos_do_robo(self, conversa_id):
        """Os comandos de barra do servidor (os application commands
        registrados nele). Executar a interação em si a biblioteca 2.1 de
        conta de usuário ainda não faz: o texto do comando vai como
        mensagem."""
        if not self._pronto.is_set():
            return {"comandos": [], "menu": None, "privacidade": ""}
        gid = self._guild_do_canal(str(conversa_id))
        if not gid:
            return {"comandos": [], "menu": None, "privacidade": ""}
        resposta = self._rest(
            "GET", "/guilds/{guild_id}/application-commands",
            guild_id=int(gid))
        comandos = []
        for c in resposta or []:
            nome = "/%s" % (c.get("name") or "")
            comandos.append((nome, c.get("description") or ""))
        return {"comandos": comandos, "menu": None, "privacidade": ""}

    def detalhes_do_grupo(self, conversa_id):
        """Os participantes do servidor, para as menções (@) na janela."""
        if not self._pronto.is_set() or self._client is None:
            return None
        canal = self._canal(int(conversa_id))
        if canal is None or getattr(canal, "guild", None) is None:
            return None
        participantes = []
        for membro in list(getattr(canal.guild, "members", []) or [])[:500]:
            participantes.append({
                "id": str(membro.id),
                "nome": getattr(membro, "display_name", "") or "",
                "telefone": "",
                "admin": bool(getattr(membro, "guild_permissions", None)
                              and membro.guild_permissions.administrator),
                "dono": str(getattr(canal.guild, "owner_id", "")) ==
                        str(membro.id),
                "eu": membro == self._client.user,
            })
        return {"nome": canal.guild.name, "participantes": participantes}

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
        """Chamada de voz pela DM (ou entrada num canal de voz): entra na
        sala com o microfone configurado e transmite de verdade. A janela
        de chamada abre na hora (EstadoChamada antes da conexão)."""
        conversa = self._conversas.get(str(conversa_id))
        nome = getattr(conversa, "nome", "") if conversa else ""
        grupo = bool(conversa and conversa.tipo == "grupo")
        if not nome:
            canal = self._canal(int(conversa_id)) \
                if self._pronto.is_set() else None
            nome = getattr(canal, "name", "") or "Sala de voz"
            grupo = True
        log.info("Discord: ligar %s (mic=%r)", nome, microfone)
        gente = []
        try:
            gid = self._guild_do_canal(conversa_id)
            if gid:
                salas = self.quem_esta_na_sala(gid)
                gente = salas.get(str(conversa_id), [])
        except Exception:
            gente = []
        self.barramento.publicar(ev.EstadoChamada(
            self.conta.id, str(conversa_id), "em chamada",
            nome=nome, grupo=True,
            participantes=tuple((uid, nome_g, _CH_CONECTADO)
                                for uid, nome_g in gente),
            suporta_video=False, suporta_tela=False, suporta_som_pc=False,
            suporta_adicionar=False, suporta_gravar=False))
        voz = self._entrar_voz(conversa_id, microfone)
        if voz is None:
            self.barramento.publicar(ev.EstadoChamada(
                self.conta.id, str(conversa_id), "encerrada",
                nome=nome, motivo="falha",
                erro="não consegui entrar na sala de voz"))
            return None
        self._chamada_canal = str(conversa_id)
        self._ultimos_participantes = ()
        self._ultimo_mudo = None
        # depois de CONECTAR, republica com a lista atualizada da sala
        self._publicar_participantes_da_chamada(conversa_id, nome)
        return voz

    def _lista_dos_participantes(self, conversa_id):
        """[(id, nome)] de quem está na sala do canal de voz agora."""
        try:
            gid = self._guild_do_canal(conversa_id)
            if gid:
                return self.quem_esta_na_sala(gid).get(str(conversa_id),
                                                       [])
        except Exception:
            pass
        return []

    def _publicar_participantes_da_chamada(self, conversa_id=None, nome=None):
        """Republica o EstadoChamada com quem está na sala (inclui a mim
        assim que o gateway confirma a minha entrada). Só publica quando a
        lista muda."""
        conversa_id = str(conversa_id or self._chamada_canal or "")
        if not conversa_id or self._voz is None:
            return
        gente = self._lista_dos_participantes(conversa_id)
        try:
            gid_d = self._guild_do_canal(conversa_id)
            g_d = self._guild_obj(gid_d) if gid_d else None
            vs = getattr(g_d, "_voice_states", {}) if g_d else {}
            log.info("Discord: sala %s — gente=%d, voice_states=%d %s",
                     conversa_id, len(gente), len(vs or {}),
                     {str(k): str(v.channel.id if getattr(v, "channel", None)
                                     else None)
                      for k, v in (vs or {}).items()})
        except Exception:
            log.exception("diagnóstico dos participantes")
        lista = tuple((uid, nome_g, _CH_CONECTADO) for uid, nome_g in gente)
        mudo_agora = bool(self._voz_mudo)
        if lista == self._ultimos_participantes and \
                mudo_agora == getattr(self, "_ultimo_mudo", None):
            return
        self._ultimos_participantes = lista
        self._ultimo_mudo = mudo_agora
        if nome is None:
            canal = self._canal(int(conversa_id))
            nome = getattr(canal, "name", "") or "Sala de voz"
        self.barramento.publicar(ev.EstadoChamada(
            self.conta.id, conversa_id, "em chamada", nome=nome, grupo=True,
            participantes=lista, mudo=mudo_agora,
            suporta_video=False, suporta_tela=False, suporta_som_pc=False,
            suporta_adicionar=False, suporta_gravar=False))

    def _ao_mudar_estado_de_voz(self, membro, antes, depois):
        """Alguém entrou/saiu/mudou de sala: se for na minha sala (ou eu),
        atualiza a lista de quem está na chamada; se EU fui movido para
        outra sala, a chamada passa a ser a sala nova (a janela reseta)."""
        if self._voz is None or not self._chamada_canal:
            return
        eu = getattr(getattr(self._client, "user", None), "id", None)
        sou_eu = eu is not None and \
            str(getattr(membro, "id", "")) == str(eu)
        if sou_eu:
            # silenciado pelo próprio botão (self_mute) OU pela sala
            # (mute do servidor): os dois valem para o botão da chamada
            self._voz_mudo = bool(getattr(depois, "self_mute", False)
                                  or getattr(depois, "mute", False))
            self._voz_surdo = bool(getattr(depois, "self_deaf", False)
                                   or getattr(depois, "deaf", False))
            canal_depois = getattr(getattr(depois, "channel", None), "id",
                                   None)
            if canal_depois is None:
                antigo = str(self._chamada_canal)
                log.info("Discord: saí da sala de voz %s (por fora)", antigo)
                self._chamada_canal = ""
                self._ultimos_participantes = ()
                self._ultimo_mudo = None
                self.barramento.publicar(ev.EstadoChamada(
                    self.conta.id, antigo, "encerrada", motivo="normal"))
                return
            if str(canal_depois) != str(self._chamada_canal):
                log.info("Discord: fui movido para a sala %s (era %s)",
                         canal_depois, self._chamada_canal)
                self._chamada_canal = str(canal_depois)
                self._ultimos_participantes = ()
                self._ultimo_mudo = None
                self._publicar_participantes_da_chamada(self._chamada_canal)
                return
        meu_canal = str(self._chamada_canal)
        relevantes = set()
        for estado in (antes, depois):
            canal = getattr(estado, "channel", None)
            if canal is not None:
                relevantes.add(str(getattr(canal, "id", "")))
        if meu_canal not in relevantes:
            return
        log.info("Discord: estado de voz de %s mudou (na sala %s)",
                 getattr(membro, "display_name", "?"), meu_canal)
        self._publicar_participantes_da_chamada(meu_canal)

    def atender_chamada(self, conversa_id, microfone="", saida=""):
        return self._entrar_voz(conversa_id, microfone)

    def _entrar_voz(self, canal_id, microfone=""):
        canal = self._canal(int(canal_id)) if self._pronto.is_set() else None
        if canal is None:
            log.warning("canal de voz %s não achado no Discord", canal_id)
            return None
        if not hasattr(canal, "connect"):
            log.warning("canal %s não é de voz", canal_id)
            return None
        log.info("Discord: entrando na sala de voz %s", canal.name)
        futuro = asyncio.run_coroutine_threadsafe(
            canal.connect(self_deaf=False), self._loop)
        try:
            voz = futuro.result(30)
            self._voz = voz
            log.info("entrou no canal de voz %s", canal.name)
            if microfone:
                self.falar_no_canal(True, microfone)
            return voz
        except Exception:
            log.exception("erro ao entrar no canal de voz")
            self._voz = None
            return None

    def falar_no_canal(self, falar, microfone=""):
        """A voz REAL: transmite o microfone para o canal — o ffmpeg
        captura pelo dshow (Windows) ou pulse (Linux) e o VoiceClient
        empacota em opus. (Ouvir os outros ao vivo a biblioteca 2.1 ainda
        não expõe; gravação dos outros não existe nela.)"""
        voz = self._voz
        if voz is None:
            return False
        if not falar:
            try:
                voz.stop()
            except Exception:
                pass
            self._voz_tarefa = None
            return True
        if self._voz_tarefa is not None:
            return True
        import sys
        if sys.platform.startswith("linux"):
            # PipeWire/PulseAudio: sem o dshow do Windows
            antes = "-f pulse -i %s" % (microfone or "default")
        else:
            antes = '-f dshow -i audio="%s"' % microfone
        fonte = discord.FFmpegOpusAudio(
            before_options=antes, options="-b:a 64k")
        try:
            voz.play(fonte)
        except Exception:
            log.exception("erro ao transmitir o microfone")
            return False
        self._voz_tarefa = fonte
        return True

    def encerrar_chamada(self, conversa_id):
        voz = self._voz
        conversa = self._conversas.get(str(conversa_id))
        if voz:
            try:
                voz.stop()
            except Exception:
                pass
            self._voz_tarefa = None
            futuro = asyncio.run_coroutine_threadsafe(
                voz.disconnect(), self._loop)
            try:
                futuro.result(15)
            except Exception:
                log.exception("erro ao sair do canal de voz")
            finally:
                self._voz = None
                self._chamada_canal = ""
                self._ultimos_participantes = ()
                self._ultimo_mudo = None
            self.barramento.publicar(ev.EstadoChamada(
                self.conta.id, str(conversa_id), "encerrada",
                nome=getattr(conversa, "nome", ""), motivo="normal"))

    def _mudar_estado_de_voz(self, conversa_id, self_mute=None, self_deaf=None):
        """Muda o próprio estado no canal de voz pela via da lib:
        guild.change_voice_state(channel, self_mute, self_deaf). O antigo
        main_voice_ws.voice_state_update não existe na lib 2.1 e explodia
        antes de a janela falar/atualizar o botão."""
        canal = self._canal(int(conversa_id)) if conversa_id else None
        guild = getattr(canal, "guild", None) if canal else None
        if guild is None or self._loop is None:
            log.warning("estado de voz: canal %s não achado", conversa_id)
            return False
        if self_mute is not None:
            self._voz_mudo = bool(self_mute)
        if self_deaf is not None:
            self._voz_surdo = bool(self_deaf)

        async def trabalho():
            await guild.change_voice_state(
                channel=canal, self_mute=self._voz_mudo,
                self_deaf=self._voz_surdo)

        futuro = asyncio.run_coroutine_threadsafe(trabalho(), self._loop)
        try:
            futuro.result(10)
            return True
        except Exception:
            log.exception("erro ao mudar o estado de voz")
            return False

    def silenciar_chamada(self, conversa_id, silenciar):
        ok = self._mudar_estado_de_voz(conversa_id, self_mute=silenciar)
        if ok and silenciar and self._voz is not None and \
                self._voz_tarefa is not None:
            try:
                self._voz.stop()
            except Exception:
                pass
            self._voz_tarefa = None
        return ok

    def permanecer_na_chamada(self, conversa_id):
        return None

    def ensurdecer_chamada(self, conversa_id, ensurdecer):
        """Deixa de OUVIR a sala (self_deaf do Discord) — o silêncio do
        microfone vai junto, como no cliente real."""
        return self._mudar_estado_de_voz(
            conversa_id, self_mute=ensurdecer, self_deaf=ensurdecer)

    def quem_esta_na_sala(self, gid):
        """{id do canal de voz: [(id, nome) dos membros conectados]}."""
        guild = self._guild_obj(gid)
        if guild is None:
            return {}
        salas = {}
        for canal in getattr(guild, "voice_channels", []) or []:
            conectados = [(str(m.id), getattr(m, "display_name", ""))
                          for m in getattr(canal, "members", []) or []]
            if conectados:
                salas[str(canal.id)] = conectados
        return salas

    def desconectar_da_sala(self, gid, user_id):
        """Tira o membro DA SALA DE VOZ: PATCH do membro com channel_id
        nulo (a rota voice-states devolve 400 50024 'ação impossível nesse
        tipo de canal'). Serve para mim e para os outros."""
        resposta = self._rest(
            "PATCH", "/guilds/{guild_id}/members/{user_id}",
            corpo={"channel_id": None}, guild_id=int(gid),
            user_id=int(user_id))
        return resposta is not None
