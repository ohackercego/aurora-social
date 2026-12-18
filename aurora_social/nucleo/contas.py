# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Liga, desliga e registra as contas. Cada conta tem o seu provedor.

Uma conta nova so e gravada na configuracao depois que o login termina
(evento ContaPronta); se a pessoa cancelar, nada fica para tras.
"""
import glob
import logging
import os
import time
import uuid

from aurora_social import config
from aurora_social.midia import armazem
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import modulos
from aurora_social.nucleo.modelos import Conta

log = logging.getLogger("aurora_social.contas")


class Contas:
    def __init__(self, cfg, banco, barramento, pedir, credenciais_telegram,
                 fabrica=None, motor_navegador=None):
        """pedir(conta, etapa, erro) -> texto ou None (bloqueia a thread do
        provedor). credenciais_telegram() -> (api_id, api_hash) ou None.
        motor_navegador: MotorNavegador (Meet/Teams) compartilhado, ou None."""
        self.cfg = cfg
        self.banco = banco
        self.barramento = barramento
        self.pedir = pedir
        self.motor_navegador = motor_navegador
        self.credenciais_telegram = credenciais_telegram
        self.fabrica = fabrica or self._criar_provedor
        self.provedores = {}
        self.contas = {}
        self._novas = set()
        self._historico = {}      # conta_id -> opcao de historico (WhatsApp)
        barramento.ouvir(self._ao_evento)

    @staticmethod
    def modulo_ausente(servico):
        """Aviso se o modulo do servico nao esta instalado; "" se esta (ou se
        o servico nao tem modulo)."""
        if servico in modulos.codigos():
            return modulos.aviso_de_ausente(servico)
        return ""

    def _criar_provedor(self, conta):
        if self.modulo_ausente(conta.servico):
            log.warning("conta %s: %s", conta.id,
                        self.modulo_ausente(conta.servico))
            return None
        if conta.servico == "telegram":
            cred = self.credenciais_telegram()
            if cred is None:
                return None
            from aurora_social.provedores.telegram import ProvedorTelegram
            return ProvedorTelegram(
                conta, self.barramento, self.banco,
                lambda etapa, erro: self.pedir(conta, etapa, erro), cred,
                pasta_sessoes=config.pasta_sessoes(conta.id),
                perguntar_telefone=conta.id in self._novas)
        if conta.servico == "whatsapp":
            from aurora_social.provedores.whatsapp import ProvedorWhatsApp
            return ProvedorWhatsApp(
                conta, self.barramento, self.banco,
                pasta_sessoes=config.pasta_sessoes(conta.id),
                historico=self._historico.get(conta.id, "recentes"))
        if conta.servico == "signal":
            from aurora_social.provedores.signal import ProvedorSignal
            return ProvedorSignal(
                conta, self.barramento, self.banco,
                pasta_sessoes=config.pasta_sessoes(conta.id))
        if conta.servico == "discord":
            from aurora_social.provedores.discord import ProvedorDiscord
            token = ""
            for d in self.cfg.contas():
                if d.get("id") == conta.id:
                    token = d.get("token") or ""
                    break
            return ProvedorDiscord(
                conta, self.barramento, self.banco, token=token,
                pasta_sessoes=config.pasta_sessoes(conta.id))
        if conta.servico == "teams":
            from aurora_social.provedores.teams import ProvedorTeams
            perfil = ""
            for d in self.cfg.contas():
                if d.get("id") == conta.id:
                    perfil = d.get("perfil") or ""
                    break
            return ProvedorTeams(
                conta, self.barramento, self.banco, perfil=perfil,
                pasta_sessoes=config.pasta_sessoes(conta.id),
                motor=self.motor_navegador)
        if conta.servico == "meet":
            from aurora_social.provedores.meet import ProvedorMeet
            client_id = client_secret = escopos = ""
            for d in self.cfg.contas():
                if d.get("id") == conta.id:
                    client_id = d.get("client_id") or ""
                    client_secret = d.get("client_secret") or ""
                    escopos = d.get("escopos") or ""
                    break
            prov = ProvedorMeet(
                conta, self.barramento, self.banco,
                pasta_sessoes=config.pasta_sessoes(conta.id),
                client_id=client_id, client_secret=client_secret,
                motor=self.motor_navegador)
            if escopos:
                prov.escopos = escopos.split()
            return prov
        log.warning("serviço ainda sem suporte: %s", conta.servico)
        return None

    def _ligar(self, conta):
        if self.modulo_ausente(conta.servico):
            log.warning("conta %s não liga: %s", conta.id,
                        self.modulo_ausente(conta.servico))
            return False
        if not config.preparar_pasta_da_conta(conta.id):
            return False
        p = self.fabrica(conta)
        if p is None:
            return False
        self.contas[conta.id] = conta
        self.provedores[conta.id] = p
        p.iniciar()
        return True

    def esta_ativa(self, conta_id):
        """Conta ligada ao servico (a padrao). Desativada, ela so mostra o
        que ja esta guardado neste computador."""
        for dados in self.cfg.contas():
            if dados["id"] == conta_id:
                return dados.get("ativa", True) is not False
        return True

    def iniciar_salvas(self):
        for dados in self.cfg.contas():
            conta = Conta(dados["id"], dados.get("servico", "telegram"),
                          dados.get("telefone", ""), dados.get("nome", ""))
            self._historico[conta.id] = dados.get("historico", "recentes")
            if dados.get("ativa", True) is False:
                self.contas[conta.id] = conta
                self.barramento.publicar(ev.EstadoConta(
                    conta.id, ev.DESCONECTADA, "desativada"))
                log.info("conta %s desativada: não conecta", conta.id)
                continue
            if self.modulo_ausente(conta.servico):
                # a conta fica salva (sessao e historico intactos); so nao
                # conecta ate o modulo voltar
                self.contas[conta.id] = conta
                self.barramento.publicar(ev.EstadoConta(
                    conta.id, ev.DESCONECTADA, "módulo não instalado"))
                self.barramento.publicar(ev.Aviso(
                    conta.id, "A conta %s não conecta: %s" % (
                        conta.nome or conta.id,
                        self.modulo_ausente(conta.servico)), False))
                log.info("conta %s: módulo não instalado", conta.id)
                continue
            if not self._ligar(conta):
                self.barramento.publicar(ev.Aviso(
                    conta.id, "Não foi possível iniciar a conta %s." % (
                        conta.nome or conta.id), True))

    def _guardar_ativa(self, conta_id, ativa):
        for dados in self.cfg.contas():
            if dados["id"] == conta_id:
                dados["ativa"] = ativa
                self.cfg.salvar_conta(dados)
                return True
        return False

    def desativar(self, conta_id):
        """Desconecta a conta e a deixa desligada ate ser ativada. As
        conversas e mensagens guardadas continuam na tela."""
        if not self._guardar_ativa(conta_id, False):
            return False
        p = self.provedores.pop(conta_id, None)
        if p is not None:
            p.parar()
        self.barramento.publicar(ev.EstadoConta(
            conta_id, ev.DESCONECTADA, "desativada"))
        log.info("conta %s desativada", conta_id)
        return True

    def ativar(self, conta_id):
        """Liga de novo uma conta desativada (conecta na hora)."""
        conta = self.contas.get(conta_id)
        if conta is None or self.modulo_ausente(conta.servico):
            return False
        if not self._guardar_ativa(conta_id, True):
            return False
        log.info("conta %s ativada", conta_id)
        if conta_id in self.provedores:
            return True
        return self._ligar(conta)

    def adicionar(self, servico, telefone_sugerido="", historico="recentes",
                  token=""):
        """Comeca o login de uma conta nova. False se nao foi possivel.
        historico: quanto historico pedir ao celular (so WhatsApp).
        token: o acesso da conta Discord (a interface ja pegou do usuario)."""
        conta = Conta("%s-%s" % (servico, uuid.uuid4().hex[:8]), servico,
                      telefone_sugerido)
        if token:
            # A fabrica le o token da conta gravada na configuracao; a conta
            # tem que estar la ANTES de ligar (o Discord nasce autenticado).
            self.cfg.salvar_conta({"id": conta.id, "servico": servico,
                                   "telefone": telefone_sugerido,
                                   "token": token})
        elif servico in ("teams", "meet"):
            # sem token (o login e depois, pela interface): a conta tambem
            # precisa estar na configuracao ANTES de ligar, senao o provedor
            # sobe mas some ao reabrir e o "Entrar" nunca a encontra.
            self.cfg.salvar_conta({"id": conta.id, "servico": servico,
                                   "telefone": telefone_sugerido})
        self._novas.add(conta.id)
        self._historico[conta.id] = historico
        if not self._ligar(conta):
            self._novas.discard(conta.id)
            return False
        log.info("adicionando conta %s", conta.id)
        return True

    def cancelar_nova(self, conta_id):
        """A pessoa desistiu de adicionar a conta (ex.: fechou o
        pareamento): desliga e esquece. Contas salvas nao sao apagadas."""
        if conta_id not in self._novas:
            return False
        self._novas.discard(conta_id)
        p = self.provedores.pop(conta_id, None)
        self.contas.pop(conta_id, None)
        if p is not None:
            p.parar()
        log.info("conta nova cancelada")
        return True

    def eh_nova(self, conta_id):
        return conta_id in self._novas

    def servico(self, conta_id):
        c = self.contas.get(conta_id)
        return c.servico if c else ""

    def reconectar(self, conta_id):
        """Recria o provedor de uma conta salva (depois de um login
        cancelado ou de um erro)."""
        conta = self.contas.get(conta_id)
        p = self.provedores.pop(conta_id, None)
        if p is not None:
            p.parar()
        return conta is not None and self.esta_ativa(conta_id) and \
            self._ligar(conta)

    def parear_de_novo(self, conta_id, historico="recentes"):
        """WhatsApp desconectado pelo celular: apaga so a sessao e pareia de
        novo na mesma conta (as conversas guardadas continuam)."""
        conta = self.contas.get(conta_id)
        if conta is None:
            return False
        p = self.provedores.pop(conta_id, None)
        if p is not None:
            p.parar()
        apagar_sessao(conta_id)
        if self.banco is not None:
            self.banco.esquecer_limpezas(conta_id)   # pode voltar
        self._historico[conta_id] = historico
        log.info("pareando de novo a conta %s (histórico: %s)", conta_id,
                 historico)
        return self._ligar(conta)

    def reiniciar_pareamento(self, conta_id):
        """O pareamento do WhatsApp falhou: religa a conta do zero, para o
        WhatsApp mandar um QR Code novo e o codigo poder ser pedido de novo.
        Nao mexe nas conversas guardadas nem na escolha do historico."""
        conta = self.contas.get(conta_id)
        if conta is None:
            return False
        p = self.provedores.pop(conta_id, None)
        if p is not None:
            p.parar()
        apagar_sessao(conta_id)
        log.info("recomeçando o pareamento da conta %s", conta_id)
        return self._ligar(conta)

    def remover(self, conta_id):
        """Tira a conta do app: desliga, apaga a sessao, as conversas e as
        mensagens guardadas e a tira da configuracao."""
        p = self.provedores.pop(conta_id, None)
        if p is not None:
            p.parar()
        self.contas.pop(conta_id, None)
        self._novas.discard(conta_id)
        remover_dados(self.cfg, self.banco, conta_id)
        log.info("conta %s removida", conta_id)

    def provedor(self, conta_id):
        return self.provedores.get(conta_id)

    def nome(self, conta_id):
        c = self.contas.get(conta_id)
        return (c.nome or c.telefone or c.id) if c else conta_id

    def renomear(self, conta_id, apelido):
        """Da um nome seu a conta (vazio volta ao nome do servico). O apelido
        fica na configuracao e sobrevive a cada conexao."""
        apelido = " ".join((apelido or "").split())
        for dados in self.cfg.contas():
            if dados["id"] != conta_id:
                continue
            if apelido:
                dados["apelido"] = apelido
            else:
                dados.pop("apelido", None)
            dados["nome"] = apelido or dados.get("nome_servico") or \
                dados.get("nome", "")
            self.cfg.salvar_conta(dados)
            conta = self.contas.get(conta_id)
            if conta is not None:
                conta.nome = dados["nome"]
            return True
        return False

    def parar_todos(self):
        for p in list(self.provedores.values()):
            try:
                p.parar()
            except Exception:
                log.exception("erro ao parar provedor")

    def _ao_evento(self, e):
        if isinstance(e, ev.ContaPronta):
            conta = self.contas.get(e.conta_id)
            if conta is None:
                return
            antigo = next((d for d in self.cfg.contas()
                           if d["id"] == conta.id), {})
            apelido = antigo.get("apelido", "")
            conta.nome, conta.telefone = apelido or e.nome, e.telefone
            dados = {"id": conta.id, "servico": conta.servico,
                     "telefone": conta.telefone, "nome": conta.nome,
                     "nome_servico": e.nome}
            if apelido:
                dados["apelido"] = apelido
            if antigo.get("ativa") is False:
                dados["ativa"] = False
            if conta.servico == "whatsapp":
                dados["historico"] = self._historico.get(conta.id,
                                                         "recentes")
            self.cfg.salvar_conta(dados)
            if e.conta_id in self._novas:
                self._novas.discard(e.conta_id)
                log.info("conta %s gravada (%s)", conta.id,
                         config.mascarar_telefone(conta.telefone))
        elif isinstance(e, ev.EstadoConta) and e.estado == ev.PRECISA_LOGIN \
                and e.conta_id in self._novas:
            # Conta nova sem login (o usuário fechou o pareamento) é
            # descartada. Exceção: o Teams, cujo login é OAuth no navegador
            # e pode continuar aberto esperando o usuário aprovar.
            if getattr(self.provedores.get(e.conta_id), "servico", "") == "teams":
                log.info("conta Teams nova aguardando o login no navegador: %s",
                         e.conta_id)
                return
            self._novas.discard(e.conta_id)
            p = self.provedores.pop(e.conta_id, None)
            self.contas.pop(e.conta_id, None)
            if p is not None:
                p.parar()
            log.info("login de conta nova cancelado")


def remover_dados(cfg, banco, conta_id):
    """Tira a conta da configuracao e apaga tudo dela: conversas, mensagens,
    sessao e midias. Serve a remocao pela janela e ao pedido do instalador
    de apagar os dados de um modulo removido."""
    cfg.remover_conta(conta_id)
    if banco is not None:
        banco.apagar_conta(conta_id)
    apagar_sessao(conta_id)
    armazem.apagar_conta(conta_id)
    config.limpar_pasta_da_conta(conta_id)


def apagar_sessao(conta_id, pasta=None):
    """Apaga os arquivos de sessao da conta (Telegram e WhatsApp)."""
    pasta = pasta or config.pasta_sessoes(conta_id)
    for caminho in glob.glob(os.path.join(pasta, glob.escape(conta_id) + "*")):
        nome = os.path.basename(caminho)
        if nome == conta_id + ".db" or nome.startswith(conta_id + ".db-") \
                or nome.startswith(conta_id + ".session") \
                or nome == "signal-%s.db3" % conta_id:
            for tentativa in range(3):
                try:
                    os.remove(caminho)
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                # no WhatsApp, a sessao desconectada ja foi limpa pela
                # propria biblioteca: o arquivo em uso nao atrapalha
                log.info("arquivo de sessão em uso, mantido: %s", nome)
