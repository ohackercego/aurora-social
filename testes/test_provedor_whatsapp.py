# SPDX-License-Identifier: GPL-3.0-or-later
"""Provedor do WhatsApp com mensagens protobuf de verdade do neonize e um
cliente simulado (sem rede)."""
import json
import contextlib
import time
import logging
import os
import queue
import threading
import types

import pytest

pytest.importorskip("neonize")

from neonize.proto import Neonize_pb2 as N  # noqa: E402
from neonize.proto.waE2E import WAWebProtobufsE2E_pb2 as E  # noqa: E402
from neonize.proto.waHistorySync import (  # noqa: E402
    WAWebProtobufsHistorySync_pb2 as H)

from aurora_social.armazenamento.banco import Banco  # noqa: E402
from aurora_social.nucleo import eventos as ev  # noqa: E402
from aurora_social.nucleo import modelos as m  # noqa: E402
from aurora_social.provedores import base, whatsapp as wa  # noqa: E402

TS = 1792000000


def jid(user, server="s.whatsapp.net"):
    return N.JID(User=user, Server=server)


def evento(id, mensagem, chat="5551988887777", de_mim=False, grupo=False,
           remetente=None, pushname="Ana", ts=TS, servidor=None):
    servidor = servidor or ("g.us" if grupo else "s.whatsapp.net")
    origem = N.MessageSource(Chat=jid(chat, servidor), IsFromMe=de_mim,
                             IsGroup=grupo,
                             Sender=jid(remetente or chat, servidor))
    info = N.MessageInfo(MessageSource=origem, ID=id, Pushname=pushname,
                         Timestamp=ts)
    return N.Message(Info=info, Message=mensagem)


# ------------------------------------------------------------ conversao
def test_texto_simples_e_estendido_com_resposta():
    msg, rem = wa.converter(evento("A1", E.Message(conversation="Oi")),
                            "w1", "c")
    assert (msg.id, msg.tipo, msg.texto, msg.autor, msg.minha) == (
        "A1", m.TEXTO, "Oi", "Ana", False)
    assert msg.data == TS and rem == "5551988887777@s.whatsapp.net"
    ctx = E.ContextInfo(stanzaID="A0")
    est = E.Message(extendedTextMessage=E.ExtendedTextMessage(
        text="sim", contextInfo=ctx))
    msg, _ = wa.converter(evento("A2", est), "w1", "c")
    assert msg.texto == "sim" and msg.resposta_a == "A0"


def test_timestamp_em_milissegundos():
    msg, _ = wa.converter(evento("A3", E.Message(conversation="x"),
                                 ts=TS * 1000), "w1", "c")
    assert msg.data == TS


def test_midias():
    voz = E.Message(audioMessage=E.AudioMessage(PTT=True, seconds=9,
                                                fileLength=3000))
    assert wa.converter(evento("B1", voz), "w1", "c")[0].tipo == m.VOZ
    aud = E.Message(audioMessage=E.AudioMessage(seconds=200))
    assert wa.converter(evento("B2", aud), "w1", "c")[0].tipo == m.AUDIO
    foto = E.Message(imageMessage=E.ImageMessage(caption="praia"))
    x = wa.converter(evento("B3", foto), "w1", "c")[0]
    assert (x.tipo, x.texto) == (m.FOTO, "praia")
    doc = E.Message(documentMessage=E.DocumentMessage(
        fileName="a.pdf", fileLength=2048))
    x = wa.converter(evento("B4", doc), "w1", "c")[0]
    assert (x.tipo, x.nome_arquivo, x.tamanho) == (m.DOCUMENTO, "a.pdf",
                                                   2048)
    vid = E.Message(videoMessage=E.VideoMessage(seconds=12, caption="olha"))
    x = wa.converter(evento("B5", vid), "w1", "c")[0]
    assert (x.tipo, x.segundos, x.texto) == (m.VIDEO, 12, "olha")
    fig = E.Message(stickerMessage=E.StickerMessage(mimetype="image/webp"))
    x = wa.converter(evento("B6", fig), "w1", "c")[0]
    assert (x.tipo, x.segundos) == (m.FIGURINHA, 0)


def test_campos_brutos_acha_campo_que_o_proto_nao_conhece():
    # simula um campo novo da Meta (numero 2, ainda sem nome no nosso .proto)
    # dentro de um FutureProofMessage, para confirmar que a leitura bruta
    # (wire format) acha mesmo o que ListFields()/HasField nao veem
    inner = E.Message(conversation="oi").SerializeToString()

    def tag(numero, wire):
        return bytes([(numero << 3) | wire])
    bruto = tag(1, 2) + bytes([len(inner)]) + inner
    bruto += tag(2, 0) + bytes([42])           # campo desconhecido (varint)
    f = E.FutureProofMessage.FromString(bruto)
    assert wa.campos(f) == ["message"]         # so o que o proto conhece
    achados = wa.campos_brutos(f)
    assert (2, 0, 42) in achados               # mas o bruto acha o resto


def test_envelopes_sao_abertos():
    interna = E.Message(conversation="enviada do celular")
    emb = E.Message(deviceSentMessage=E.DeviceSentMessage(message=interna))
    x = wa.converter(evento("C1", emb, de_mim=True), "w1", "c")[0]
    assert x.texto == "enviada do celular" and x.minha and \
        x.estado == m.ENVIADA
    temp = E.Message(ephemeralMessage=E.FutureProofMessage(
        message=E.Message(conversation="temporária")))
    assert wa.converter(evento("C2", temp), "w1", "c")[0].texto == \
        "temporária"


def test_mensagens_so_de_controle_sao_ignoradas():
    chave = E.Message(senderKeyDistributionMessage=(
        E.SenderKeyDistributionMessage(groupID="g")))
    assert wa.converter(evento("D1", chave), "w1", "c") == (None, "")
    reacao = E.Message(reactionMessage=E.ReactionMessage(text="👍"))
    assert wa.converter(evento("D2", reacao), "w1", "c")[0] is None


def test_resumo_do_historico_sem_conteudo():
    h = H.HistorySync(syncType=0, progress=50, conversations=[
        H.Conversation(ID="5551@s.whatsapp.net", name="Ana", unreadCount=2,
                       messages=[H.HistorySyncMsg(), H.HistorySyncMsg()]),
        H.Conversation(ID="123@g.us"),
        H.Conversation(ID="999@lid")])
    r = wa.resumo_historico(h)
    assert r == {"tipo": 0, "conversas": 3, "mensagens": 2, "com_nome": 1,
                 "grupos": 1, "lid": 1, "nao_lidas": 2, "pushnames": 0,
                 "progresso": 50}


# ------------------------------------------------- provedor de verdade
class Registro:
    def __init__(self):
        self.funcoes = {}
        self.funcao_qr = None

    def __call__(self, classe):
        return lambda f: self.funcoes.__setitem__(classe.__name__, f)

    def qr(self, f):
        self.funcao_qr = f


class ClienteFalso:
    def __init__(self):
        self.event = Registro()
        self.parar = threading.Event()
        self.enviadas, self.lidas, self.pareamentos = [], [], []
        self.uuid = b"w1"      # o cliente de verdade expõe o id da sessão
        self.contact = types.SimpleNamespace(get_contact=self._contato)

    outros = {}      # usuario -> dados de ContactInfo (perfil, empresa...)

    def _contato(self, j):
        nomes = {"5551988887777": "Ana Silva"}
        if j.User in self.outros:
            return N.ContactInfo(Found=True, **self.outros[j.User])
        return N.ContactInfo(Found=j.User in nomes,
                             FullName=nomes.get(j.User, ""))

    def connect(self):
        self.parar.wait(10)

    def send_presence(self, presenca):
        self.presencas = getattr(self, "presencas", []) + [presenca.name]

    def subscribe_presence(self, j):
        self.assinadas = getattr(self, "assinadas", []) + [j.User]

    def stop(self):
        self.parar.set()

    def get_me(self):
        return N.Device(JID=jid("5551999998888"), PushName="Juan")

    def get_pn_from_lid(self, j):
        return jid("5551977776666") if j.User == "lid1" else N.JID()

    lids = {"5551955550001": "lidana"}      # telefone -> LID que o armazem tem

    def get_lid_from_pn(self, j):
        return jid(self.lids[j.User], "lid") if j.User in self.lids \
            else N.JID()

    empresas = {}    # usuario -> nome verificado devolvido por get_user_info

    def get_user_info(self, *jids):
        """Como a whatsmeow: o nome verificado vai para o cadastro de
        contatos (BusinessName) e nao volta em UserInfo."""
        saida = []
        for j in jids:
            if j.User in self.empresas:
                self.outros[j.User] = dict(BusinessName=self.empresas[j.User])
            saida.append(N.GetUserInfoSingleReturnFunction(
                JID=j, UserInfo=N.UserInfo()))
        return saida

    def get_newsletter_info(self, j):
        return N.NewsletterMetadata(ThreadMeta=N.NewsletterThreadMetadata(
            Name=N.NewsletterText(Text="Canal de Notícias")))

    grupos = ()      # GroupInfo de get_joined_groups

    def get_joined_groups(self):
        if self.grupos is None:
            raise RuntimeError("sem rede")
        return list(self.grupos)

    def get_group_info(self, j):
        return N.GroupInfo(GroupName=N.GroupName(Name="Família"))

    def PairPhone(self, telefone, push, nome, tipo):
        self.pareamentos.append(telefone)
        if len(self.pareamentos) == 1:
            raise RuntimeError("ainda conectando")
        return "ABCD-EFGH"

    def build_reaction(self, chat, autor, id_, emoji):
        self.reacoes = getattr(self, "reacoes", []) + [
            (wa.jid_texto(chat), wa.jid_texto(autor), id_, emoji)]
        return E.Message(reactionMessage=E.ReactionMessage(
            key=_chave(id_), text=emoji))

    voto_decifrado = None
    votos_montados = ()
    enquetes_montadas = ()

    def build_poll_vote_creation(self, nome, opcoes, tipo, quoted=None):
        self.enquetes_montadas = list(self.enquetes_montadas) + [
            (nome, list(opcoes), tipo.name)]
        return E.Message(pollCreationMessage=E.PollCreationMessage(
            name=nome, selectableOptionsCount=1 if tipo.name == "SINGLE"
            else 0, options=[E.PollCreationMessage.Option(optionName=o)
                             for o in opcoes]))

    def decrypt_poll_vote(self, evento):
        if self.voto_decifrado is None:
            raise RuntimeError("sem o segredo da enquete")
        return self.voto_decifrado

    def build_poll_vote(self, info, nomes):
        self.votos_montados = list(self.votos_montados) + [
            (info.ID, list(nomes), info.MessageSource.IsFromMe)]
        return E.Message(pollUpdateMessage=E.PollUpdateMessage(
            pollCreationMessageKey=_chave(info.ID)))

    def send_message(self, para, mensagem, **kw):
        if mensagem.conversation == "falhar":
            raise RuntimeError("erro")
        if getattr(self, "recusar_479", 0) > 0 and (
                mensagem.HasField("buttonsResponseMessage") or
                mensagem.HasField("documentWithCaptionMessage") or
                mensagem.HasField("templateButtonReplyMessage")):
            self.recusar_479 -= 1
            raise RuntimeError("server returned error 479")
        self.enviadas.append((wa.jid_texto(para), mensagem))
        return N.SendResponse(ID="EU1", Timestamp=TS + 60)

    def upload(self, dados, media_type=None):
        self.uploads = getattr(self, "uploads", [])
        self.uploads.append(len(dados))
        return types.SimpleNamespace(
            url="https://mmg/x", DirectPath="/d", FileEncSHA256=b"e",
            FileLength=len(dados), FileSHA256=b"s", MediaKey=b"k")

    def send_image(self, para, arquivo, caption=None, **kw):
        self.enviadas.append((wa.jid_texto(para), ("imagem", arquivo,
                                                   caption)))
        return N.SendResponse(ID="IMG1", Timestamp=TS + 60)

    def send_document(self, para, arquivo, caption=None, filename=None,
                      mimetype=None, **kw):
        if caption == "falhar":
            raise RuntimeError("erro")
        self.enviadas.append((wa.jid_texto(para), (
            "documento", arquivo, caption, filename, mimetype)))
        return N.SendResponse(ID="DOC1", Timestamp=TS + 60)

    def download_any(self, mensagem, path=None):
        self.baixadas = getattr(self, "baixadas", [])
        self.baixadas.append(mensagem)
        if getattr(self, "falha_download", False):
            raise RuntimeError("expirou")
        with open(path, "wb") as f:
            f.write(b"conteudo")

    def send_app_state(self, patch):
        self.patches = getattr(self, "patches", [])
        self.patches.append(patch)

    def revoke_message(self, chat, sender, message_id):
        self.revogadas = getattr(self, "revogadas", [])
        self.revogadas.append((wa.jid_texto(chat), message_id))

    def mark_read(self, *ids, chat, sender, receipt):
        self.lidas.append((list(ids), wa.jid_texto(chat), sender.User))
        self.recibos = getattr(self, "recibos", [])
        self.recibos.append(receipt.name)


@pytest.fixture
def dados_midia(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    return tmp_path / "dados"


@pytest.fixture
def amb(tmp_path, monkeypatch):
    # a configuracao que o provedor le fica na pasta temporaria, nunca na real
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    monkeypatch.setattr(wa.time, "sleep", lambda s: None)
    fila = queue.Queue()
    b = ev.Barramento()
    b.ouvir(fila.put)
    banco = Banco(str(tmp_path / "w.db"))
    cliente = ClienteFalso()
    conta = m.Conta("w1", "whatsapp")
    p = wa.ProvedorWhatsApp(conta, b, banco, pasta_sessoes=str(tmp_path),
                            fabrica_cliente=lambda: cliente)
    p.iniciar()
    for _ in range(100):
        if cliente.event.funcao_qr:
            break
        threading.Event().wait(0.02)
    yield types.SimpleNamespace(p=p, c=cliente, fila=fila, banco=banco,
                                f=cliente.event.funcoes)
    p.parar()
    banco.fechar()


def esperar(fila, tipo):
    while True:
        e = fila.get(timeout=5)
        if isinstance(e, tipo):
            return e


def test_qr_e_codigo_de_pareamento(amb):
    amb.c.event.funcao_qr(amb.c, b"2@abc,def")
    assert esperar(amb.fila, ev.QrPareamento).codigo == "2@abc,def"
    amb.p.pedir_codigo_pareamento("+55 (51) 99999-8888")
    cod = esperar(amb.fila, ev.CodigoPareamento)
    assert cod.codigo == "ABCD-EFGH" and not cod.erro
    assert amb.c.pareamentos == ["5551999998888"] * 2   # tentou de novo


def test_conectar_receber_responder_e_ler(amb):
    amb.f["Connected"](amb.c, N.Connected())
    pronta = esperar(amb.fila, ev.ContaPronta)
    assert (pronta.nome, pronta.telefone) == ("Juan", "+5551999998888")

    amb.f["Message"](amb.c, evento("M1", E.Message(conversation="Oi")))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.conversa.nome == "Ana Silva" and nova.conversa.nao_lidas == 1
    assert nova.mensagem.conversa_id == "5551988887777@s.whatsapp.net"
    # o mesmo evento repetido nao duplica
    amb.f["Message"](amb.c, evento("M1", E.Message(conversation="Oi")))
    assert amb.banco.conversas("w1")[0].nao_lidas == 1

    cid = "5551988887777@s.whatsapp.net"
    amb.p.enviar_texto(cid, "tudo bem?", resposta_a="M1")
    enviada = esperar(amb.fila, ev.MensagemNova)
    assert enviada.enviada_daqui and enviada.mensagem.id == "EU1"
    para, proto = amb.c.enviadas[0]
    ctx = proto.extendedTextMessage.contextInfo
    assert para == cid and ctx.stanzaID == "M1" and \
        ctx.participant == cid and ctx.quotedMessage.conversation == "Oi"

    amb.p.marcar_como_lida(cid)
    amb.p.enviar_texto(cid, "x")       # garante que a fila andou
    esperar(amb.fila, ev.MensagemNova)
    assert amb.c.lidas == [(["M1"], cid, "5551988887777")]
    assert amb.banco.conversas("w1")[0].nao_lidas == 0

    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777")),
        MessageIDs=["EU1"], Type=1))
    est = esperar(amb.fila, ev.EstadosMensagens)
    assert (est.ids, est.estado) == (["EU1"], m.ENTREGUE)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777")),
        MessageIDs=["EU1"], Type=4))
    assert esperar(amb.fila, ev.EstadosMensagens).estado == m.LIDA
    # um "entregue" atrasado nao volta o estado
    assert amb.banco.mudar_estado("w1", cid, ["EU1"], m.ENTREGUE) == []


def test_lid_nao_e_perguntado_antes_de_conectar(amb):
    """Relato do Jose Gabriel (28/10/2026): o lado em Go so conhece o cliente
    depois de conectar, e get_pn_from_lid/get_lid_from_pn antes disso
    derrubavam o programa (ponteiro nulo). Sem conexao, nem pergunta."""
    perguntas = []
    amb.c.get_pn_from_lid = lambda j: perguntas.append(j) or jid("5551")
    amb.c.get_lid_from_pn = lambda j: perguntas.append(j) or jid("l", "lid")
    amb.p._conectada = False
    lid = jid("lid1", "lid")
    assert amb.p._pn_do_lid(lid) is None
    assert amb.p._lid_do_pn(jid("5551")) is None
    assert amb.p._id_da_conversa(lid) == "lid1@lid"
    assert amb.p._numero_do_jid(lid) is lid
    assert perguntas == []
    amb.p._conectada = True
    assert amb.p._pn_do_lid(lid).User == "5551"
    assert amb.p._lid_do_pn(jid("5551")).User == "l"
    assert len(perguntas) == 2


def test_grupo_busca_o_nome_e_lid_vira_numero(amb):
    amb.p._conectada = True
    amb.f["Message"](amb.c, evento(
        "G1", E.Message(conversation="oi grupo"), chat="12345", grupo=True,
        remetente="5551988887777"))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.autor == "Ana Silva"
    lista = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert lista[0].nome == "Família" and lista[0].tipo == "grupo"

    e = evento("L1", E.Message(conversation="via lid"))
    e.Info.MessageSource.Chat.CopyFrom(jid("lid1", "lid"))
    amb.f["Message"](amb.c, e)
    assert esperar(amb.fila, ev.MensagemNova).mensagem.conversa_id == \
        "5551977776666@s.whatsapp.net"


def test_grupo_renomeado_atualiza_a_conversa(amb):
    amb.f["Message"](amb.c, evento(
        "G9", E.Message(conversation="oi"), chat="12345", grupo=True,
        remetente="5551988887777"))
    esperar(amb.fila, ev.MensagemNova)
    assert esperar(amb.fila, ev.ConversasAtualizadas).conversas[0].nome == \
        "Família"
    cid = "12345@g.us"

    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=jid("12345", "g.us"), Name=N.GroupName(Name="Família da Ana")))
    lista = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert [c.nome for c in lista if c.id == cid] == ["Família da Ana"]
    assert [c.nome for c in amb.banco.conversas("w1") if c.id == cid] == \
        ["Família da Ana"]

    # o mesmo nome de novo, ou uma mudanca que nao e de nome: nada
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=jid("12345", "g.us"), Name=N.GroupName(Name="Família da Ana")))
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=jid("12345", "g.us"), Topic=N.GroupTopic(Topic="novo assunto")))
    assert amb.fila.empty()

    # ao entrar de novo no grupo o WhatsApp manda o nome atual
    amb.f["JoinedGroup"](amb.c, N.JoinedGroup(GroupInfo=N.GroupInfo(
        JID=jid("12345", "g.us"), GroupName=N.GroupName(Name="Os Silva"))))
    lista = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert [c.nome for c in lista if c.id == cid] == ["Os Silva"]
    # grupo que ainda nao tem conversa: ignora
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=jid("777", "g.us"), Name=N.GroupName(Name="Outro")))
    assert amb.fila.empty()


def test_entrada_e_saida_de_membros_viram_aviso_no_grupo(amb):
    amb.f["Message"](amb.c, evento(
        "G9", E.Message(conversation="oi"), chat="12345", grupo=True,
        remetente="5551988887777"))
    esperar(amb.fila, ev.MensagemNova)
    g = jid("12345", "g.us")
    ana, bia = jid("5551911110000"), jid("5551922220000")
    # entrou sozinha, por convite
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=g, Sender=ana, Timestamp=1700000000, Join=[ana],
        JoinReason="invite"))
    n = esperar(amb.fila, ev.MensagemNova)
    assert n.mensagem.tipo == m.AVISO_MEMBROS and n.silenciosa
    assert n.mensagem.texto == \
        "+5551911110000 entrou no grupo por um convite."
    # adicionada por outra pessoa
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=g, Sender=ana, Timestamp=1700000100, Join=[bia]))
    assert esperar(amb.fila, ev.MensagemNova).mensagem.texto == \
        "+5551911110000 adicionou +5551922220000 ao grupo."
    # saiu; o mesmo evento reenviado nao duplica
    for _ in range(2):
        amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
            JID=g, Sender=bia, Timestamp=1700000200, Leave=[bia]))
    esperar(amb.fila, ev.MensagemNova)
    avisos = [x for x in amb.banco.mensagens("w1", "12345@g.us")
              if x.tipo == m.AVISO_MEMBROS]
    assert [x.texto for x in avisos] == [
        "+5551911110000 entrou no grupo por um convite.",
        "+5551911110000 adicionou +5551922220000 ao grupo.",
        "+5551922220000 saiu do grupo."]


def test_saida_de_membro_so_avisa_quem_e_admin(amb):
    amb.f["Message"](amb.c, evento(
        "G9", E.Message(conversation="oi"), chat="12345", grupo=True,
        remetente="5551988887777"))
    esperar(amb.fila, ev.MensagemNova)
    g, bia = jid("12345", "g.us"), jid("5551922220000")
    amb.p._sou_admin_do_grupo = lambda jid: False
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=g, Sender=bia, Timestamp=1700000200, Leave=[bia]))
    assert [x for x in amb.banco.mensagens("w1", "12345@g.us")
            if x.tipo == m.AVISO_MEMBROS] == []
    amb.p._sou_admin_do_grupo = lambda jid: True
    amb.f["GroupInfoEvent"](amb.c, N.GroupInfoEvent(
        JID=g, Sender=bia, Timestamp=1700000300, Leave=[bia]))
    esperar(amb.fila, ev.MensagemNova)


def test_nomes_de_grupos_sao_conferidos_depois_de_ficar_fora(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento(
        "G8", E.Message(conversation="oi"), chat="12345", grupo=True,
        remetente="5551988887777"))
    esperar(amb.fila, ev.MensagemNova)
    assert esperar(amb.fila, ev.ConversasAtualizadas).conversas[0].nome == \
        "Família"
    # o grupo foi renomeado com o app fechado; outro grupo nao mudou e um
    # terceiro nao tem conversa: so o primeiro muda
    amb.c.grupos = [
        N.GroupInfo(JID=jid("12345", "g.us"),
                    GroupName=N.GroupName(Name="Família Silva")),
        N.GroupInfo(JID=jid("777", "g.us"),
                    GroupName=N.GroupName(Name="Sem conversa"))]
    amb.f["OfflineSyncCompleted"](amb.c, N.OfflineSyncCompleted(Count=0))
    lista = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert [c.nome for c in lista if c.id == "12345@g.us"] == ["Família Silva"]
    assert [c.nome for c in amb.banco.conversas("w1")
            if c.id == "12345@g.us"] == ["Família Silva"]

    # de novo (ex.: F5), sem mudanca: nada novo; e sem rede: nao quebra
    amb.p.atualizar_conversas()
    esperar(amb.fila, ev.ConversasAtualizadas)
    amb.c.grupos = None
    amb.p.atualizar_conversas()
    esperar(amb.fila, ev.ConversasAtualizadas)
    amb.p.enviar_texto("5551@s.whatsapp.net", "garante que a fila andou")
    esperar(amb.fila, ev.MensagemNova)
    assert amb.fila.empty()


def test_falha_de_envio_e_lida_em_outro_aparelho(amb):
    amb.p.enviar_texto("5551@s.whatsapp.net", "sem conexão ainda")
    assert esperar(amb.fila, ev.EnvioFalhou).motivo == "sem conexão"
    amb.f["Connected"](amb.c, N.Connected())
    amb.p.enviar_texto("5551@s.whatsapp.net", "falhar")
    assert "erro do WhatsApp" in esperar(amb.fila, ev.EnvioFalhou).motivo

    amb.f["Message"](amb.c, evento("R1", E.Message(conversation="a")))
    esperar(amb.fila, ev.MensagemNova)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777"),
                                      IsFromMe=True),
        MessageIDs=["R1"], Type=5))
    convs = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert [c.nao_lidas for c in convs] == [0]


def test_ler_no_celular_chega_como_recibo_de_leitura_meu(amb):
    """Com a confirmacao de leitura ligada, o celular avisa os outros
    aparelhos com um recibo de leitura comum (tipo 4) cujo remetente sou eu."""
    amb.f["Connected"](amb.c, N.Connected())
    amb.f["Message"](amb.c, evento("R1", E.Message(conversation="a")))
    esperar(amb.fila, ev.MensagemNova)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777"),
                                      IsFromMe=True),
        MessageIDs=["R1"], Type=4))
    convs = esperar(amb.fila, ev.ConversasAtualizadas).conversas
    assert [c.nao_lidas for c in convs] == [0]


def test_leitura_de_quem_recebeu_minha_mensagem_nao_zera_as_nao_lidas(amb):
    amb.f["Connected"](amb.c, N.Connected())
    amb.f["Message"](amb.c, evento("R1", E.Message(conversation="a")))
    esperar(amb.fila, ev.MensagemNova)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777"),
                                      IsFromMe=False),
        MessageIDs=["MINHA"], Type=4))
    for conv in amb.p._conversas.values():
        assert conv.nao_lidas == 1


# ------------------------------------------------------------- historico
def wmi(id, texto, de_mim=False, ts=TS, status=0, chat="5551988887777"):
    from neonize.proto.waWeb import WAWebProtobufsWeb_pb2 as W
    from neonize.proto.waCommon import WACommon_pb2 as C
    return W.WebMessageInfo(
        key=C.MessageKey(remoteJID=chat + "@s.whatsapp.net", fromMe=de_mim,
                         ID=id),
        message=E.Message(conversation=texto), messageTimestamp=ts,
        status=status, pushName="Ana")


def test_props_pedem_o_periodo_escolhido():
    assert not wa.props_do_aparelho("recentes").requireFullSync
    p = wa.props_do_aparelho("365")
    assert p.requireFullSync and p.historySyncConfig.fullSyncDaysLimit == 365
    assert p.os == "Aurora Social"


def test_historico_guarda_conversas_nomes_e_mensagens(amb):
    import time as t
    amb.p._go_pronto.set()
    agora = int(t.time())
    h = H.HistorySync(
        syncType=0,
        pushnames=[H.Pushname(ID="5551966665555@s.whatsapp.net",
                              pushname="Bia")],
        phoneNumberToLidMappings=[H.PhoneNumberToLIDMapping(
            lidJID="77@lid", pnJID="5551966665555@s.whatsapp.net")],
        conversations=[
            H.Conversation(ID="5551988887777@s.whatsapp.net", unreadCount=1,
                           conversationTimestamp=agora, messages=[
                               H.HistorySyncMsg(message=wmi("H1", "antiga",
                                                            ts=agora - 60)),
                               H.HistorySyncMsg(message=wmi(
                                   "H2", "minha", de_mim=True, status=4,
                                   ts=agora - 30)),
                               H.HistorySyncMsg(message=wmi("H3", "nova",
                                                            ts=agora - 10)),
                               H.HistorySyncMsg(message=wmi(
                                   "H0", "velha demais",
                                   ts=agora - 400 * 86400))]),
            H.Conversation(ID="77@lid", conversationTimestamp=agora - 5),
            H.Conversation(ID="123@g.us", name="Família"),
            H.Conversation(ID="status@broadcast"),
            H.Conversation(ID="999@newsletter")])
    amb.p.historico = "365"
    amb.p.guardar_historico(h)
    convs = {c.id: c for c in amb.banco.conversas("w1")}
    assert set(convs) == {"5551988887777@s.whatsapp.net",
                          "5551966665555@s.whatsapp.net", "123@g.us"}
    assert convs["5551988887777@s.whatsapp.net"].nome == "Ana Silva"
    assert convs["5551988887777@s.whatsapp.net"].nao_lidas == 1
    assert convs["5551966665555@s.whatsapp.net"].nome == "Bia"
    assert convs["123@g.us"].nome == "Família"
    msgs = amb.banco.mensagens("w1", "5551988887777@s.whatsapp.net")
    assert [x.id for x in msgs] == ["H1", "H2", "H3"]   # H0 fora do periodo
    assert msgs[1].minha and msgs[1].estado == m.LIDA
    assert esperar(amb.fila, ev.ConversasAtualizadas).conversas

    # abrir a conversa marca como lida a ultima recebida, vinda do historico
    amb.f["Connected"](amb.c, N.Connected())
    amb.p.marcar_como_lida("5551988887777@s.whatsapp.net")
    amb.p.enviar_texto("5551988887777@s.whatsapp.net", "x")
    esperar(amb.fila, ev.MensagemNova)
    assert amb.c.lidas == [(["H3"], "5551988887777@s.whatsapp.net",
                            "5551988887777")]


def test_historico_ignora_contato_sem_conversa_iniciada(amb):
    h = H.HistorySync(syncType=3, conversations=[
        H.Conversation(ID="5551900000001@s.whatsapp.net", name="So agenda"),
        H.Conversation(ID="5551900000002@s.whatsapp.net", unreadCount=2),
        H.Conversation(ID="5551900000003@s.whatsapp.net",
                       conversationTimestamp=TS),
        H.Conversation(ID="456@g.us", name="Grupo vazio")])
    amb.p.guardar_historico(h)
    ids = {c.id for c in amb.banco.conversas("w1")}
    assert "5551900000001@s.whatsapp.net" not in ids
    assert {"5551900000002@s.whatsapp.net", "5551900000003@s.whatsapp.net",
            "456@g.us"} <= ids


def test_recentes_guarda_tudo_que_vier(amb):
    h = H.HistorySync(syncType=3, conversations=[H.Conversation(
        ID="5551988887777@s.whatsapp.net", messages=[H.HistorySyncMsg(
            message=wmi("V1", "bem antiga", ts=TS - 3000 * 86400))])])
    amb.p.guardar_historico(h)
    assert [x.id for x in amb.banco.mensagens(
        "w1", "5551988887777@s.whatsapp.net")] == ["V1"]


def test_depois_de_desconectada_ignora_qr(amb):
    amb.f["LoggedOut"](amb.c, N.LoggedOut())
    e = esperar(amb.fila, ev.EstadoConta)
    while e.estado != ev.PRECISA_LOGIN:
        e = esperar(amb.fila, ev.EstadoConta)
    assert e.detalhe == wa.DESCONECTADA_PELO_CELULAR
    amb.c.event.funcao_qr(amb.c, b"2@novo")
    import queue as q
    with pytest.raises(q.Empty):
        while True:
            x = amb.fila.get(timeout=0.3)
            assert not isinstance(x, ev.QrPareamento)


def test_sincronia_inicial_sem_avisos_e_resumo(amb):
    amb.f["Connected"](amb.c, N.Connected())
    amb.f["Message"](amb.c, evento("S1", E.Message(conversation="a")))
    amb.f["Message"](amb.c, evento("S2", E.Message(conversation="b")))
    assert esperar(amb.fila, ev.MensagemNova).silenciosa
    assert esperar(amb.fila, ev.MensagemNova).silenciosa
    amb.f["OfflineSyncCompleted"](amb.c, N.OfflineSyncCompleted(Count=2))
    assert esperar(amb.fila, ev.SincronizacaoConcluida).quantas == 2
    amb.f["Message"](amb.c, evento("S3", E.Message(conversation="c")))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert not nova.silenciosa
    assert amb.banco.mensagens("w1", nova.mensagem.conversa_id)[-1] \
        .remetente == "5551988887777@s.whatsapp.net"


def test_grupo_do_historico_marca_lida_com_cada_remetente(amb):
    from neonize.proto.waWeb import WAWebProtobufsWeb_pb2 as W
    from neonize.proto.waCommon import WACommon_pb2 as C
    import time as t
    agora = int(t.time())

    def do_grupo(id, quem, ts):
        return W.WebMessageInfo(
            key=C.MessageKey(remoteJID="123@g.us", ID=id,
                             participant=quem + ":3@s.whatsapp.net"),
            message=E.Message(conversation="oi"), messageTimestamp=ts)
    h = H.HistorySync(syncType=0, conversations=[H.Conversation(
        ID="123@g.us", name="Família", unreadCount=2, messages=[
            H.HistorySyncMsg(message=do_grupo("G1", "5551", agora - 30)),
            H.HistorySyncMsg(message=do_grupo("G2", "5552", agora - 20)),
            H.HistorySyncMsg(message=do_grupo("G3", "5553", agora - 10))])])
    amb.p.guardar_historico(h)
    amb.f["Connected"](amb.c, N.Connected())
    amb.p.marcar_como_lida("123@g.us")
    amb.p.enviar_texto("123@g.us", "x")
    esperar(amb.fila, ev.MensagemNova)
    lidas = sorted(amb.c.lidas)
    assert lidas == [(["G2"], "123@g.us", "5552"), (["G3"], "123@g.us",
                                                    "5553")]


def test_voz_ouvida_aqui_manda_o_recibo_de_reproduzida(amb):
    amb.f["Connected"](amb.c, N.Connected())
    voz = m.Mensagem("w1", "5551@s.whatsapp.net", "V1", tipo=m.VOZ,
                     segundos=4, data=TS)
    amb.p.marcar_ouvida(voz)
    amb.p.enviar_texto("5551@s.whatsapp.net", "x")     # espera a fila
    esperar(amb.fila, ev.MensagemNova)
    assert amb.c.lidas == [(["V1"], "5551@s.whatsapp.net", "5551")]
    assert amb.c.recibos == ["PLAYED"]
    minha = m.Mensagem("w1", "5551@s.whatsapp.net", "V2", tipo=m.VOZ,
                       minha=True)
    amb.p.marcar_ouvida(minha)                  # a propria voz: nada a avisar
    assert len(amb.c.lidas) == 1


def test_recibos_por_participante_e_status_guardado(amb):
    cid = "120363@g.us"
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("EU9", E.Message(conversation="oi"),
                                   chat="120363", grupo=True, de_mim=True,
                                   remetente="5551999998888"))
    esperar(amb.fila, ev.MensagemNova)
    origem = N.MessageSource(Chat=jid("120363", "g.us"), IsGroup=True,
                             Sender=jid("5551988887777"))
    amb.f["Receipt"](amb.c, N.Receipt(MessageSource=origem, MessageIDs=["EU9"],
                                      Type=1, Timestamp=TS + 5))
    amb.f["Receipt"](amb.c, N.Receipt(MessageSource=origem, MessageIDs=["EU9"],
                                      Type=4, Timestamp=TS + 9))
    esperar(amb.fila, ev.EstadosMensagens)
    esperar(amb.fila, ev.EstadosMensagens)
    rec = amb.banco.recibos("w1", cid, "EU9")
    assert [(r[1], r[2]) for r in rec] == [("entregue", TS + 5),
                                           ("lida", TS + 9)]
    assert rec[0][0] == "5551988887777@s.whatsapp.net"

    # status: vira uma conversa de tipo status, uma por pessoa
    origem_st = N.MessageSource(Chat=jid("status", "broadcast"),
                                Sender=jid("5551988887777"))
    amb.f["Message"](amb.c, N.Message(
        Info=N.MessageInfo(MessageSource=origem_st, ID="S1", Pushname="Ana",
                           Timestamp=int(__import__("time").time())),
        Message=E.Message(conversation="meu status")))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.silenciosa and nova.mensagem.texto == "meu status"
    sid = "status:5551988887777@s.whatsapp.net"
    assert nova.mensagem.conversa_id == sid and nova.conversa.tipo == "status"
    assert [(x.id, x.texto) for x in amb.banco.mensagens("w1", sid, 10)] == [
        ("S1", "meu status")]
    assert [c.id for c in amb.banco.conversas("w1")
            if c.tipo == "status"] == [sid]


def test_status_visto_no_celular_zera_as_nao_lidas_do_status(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    origem_st = N.MessageSource(Chat=jid("status", "broadcast"),
                                Sender=jid("5551988887777"))
    for i in ("S1", "S2"):
        amb.f["Message"](amb.c, N.Message(
            Info=N.MessageInfo(MessageSource=origem_st, ID=i, Pushname="Ana",
                               Timestamp=int(__import__("time").time())),
            Message=E.Message(conversation="status " + i)))
        esperar(amb.fila, ev.MensagemNova)
    sid = "status:5551988887777@s.whatsapp.net"
    assert amb.p._conversas[sid].nao_lidas == 2
    # o celular viu o primeiro: o recibo de leitura vem do chat de status
    visto = N.MessageSource(Chat=jid("status", "broadcast"), IsFromMe=True,
                            Sender=jid("5551988887777"))
    amb.f["Receipt"](amb.c, N.Receipt(MessageSource=visto, MessageIDs=["S1"],
                                      Type=4, Timestamp=TS + 5))
    assert amb.p._conversas[sid].nao_lidas == 1
    assert [t[0] for t in amb.p._nao_lidas[sid]] == ["S2"]
    amb.f["Receipt"](amb.c, N.Receipt(MessageSource=visto, MessageIDs=["S2"],
                                      Type=4, Timestamp=TS + 6))
    assert amb.p._conversas[sid].nao_lidas == 0
    assert sid not in amb.p._nao_lidas
    conv = [c for c in amb.banco.conversas("w1") if c.id == sid][0]
    assert conv.nao_lidas == 0


def msg_foto(id, legenda="olha"):
    return E.Message(imageMessage=E.ImageMessage(
        mimetype="image/jpeg", fileLength=8, caption=legenda,
        JPEGThumbnail=b"miniatura", mediaKey=b"k" * 32,
        directPath="/v/t62/abc",
        contextInfo=E.ContextInfo(stanzaID="X")))


def test_ficha_guarda_so_o_necessario_e_baixa(amb, dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("F1", msg_foto("F1")))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.tipo == m.FOTO and nova.texto == "olha"
    ficha = amb.banco.ficha("w1", nova.conversa_id, "F1")
    assert ficha and b"miniatura" not in ficha and b"olha" not in ficha
    assert wa.mime_da_ficha(ficha) == "image/jpeg"

    progressos = []
    caminho = amb.p.baixar_arquivo(nova, base_de(nova), progressos.append,
                                   lambda: False)
    assert caminho.endswith(".jpg") and open(caminho, "rb").read() == \
        b"conteudo"
    assert not os.path.exists(caminho + ".parte")
    assert progressos == [0, 100]
    chave = amb.c.baixadas[0].imageMessage
    assert chave.directPath == "/v/t62/abc"


def msg_figurinha_com_audio(id_, caption=""):
    return E.Message(stickerMessage=E.StickerMessage(
        mimetype="image/webp", fileLength=50, mediaKey=b"k" * 32,
        directPath="/v/t62/fig",
        audioMessage=E.AudioMessage(
            seconds=3, mimetype="audio/ogg; codecs=opus", fileLength=12,
            mediaKey=b"a" * 32, directPath="/v/t62/aud")))


def test_figurinha_com_audio_baixa_o_audio_separado_da_imagem(amb,
                                                               dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("G1", msg_figurinha_com_audio("G1")))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.tipo == m.FIGURINHA and nova.segundos == 3

    caminho = amb.p.baixar_audio_da_figurinha(nova, lambda: False)
    assert caminho.endswith(".ogg") and caminho != base_de(nova)
    assert open(caminho, "rb").read() == b"conteudo"
    assert not os.path.exists(caminho + ".parte")
    pedido = amb.c.baixadas[0]
    assert pedido.audioMessage.directPath == "/v/t62/aud"

    # ja baixado: nao pede de novo ao WhatsApp
    amb.c.baixadas = []
    caminho2 = amb.p.baixar_audio_da_figurinha(nova, lambda: False)
    assert caminho2 == caminho and amb.c.baixadas == []


def test_figurinha_sem_audio_nao_tem_o_que_baixar(amb, dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento(
        "G2", E.Message(stickerMessage=E.StickerMessage(
            mimetype="image/webp", fileLength=50))))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.tipo == m.FIGURINHA and not nova.segundos
    with pytest.raises(wa.ErroMidia, match="não tem áudio"):
        amb.p.baixar_audio_da_figurinha(nova, lambda: False)


def test_download_cancelado_com_falha_ou_sem_ficha(amb, dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("F2", msg_foto("F2")))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    with pytest.raises(base.DownloadCancelado):
        amb.p.baixar_arquivo(nova, base_de(nova), lambda p: None,
                             lambda: True)
    amb.c.falha_download = True
    with pytest.raises(base.ErroMidia, match="expirado"):
        amb.p.baixar_arquivo(nova, base_de(nova), lambda p: None,
                             lambda: False)
    assert not any(n.endswith(".parte") for _, _, ns in os.walk(
        str(dados_midia)) for n in ns)
    velha = m.Mensagem("w1", "c@s.whatsapp.net", "SEM", tipo=m.FOTO)
    with pytest.raises(base.ErroMidia, match="chegou antes"):
        amb.p.baixar_arquivo(velha, base_de(velha), lambda p: None,
                             lambda: False)


def test_pacote_de_historico_informa_o_progresso(amb):
    h = H.HistorySync(syncType=2, progress=37, conversations=[])
    amb.f["HistorySync"](amb.c, types.SimpleNamespace(Data=h))
    assert esperar(amb.fila, ev.ProgressoSincronia).percentual == 37


def test_pedido_de_conversas_recentes_tem_o_tipo_e_o_campo_certos():
    from aurora_social.provedores import conversas_recentes as cr
    assert cr.pedido().SerializeToString().hex() == \
        "620d1010820108080f6a04080a100a"
    assert cr.pedido(cr.VARIANTES[1]).SerializeToString().hex() != \
        cr.pedido().SerializeToString().hex()
    assert cr.pedido(cr.VARIANTES[3]).protocolMessage \
        .peerDataOperationRequestMessage.peerDataOperationRequestType == 6


def test_bootstrap_cheio_pede_as_conversas_que_faltam(amb, monkeypatch):
    from aurora_social.provedores import conversas_recentes as cr
    monkeypatch.setattr(cr, "ESPERA_INICIAL", 0.01)
    monkeypatch.setattr(cr, "ESPERA_ENTRE_PEDIDOS", 0.01)
    pedidos = []
    amb.p.cliente.send_peer_message = pedidos.append
    amb.p._conectada = True
    cheio = H.HistorySync(syncType=0, conversations=[
        H.Conversation(ID="%d@g.us" % (1000 + i)) for i in range(400)])
    amb.f["HistorySync"](amb.c, types.SimpleNamespace(Data=cheio))
    for _ in range(100):
        if len(pedidos) == len(cr.VARIANTES):
            break
        threading.Event().wait(0.05)
    assert len(pedidos) == len(cr.VARIANTES)


def test_resposta_do_celular_encerra_os_pedidos(amb, monkeypatch):
    from aurora_social.provedores import conversas_recentes as cr
    monkeypatch.setattr(cr, "ESPERA_INICIAL", 0.3)
    monkeypatch.setattr(cr, "ESPERA_ENTRE_PEDIDOS", 0.3)
    pedidos = []
    amb.p.cliente.send_peer_message = pedidos.append
    amb.p._conectada = True
    cheio = H.HistorySync(syncType=0, conversations=[
        H.Conversation(ID="%d@g.us" % (1000 + i)) for i in range(400)])
    amb.f["HistorySync"](amb.c, types.SimpleNamespace(Data=cheio))
    resposta = H.HistorySync()      # tipo 9: o proto 0.10 nao o conhece
    resposta.ParseFromString(b"\x08\x09")
    assert cr.tipo_do_pacote(resposta) == cr.SYNC_CONVERSAS_RECENTES
    amb.f["HistorySync"](amb.c, types.SimpleNamespace(Data=resposta))
    threading.Event().wait(1)
    assert pedidos == []


def test_bootstrap_curto_nao_pede_nada(amb, monkeypatch):
    from aurora_social.provedores import conversas_recentes as cr
    monkeypatch.setattr(cr, "ESPERA_INICIAL", 0.01)
    pedidos = []
    amb.p.cliente.send_peer_message = pedidos.append
    amb.p._conectada = True
    curto = H.HistorySync(syncType=0, conversations=[
        H.Conversation(ID="%d@g.us" % (1000 + i)) for i in range(50)])
    amb.f["HistorySync"](amb.c, types.SimpleNamespace(Data=curto))
    threading.Event().wait(0.3)
    assert pedidos == []


def test_historico_guarda_a_ficha_das_midias(amb):
    from neonize.proto.waWeb import WAWebProtobufsWeb_pb2 as W
    from neonize.proto.waCommon import WACommon_pb2 as C
    import time as t
    agora = int(t.time())
    info = W.WebMessageInfo(
        key=C.MessageKey(remoteJID="5551988887777@s.whatsapp.net", ID="H9"),
        message=msg_foto("H9"), messageTimestamp=agora, pushName="Ana")
    amb.p.guardar_historico(H.HistorySync(syncType=3, conversations=[
        H.Conversation(ID="5551988887777@s.whatsapp.net",
                       messages=[H.HistorySyncMsg(message=info)])]))
    assert amb.banco.ficha("w1", "5551988887777@s.whatsapp.net", "H9")


def base_de(msg):
    from aurora_social.midia import armazem
    return armazem.caminho_base(msg)


def test_reconecta_sozinho_e_avisa_sincronia_interrompida(tmp_path,
                                                          monkeypatch):
    monkeypatch.setattr(wa, "ESPERAS_RECONEXAO", (0.05,))
    fila = queue.Queue()
    b = ev.Barramento()
    b.ouvir(fila.put)
    banco = Banco(str(tmp_path / "r.db"))
    clientes = []

    class Cai(ClienteFalso):
        def connect(self):
            if len(clientes) == 1:      # a primeira conexao cai logo
                return
            super().connect()

    def fabrica():
        c = Cai()
        clientes.append(c)
        return c

    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=fabrica)
    p._progresso_historico = 57          # o historico estava no meio
    p.iniciar()
    try:
        e = esperar(fila, ev.ProgressoSincronia)
        assert e.interrompida and e.percentual == 57
        for _ in range(200):
            if len(clientes) >= 2:
                break
            threading.Event().wait(0.02)
        assert len(clientes) == 2         # criou outro cliente e reconectou
    finally:
        p.parar()
        banco.fechar()


def test_nao_reconecta_se_a_sessao_foi_aberta_em_outro_lugar(tmp_path,
                                                             monkeypatch):
    monkeypatch.setattr(wa, "ESPERAS_RECONEXAO", (0.05,))
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    clientes = []

    def fabrica():
        c = ClienteFalso()
        c.connect = lambda: None
        clientes.append(c)
        return c

    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=fabrica)
    p._nao_reconectar = True
    p.iniciar()
    threading.Event().wait(0.4)
    p.parar()
    banco.fechar()
    assert len(clientes) == 1


def _com_mencoes(texto, *jids):
    ctx = E.ContextInfo(mentionedJID=list(jids))
    return E.Message(extendedTextMessage=E.ExtendedTextMessage(
        text=texto, contextInfo=ctx))


def test_converter_guarda_quem_foi_mencionado():
    x, _ = wa.converter(evento("A9", _com_mencoes(
        "oi @5551988887777", "5551988887777@s.whatsapp.net")), "w1", "c")
    assert m.extras_de(x)["mencoes"] == [
        {"jid": "5551988887777@s.whatsapp.net"}]
    sem, _ = wa.converter(evento("A8", E.Message(conversation="oi")),
                          "w1", "c")
    assert m.extras_de(sem)["mencoes"] == []


def test_mencoes_com_nome_do_contato_perfil_empresa_e_telefone(amb):
    amb.c.outros = {
        "5551977770001": dict(PushName="Beto do Perfil"),
        "5551977770002": dict(BusinessName="Padaria Central"),
        "5551977770003": dict(PushName="Perfil", BusinessName="Empresa",
                              FullName="Nome na Agenda")}
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    texto = ("@5551988887777 @5551977770001 @5551977770002 "
             "@5551977770003 @5551900000000 e @55519777700011")
    jids = ["5551988887777@s.whatsapp.net", "5551977770001@s.whatsapp.net",
            "5551977770002@s.whatsapp.net", "5551977770003@s.whatsapp.net",
            "5551900000000@s.whatsapp.net"]
    amb.f["Message"](amb.c, evento("MM1", _com_mencoes(texto, *jids),
                                   grupo=True, chat="1203", remetente=
                                   "5551988887777"))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    # contato > perfil > empresa > telefone; "@...11" (outro numero) intacto
    assert nova.texto == ("@Ana Silva @Beto do Perfil @Padaria Central "
                          "@Nome na Agenda @+5551900000000 e @55519777700011")
    men = m.extras_de(nova)["mencoes"]
    assert men[0] == {"jid": jids[0], "nome": "Ana Silva",
                      "id": jids[0], "telefone": "+5551988887777"}
    assert men[4]["nome"] == "+5551900000000"
    guardada = amb.banco.mensagem("w1", "1203@g.us", "MM1")
    assert guardada.texto == nova.texto


def test_mencao_com_endereco_lid_vira_o_numero(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("MM2", _com_mencoes(
        "oi @lid1", "lid1@lid"), grupo=True, chat="1203",
        remetente="5551988887777"))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    men = m.extras_de(nova)["mencoes"][0]
    assert men["id"] == "5551977776666@s.whatsapp.net"
    assert men["telefone"] == "+5551977776666"
    assert nova.texto == "oi @+5551977776666"


def test_historico_tambem_guarda_as_mencoes():
    from neonize.proto.waWeb import WAWebProtobufsWeb_pb2 as W
    info = W.WebMessageInfo(
        key=W.WebMessageInfo.DESCRIPTOR.fields_by_name["key"].message_type
        ._concrete_class(remoteJID="1203@g.us", fromMe=False, ID="H1"),
        message=_com_mencoes("oi @5551988887777",
                             "5551988887777@s.whatsapp.net"),
        messageTimestamp=TS)
    x, _ = wa.converter_historico(info, "w1", "1203@g.us")
    assert m.extras_de(x)["mencoes"] == [
        {"jid": "5551988887777@s.whatsapp.net"}]


def _receber(amb, id, chat, servidor, pushname="", texto="oi"):
    amb.f["Message"](amb.c, evento(id, E.Message(conversation=texto),
                                   chat=chat, servidor=servidor,
                                   pushname=pushname))
    return esperar(amb.fila, ev.MensagemNova).conversa


def test_conversa_com_endereco_lid_nunca_mostra_o_codigo(amb):
    amb.c.outros = {"99887766554433221": dict(BusinessName="Padaria Central"),
                    "11223344556677889": dict(PushName="Beto do Perfil")}
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    # empresa (so nome de registro), pessoa (so perfil) e sem nada
    assert _receber(amb, "L1", "99887766554433221", "lid").nome == \
        "Padaria Central"
    assert _receber(amb, "L2", "11223344556677889", "lid").nome == \
        "Beto do Perfil"
    assert _receber(amb, "L3", "55544433322211100", "lid").nome == \
        wa.SEM_NOME
    # com numero conhecido, vence o nome da agenda do numero
    assert _receber(amb, "L4", "lid1", "lid").nome == "+5551977776666"


def test_conversa_guardada_com_codigo_ganha_nome_quando_chega_mensagem(amb):
    amb.c.outros = {"99887766554433221": dict(PushName="Carla")}
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    antiga = m.Conversa(amb.p.conta.id, "99887766554433221@lid",
                        "99887766554433221", "whatsapp", "privada")
    amb.p._conversas[antiga.id] = antiga
    assert _receber(amb, "L5", "99887766554433221", "lid").nome == "Carla"


def test_mensagem_de_canal_ganha_o_nome_do_canal(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    conv = _receber(amb, "C1", "120363000000000001", "newsletter")
    assert conv.tipo == "canal"
    for _ in range(50):
        if conv.nome != wa.CANAL_SEM_NOME:
            break
        threading.Event().wait(0.02)
    assert amb.p._conversas["120363000000000001@newsletter"].nome == \
        "Canal de Notícias"


def test_nome_de_participante_usa_agenda_ou_telefone(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    assert amb.p.nome_de_participante("5551988887777@s.whatsapp.net") == \
        "Ana Silva"
    assert amb.p.nome_de_participante("5551900000000@s.whatsapp.net") == \
        "+5551900000000"
    assert amb.p.nome_de_participante("55544433322211100@lid") == ""


def test_mensagem_de_empresa_com_modelo_e_botao_de_link():
    h = E.TemplateMessage.HydratedFourRowTemplate(
        hydratedTitleText="Pedido enviado",
        hydratedContentText="Seu pedido 123 saiu para entrega.",
        hydratedFooterText="Loja X",
        hydratedButtons=[E.HydratedTemplateButton(
            urlButton=E.HydratedTemplateButton.HydratedURLButton(
                displayText="Rastrear", URL="https://x.com/r/123"))])
    msg, _ = wa.converter(evento("T1", E.Message(
        templateMessage=E.TemplateMessage(hydratedTemplate=h))), "w1", "c")
    assert msg.tipo == m.TEXTO
    assert msg.texto == ("Pedido enviado\nSeu pedido 123 saiu para entrega."
                         "\nLoja X\nBotões: Rastrear")
    assert m.extras_de(msg)["botoes"] == [["Rastrear", "https://x.com/r/123"]]


def test_mensagem_interativa_com_botao_cta_url_e_botoes_simples():
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="cta_url", buttonParamsJSON=
            '{"display_text":"Abrir site","url":"https://loja.com"}'),
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="quick_reply", buttonParamsJSON='{"display_text":"Sim"}')])
    inter = E.InteractiveMessage(
        body=E.InteractiveMessage.Body(text="Olá! Veja a oferta."),
        footer=E.InteractiveMessage.Footer(text="Loja"), nativeFlowMessage=nf)
    msg, _ = wa.converter(evento("I1", E.Message(interactiveMessage=inter)),
                          "w1", "c")
    assert msg.texto == "Olá! Veja a oferta.\nLoja\nBotões: Abrir site, Sim"
    assert m.extras_de(msg)["botoes"] == [["Abrir site", "https://loja.com"]]
    resp = E.Message(buttonsResponseMessage=E.ButtonsResponseMessage(
        selectedDisplayText="Sim"))
    msg, _ = wa.converter(evento("I2", resp), "w1", "c")
    assert msg.texto == "resposta: Sim" and msg.tipo == m.TEXTO


def test_conteudo_desconhecido_diz_qual_e_o_tipo_para_tratarmos():
    msg, _ = wa.converter(evento("U1", E.Message(
        requestPhoneNumberMessage=E.RequestPhoneNumberMessage())), "w1", "c")
    assert msg.tipo == m.OUTRO
    assert "requestPhoneNumberMessage" in msg.texto


def test_registro_de_chamada_vira_linha_na_conversa():
    def texto(**campos):
        tipo, texto, *_ = wa.conteudo_de(E.Message(
            callLogMesssage=E.CallLogMessage(**campos)))
        assert tipo == m.OUTRO
        return texto
    C = E.CallLogMessage
    assert texto(callOutcome=C.MISSED) == "Chamada de voz perdida"
    assert texto(isVideo=True, callOutcome=C.REJECTED) == \
        "Chamada de vídeo recusada"
    assert texto(callOutcome=C.CONNECTED, durationSecs=65) == \
        "Chamada de voz atendida, durou 1 minuto e 5 segundos"
    assert texto(callOutcome=C.ACCEPTED_ELSEWHERE) == \
        "Chamada de voz atendida em outro aparelho"
    assert texto(callOutcome=C.MISSED, callType=C.VOICE_CHAT) == \
        "Conversa de voz perdida"
    assert texto(callOutcome=C.SILENCED_UNKNOWN_CALLER) == \
        "Chamada de voz de desconhecido silenciada"


def _resposta_da_meta_ai(*secoes, **campos):
    import json
    x = E.Message().richResponseMessage.__class__(**campos)
    if secoes:
        x.unifiedResponse.data = json.dumps(
            {"response_id": "r", "sections": list(secoes)}).encode()
    return E.Message(richResponseMessage=x)


def _secao(**primitivo):
    return {"view_model": {"__typename": "GenAISingleLayoutViewModel",
                           "primitive": primitivo}}


def test_resposta_da_meta_ai_formato_novo_vira_texto():
    tipo, texto, *_ = wa.conteudo_de(_resposta_da_meta_ai(
        _secao(__typename="GenAIBotThinkingStatusPrimitive", title="Pensando"),
        _secao(__typename="GenAIMarkdownTextUXPrimitive",
               text="Olá {{c1}}mundo{{/c1}}"),
        _secao(__typename="GenAICodeUXPrimitive",
               code_blocks=[{"content": "a = "}, {"content": "1"}]),
        _secao(__typename="GenATableUXPrimitive",
               rows=[{"cells": ["x", "y"]}, {"cells": ["1", "2"]}]),
        _secao(__typename="GenAIDividerPrimitive"),
        {"view_model": {"__typename": "GenAIVStackLayoutViewModel",
                        "primitives": [{"__typename": "FOATextPrimitive",
                                        "text": "fim"}]}}))
    assert tipo == m.TEXTO
    assert texto == "Olá mundo\na = 1\nx | y\n1 | 2\nfim"


def test_resposta_da_meta_ai_formato_antigo_vira_texto():
    x = E.Message()
    r = x.richResponseMessage
    r.submessages.add(messageText="Oi")
    tabela = r.submessages.add()
    tabela.tableMetadata.title = "Tabela"
    tabela.tableMetadata.rows.add(items=["a", "b"])
    assert wa.conteudo_de(x)[:2] == (m.TEXTO, "Oi\nTabela\na | b")


def test_resposta_da_meta_ai_ilegivel_segue_dizendo_o_tipo():
    x = E.Message()
    x.richResponseMessage.unifiedResponse.data = b"\x00nao e json"
    tipo, texto, *_ = wa.conteudo_de(x)
    assert (tipo, texto) == (m.OUTRO, "tipo do WhatsApp: richResponseMessage")
    tipo, texto, *_ = wa.conteudo_de(_resposta_da_meta_ai(
        _secao(__typename="GenAIDividerPrimitive")))
    assert (tipo, texto) == (m.OUTRO, "tipo do WhatsApp: richResponseMessage")


def test_conversa_so_com_telefone_ganha_nome_verificado_da_empresa(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    antiga = m.Conversa(amb.p.conta.id, "556136863608@s.whatsapp.net",
                        "+556136863608", "whatsapp", "privada")
    amb.p._conversas[antiga.id] = antiga
    ev_ = evento("V1", E.Message(conversation="oi"), chat="556136863608",
                 pushname="")
    ev_.Info.VerifiedName.Details.verifiedName = "Banco Exemplo"
    amb.f["Message"](amb.c, ev_)
    assert esperar(amb.fila, ev.MensagemNova).conversa.nome == "Banco Exemplo"


def test_conversa_privada_sem_pushname_usa_o_nome_da_conversa_como_autor(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("P1", E.Message(conversation="oi"),
                                   chat="5511912617423", pushname=""))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.autor == "+5511912617423"


def test_conversa_so_com_telefone_pergunta_o_nome_da_empresa_ao_whatsapp(amb):
    amb.c.empresas = {"556136863608": "99 Pay"}
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    conv = _receber(amb, "E1", "556136863608", "s.whatsapp.net", pushname="")
    for _ in range(50):
        if conv.nome == "99 Pay":
            break
        threading.Event().wait(0.02)
    assert conv.nome == "99 Pay"
    for _ in range(50):
        if amb.p.banco.conversas(amb.p.conta.id)[0].nome == "99 Pay":
            break
        threading.Event().wait(0.02)
    assert amb.p.banco.conversas(amb.p.conta.id)[0].nome == "99 Pay"


def test_estrutura_interativa_descreve_botoes_sem_imagem_nem_texto_longo():
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="quick_reply", buttonParamsJSON='{"id":"1","display_text":"Sim"}')])
    inter = E.InteractiveMessage(
        body=E.InteractiveMessage.Body(text="x" * 200), nativeFlowMessage=nf)
    forma = wa.estrutura_interativa(E.Message(interactiveMessage=inter))
    botao = forma["interactiveMessage"]["nativeFlowMessage"]["buttons"][0]
    assert botao["name"] == "quick_reply"
    assert len(forma["interactiveMessage"]["body"]["text"]) <= 81
    assert wa.estrutura_interativa(E.Message(conversation="oi")) is None


def test_acoes_interativas_mostram_o_nome_e_so_as_chaves_dos_parametros():
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="galaxy_message",
            buttonParamsJSON='{"flow_token":"segredo-123","flow_id":"99",'
                             '"flow_cta":"Iniciar atendimento"}'),
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="Nome com Texto Livre", buttonParamsJSON="isto nao e json")])
    msg = E.Message(interactiveMessage=E.InteractiveMessage(nativeFlowMessage=nf))
    acoes = wa.acoes_interativas(msg)
    assert acoes[0] == {"acao": "galaxy_message",
                        "chaves": ["flow_cta", "flow_id", "flow_token"]}
    assert acoes[1]["acao"] == "<texto 20>"
    assert acoes[1]["chaves"] == ["<json invalido>"]
    texto = str(acoes)
    for proibido in ("segredo-123", "Iniciar atendimento", "99"):
        assert proibido not in texto


def test_botao_de_formulario_do_whatsapp_vira_acao_com_o_rotulo_do_flow():
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="galaxy_message",
            buttonParamsJSON='{"flow_token":"t","flow_id":"123",'
                             '"flow_cta":"Iniciar atendimento"}')])
    msg = E.Message(interactiveMessage=E.InteractiveMessage(
        body=E.InteractiveMessage.Body(text="Clique abaixo"),
        nativeFlowMessage=nf))
    acoes = wa.acoes_do_whatsapp(msg)
    assert acoes == [{"tipo": "formulario", "indice": 0,
                      "rotulo": "Iniciar atendimento", "id": "123",
                      "params": acoes[0]["params"]}]
    assert json.loads(acoes[0]["params"])["flow_id"] == "123"
    assert wa.rotulos_dos_botoes(msg)[0] == ["Iniciar atendimento"]         if hasattr(wa, "rotulos_dos_botoes") else True
    assert wa.NOMES_ACOES_INTERATIVAS["galaxy_message"] ==         "formulário do WhatsApp"


def test_acoes_interativas_da_resposta_a_um_formulario():
    resp = E.InteractiveResponseMessage(
        nativeFlowResponseMessage=E.InteractiveResponseMessage.
        NativeFlowResponseMessage(name="galaxy_message",
                                  paramsJSON='{"flow_token":"x","nome":"Ana"}'))
    acoes = wa.acoes_interativas(E.Message(interactiveResponseMessage=resp))
    assert acoes == [{"resposta": "galaxy_message",
                      "chaves": ["flow_token", "nome"]}]
    assert wa.acoes_interativas(E.Message(conversation="oi")) == []


def test_album_foto_dentro_de_associated_child_aparece_e_cabecalho_some():
    foto = E.Message(imageMessage=E.ImageMessage(caption="da viagem",
                                                  fileLength=10))
    filha = E.Message(associatedChildMessage=E.FutureProofMessage(
        message=foto))
    msg, _ = wa.converter(evento("A1", filha), "w1", "c")
    assert msg.tipo == m.FOTO and msg.texto == "da viagem"
    cab = E.Message(albumMessage=E.AlbumMessage(expectedImageCount=3))
    assert wa.converter(evento("A2", cab), "w1", "c") == (None, "")
    aviso = E.Message(groupStatusMentionMessage=E.FutureProofMessage())
    assert wa.converter(evento("A3", aviso), "w1", "c") == (None, "")


def test_comentario_e_convite_de_grupo_viram_texto():
    com = E.Message(commentMessage=E.CommentMessage(
        message=E.Message(conversation="boa ideia")))
    msg, _ = wa.converter(evento("K1", com), "w1", "c")
    assert msg.tipo == m.TEXTO and msg.texto == "boa ideia"
    conv = E.Message(groupInviteMessage=E.GroupInviteMessage(
        groupName="Família", caption="entra aí"))
    msg, _ = wa.converter(evento("K2", conv), "w1", "c")
    assert msg.tipo == m.OUTRO
    assert msg.texto == "convite para o grupo: Família\nentra aí"


def test_lista_mostra_as_opcoes_no_texto():
    lista = E.ListMessage(title="Escolha", description="Como podemos ajudar?",
                          sections=[E.ListMessage.Section(rows=[
                              E.ListMessage.Row(title="Segunda via"),
                              E.ListMessage.Row(title="Atendente")])])
    msg, _ = wa.converter(evento("LS1", E.Message(listMessage=lista)),
                          "w1", "c")
    assert msg.texto.endswith("Opções: Segunda via, Atendente")


def test_consulta_de_empresas_em_lote_renomeia_so_quem_tem_telefone(amb):
    amb.c.empresas = {"556136863608": "99 Pay", "5511953057252": "Verisure"}
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    conta = amb.p.conta.id
    for cid, nome in (("556136863608@s.whatsapp.net", "+556136863608"),
                      ("5511953057252@s.whatsapp.net", "+5511953057252"),
                      ("5551988887777@s.whatsapp.net", "Ana Silva")):
        amb.p._conversas[cid] = m.Conversa(conta, cid, nome, "whatsapp",
                                           "privada")
    amb.p._consultar_empresas(list(amb.p._conversas))
    nomes = {c.id.split("@")[0]: c.nome for c in amb.p._conversas.values()}
    assert nomes["556136863608"] == "99 Pay"
    assert nomes["5511953057252"] == "Verisure"
    assert nomes["5551988887777"] == "Ana Silva"


def test_pagamento_interativo_sem_texto_vira_solicitacao_de_pagamento():
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="payment_info", buttonParamsJSON='{"currency":"BRL"}')])
    msg, _ = wa.converter(evento("PG1", E.Message(
        interactiveMessage=E.InteractiveMessage(nativeFlowMessage=nf))),
        "w1", "c")
    assert msg.tipo == m.TEXTO
    assert msg.texto == "mensagem interativa: solicitação de pagamento"


def test_pagamento_interativo_mostra_valor_itens_e_pix():
    params = json.dumps({
        "currency": "BRL", "reference_id": "A123",
        "total_amount": {"value": 125990, "offset": 100},
        "order": {"items": [
            {"name": "Cadeira", "quantity": 2,
             "amount": {"value": 62995, "offset": 100}}]},
        "payment_settings": [{"type": "pix_static_code", "pix_static_code": {
            "key": "12345678900", "merchant_name": "Loja"}}]})
    nf = E.InteractiveMessage.NativeFlowMessage(buttons=[
        E.InteractiveMessage.NativeFlowMessage.NativeFlowButton(
            name="review_and_pay", buttonParamsJSON=params)])
    msg, _ = wa.converter(evento("PG2", E.Message(
        interactiveMessage=E.InteractiveMessage(nativeFlowMessage=nf))),
        "w1", "c")
    assert msg.texto == (
        "mensagem interativa: solicitação de pagamento\n"
        "2 x Cadeira, R$ 629,95\nTotal: R$ 1.259,90\nReferência: A123\n"
        "Pix: 12345678900, Loja")


def _modelo_com_botoes():
    h = E.TemplateMessage.HydratedFourRowTemplate(
        hydratedContentText="Você confirma a consulta?",
        hydratedButtons=[
            E.HydratedTemplateButton(
                index=0, quickReplyButton=E.HydratedTemplateButton.
                HydratedQuickReplyButton(displayText="Sim", ID="s")),
            E.HydratedTemplateButton(
                index=1, quickReplyButton=E.HydratedTemplateButton.
                HydratedQuickReplyButton(displayText="Não", ID="n")),
            E.HydratedTemplateButton(
                index=2, urlButton=E.HydratedTemplateButton.
                HydratedURLButton(displayText="Site", URL="https://x.com"))])
    return E.Message(templateMessage=E.TemplateMessage(
        hydratedFourRowTemplate=h))


def test_acoes_guardam_so_botoes_de_resposta_e_opcoes_de_lista():
    msg, _ = wa.converter(evento("A1", _modelo_com_botoes()), "w1", "c")
    acoes = m.extras_de(msg)["acoes"]
    assert [(a["tipo"], a["rotulo"], a["id"], a["indice"]) for a in acoes] \
        == [("modelo", "Sim", "s", 0), ("modelo", "Não", "n", 1)]
    lista = E.ListMessage(title="Escolha", sections=[E.ListMessage.Section(
        rows=[E.ListMessage.Row(title="Convênio", rowID="c1",
                                description="Plano"),
              E.ListMessage.Row(title="Particular", rowID="p1")])])
    msg, _ = wa.converter(evento("A2", E.Message(listMessage=lista)),
                          "w1", "c")
    acoes = m.extras_de(msg)["acoes"]
    assert [(a["tipo"], a["rotulo"], a["id"]) for a in acoes] == [
        ("lista", "Convênio", "c1"), ("lista", "Particular", "p1")]
    msg, _ = wa.converter(evento("A3", E.Message(conversation="oi")),
                          "w1", "c")
    assert m.extras_de(msg)["acoes"] == []


def test_tocar_botao_de_modelo_responde_citando_a_mensagem(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("B1", _modelo_com_botoes()))
    recebida = esperar(amb.fila, ev.MensagemNova).mensagem
    acao = m.extras_de(recebida)["acoes"][1]
    amb.p.responder_acao(recebida, acao)
    esperar(amb.fila, ev.MensagemNova)
    _, proto = amb.c.enviadas[-1]
    r = proto.templateButtonReplyMessage
    assert (r.selectedID, r.selectedDisplayText, r.selectedIndex) == \
        ("n", "Não", 1)
    assert r.contextInfo.stanzaID == "B1"


def test_escolher_opcao_de_lista_e_botoes_simples(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    recebida = m.Mensagem("w1", "5551988887777@s.whatsapp.net", "L1",
                          texto="Escolha")
    amb.p.responder_acao(recebida, {"tipo": "lista", "rotulo": "Particular",
                                    "id": "p1", "descricao": ""})
    esperar(amb.fila, ev.MensagemNova)
    r = amb.c.enviadas[-1][1].listResponseMessage
    assert r.title == "Particular" and r.singleSelectReply.selectedRowID == "p1"
    amb.p.responder_acao(recebida, {"tipo": "botoes", "rotulo": "Sim",
                                    "id": "1"})
    esperar(amb.fila, ev.MensagemNova)
    b = amb.c.enviadas[-1][1].buttonsResponseMessage
    assert (b.selectedButtonID, b.selectedDisplayText) == ("1", "Sim")


def test_falha_ao_tocar_botao_nao_devolve_texto_para_a_caixa(amb):
    recebida = m.Mensagem("w1", "5551988887777@s.whatsapp.net", "L1")
    amb.p.responder_acao(recebida, {"tipo": "botoes", "rotulo": "Sim",
                                    "id": "1"})
    falha = esperar(amb.fila, ev.EnvioFalhou)
    assert falha.motivo == "sem conexão" and not falha.devolver_texto


def test_modo_de_depuracao_guarda_a_estrutura_original(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("D0", E.Message(conversation="antes")))
    esperar(amb.fila, ev.MensagemNova)
    cid = "5551988887777@s.whatsapp.net"
    assert amb.banco.depuracao_de("w1", cid, "D0") == ""     # modo desligado
    amb.banco.depuracao = True
    amb.f["Message"](amb.c, evento("D1", _modelo_com_botoes()))
    esperar(amb.fila, ev.MensagemNova)
    bruto = amb.banco.depuracao_de("w1", cid, "D1")
    assert "Você confirma a consulta?" in bruto and "quickReplyButton" in bruto
    assert "info" in bruto and "mensagem" in bruto


def test_depurar_conversa_explica_como_o_nome_foi_achado(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    dados = amb.p.depurar_conversa("5551988887777@s.whatsapp.net")
    assert dados["numero"] == "5551988887777@s.whatsapp.net"
    assert "nome_escolhido" in dados
    assert amb.p.depurar_conversa("sem-arroba") == {
        "conversa_id": "sem-arroba"}


def _buttons_message():
    return E.Message(buttonsMessage=E.ButtonsMessage(
        contentText="Você precisa de assistência?", buttons=[
            E.ButtonsMessage.Button(
                buttonID="1", buttonText=E.ButtonsMessage.Button.ButtonText(
                    displayText="Automóvel"), type=1),
            E.ButtonsMessage.Button(
                buttonID="2", buttonText=E.ButtonsMessage.Button.ButtonText(
                    displayText="Residência"), type=1)]))


def test_mensagem_com_botoes_guarda_o_original_para_citar_inteira():
    msg, _ = wa.converter(evento("O1", _buttons_message()), "w1", "c")
    extras = m.extras_de(msg)
    assert "Residência" in extras["original"]
    assert [a["id"] for a in extras["acoes"]] == ["1", "2"]
    msg, _ = wa.converter(evento("O2", E.Message(conversation="oi")),
                          "w1", "c")
    assert m.extras_de(msg)["original"] == ""


def test_resposta_de_botao_tenta_variantes_quando_o_servidor_recusa(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    ev_ = evento("O3", _buttons_message())
    amb.f["Message"](amb.c, ev_)
    recebida = esperar(amb.fila, ev.MensagemNova).mensagem
    recebida.remetente = "94476496285751@lid"
    acao = m.extras_de(recebida)["acoes"][1]
    amb.c.recusar_479 = 1                    # a do celular (conversa LID)
    amb.p.responder_acao(recebida, acao)
    esperar(amb.fila, ev.MensagemNova)
    destino, proto = amb.c.enviadas[-1]
    r = proto.buttonsResponseMessage
    assert destino == "5551988887777@s.whatsapp.net"      # 2a variante
    assert (r.selectedButtonID, r.selectedDisplayText) == ("2", "Residência")
    assert r.contextInfo.quotedMessage.HasField("buttonsMessage")
    assert r.contextInfo.participant == "94476496285751@lid"


def test_resposta_de_botao_so_falha_se_todas_as_variantes_forem_recusadas(
        amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("O4", _buttons_message()))
    recebida = esperar(amb.fila, ev.MensagemNova).mensagem
    recebida.remetente = "94476496285751@lid"
    amb.c.recusar_479 = 99
    amb.p.responder_acao(recebida, m.extras_de(recebida)["acoes"][0])
    falha = esperar(amb.fila, ev.EnvioFalhou)
    assert "erro do WhatsApp" in falha.motivo and not falha.devolver_texto
    assert amb.c.recusar_479 == 99 - 3       # tentou as 3 variantes


def test_resposta_de_botao_tenta_primeiro_a_do_celular_sem_embrulho(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("O5", _buttons_message()))
    recebida = esperar(amb.fila, ev.MensagemNova).mensagem
    recebida.remetente = "94476496285751@lid"
    amb.p.responder_acao(recebida, m.extras_de(recebida)["acoes"][1])
    esperar(amb.fila, ev.MensagemNova)
    destino, proto = amb.c.enviadas[-1]
    assert destino == "94476496285751@lid"
    # sem embrulho: a empresa ignora o que vem dentro de "documento com
    # legenda" (o servidor aceita, mas ela nao responde)
    assert not proto.HasField("documentWithCaptionMessage")
    r = proto.buttonsResponseMessage
    assert (r.selectedButtonID, r.selectedDisplayText) == ("2", "Residência")
    assert r.contextInfo.stanzaID == "O5"


def test_enviar_voz_foto_e_documento(amb, dados_midia, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    ogg = tmp_path / "voz-1.ogg"
    ogg.write_bytes(open(os.path.join(os.path.dirname(__file__), "amostras",
                                      "voz.ogg"), "rb").read())
    voz = envio.preparar(str(ogg), voz=True, temporario=True)
    amb.p.enviar_arquivo(cid, voz)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.enviada_daqui and nova.mensagem.tipo == m.VOZ
    assert nova.mensagem.segundos == voz.segundos
    audio = amb.c.enviadas[-1][1].audioMessage
    assert audio.PTT and audio.seconds == voz.segundos
    assert audio.mimetype == "audio/ogg; codecs=opus" and audio.URL
    assert not ogg.exists()                       # movida para o armazem
    reg = amb.banco.midia("w1", cid, nova.mensagem.id)
    assert reg and os.path.isfile(reg[0])

    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff")
    amb.p.enviar_arquivo(cid, envio.preparar(str(foto)), "olha")
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.tipo == m.FOTO and nova.mensagem.texto == "olha"
    assert amb.c.enviadas[-1][1] == ("imagem", str(foto), "olha")
    assert foto.exists()

    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo(cid, envio.preparar(str(pdf)), "falhar")
    falha = esperar(amb.fila, ev.EnvioFalhou)
    assert falha.tipo == m.DOCUMENTO and not falha.devolver_texto
    assert "erro do WhatsApp" in falha.motivo


def test_enviar_midia_como_resposta_e_com_mencao(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo(
        cid, envio.preparar(str(pdf)), "veja @Ana", "ORIG1",
        [{"id": "5551999@s.whatsapp.net", "nome": "Ana"}])
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.resposta_a == "ORIG1" and nova.texto == "veja @Ana"
    doc = amb.c.enviadas[-1][1].documentMessage
    assert doc.caption == "veja @5551999"
    assert doc.contextInfo.stanzaID == "ORIG1"
    assert list(doc.contextInfo.mentionedJID) == ["5551999@s.whatsapp.net"]


def test_enviar_texto_com_mencao_leva_o_jid(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.enviar_texto("120363@g.us", "oi @Ana Lima", "", [
        {"id": "5552@s.whatsapp.net", "nome": "Ana Lima"}])
    esperar(amb.fila, ev.MensagemNova)
    ext = amb.c.enviadas[-1][1].extendedTextMessage
    assert ext.text == "oi @5552"
    assert list(ext.contextInfo.mentionedJID) == ["5552@s.whatsapp.net"]


def test_enviar_arquivo_sem_conexao(amb, tmp_path):
    from aurora_social.midia import envio
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo("5551@s.whatsapp.net", envio.preparar(str(pdf)))
    assert esperar(amb.fila, ev.EnvioFalhou).motivo == "sem conexão"


class _EnviarParaCanalFalso:
    """A funcao EnviarParaCanal da DLL (ctypes): guarda o que recebeu."""
    argtypes = restype = None

    def __init__(self, resposta=b"ok:CANAL1:1700000000"):
        self.resposta, self.chamadas = resposta, []

    def __call__(self, uuid, para, corpo, tamanho, handle):
        self.chamadas.append((para.decode(), E.Message.FromString(corpo),
                              handle.decode()))
        return self.resposta


def _canal_com_dll(amb, **kw):
    envio_canal = _EnviarParaCanalFalso(**kw)
    amb.c._NewClient__client = types.SimpleNamespace(
        EnviarParaCanal=envio_canal)
    amb.c.uuid = b"u1"
    amb.c.sobe = []

    def upload_newsletter(dados, tipo):
        amb.c.sobe.append((len(dados), tipo.name))
        return types.SimpleNamespace(
            url="https://mmg/c", DirectPath="/c", Handle="H123",
            FileLength=len(dados), FileSHA256=b"s",
            FileEncSHA256=b"", MediaKey=b"")
    amb.c.upload_newsletter = upload_newsletter
    return envio_canal


def test_foto_para_canal_sobe_sem_cifra_e_leva_o_handle(amb, tmp_path):
    """Canal nao e cifrado: upload_newsletter + handle no envio (DLL)."""
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    dll = _canal_com_dll(amb)
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"JPEG" + b"0" * 49)
    cid = "120363@newsletter"
    amb.p.enviar_arquivo(cid, envio.preparar(str(foto)), "Novidade",
                         "ORIG9", [{"id": "5551@s.whatsapp.net",
                                    "nome": "Ana"}])
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    assert nova.id == "CANAL1" and nova.resposta_a == ""
    assert amb.c.sobe == [(53, "MediaImage")]
    para, msg, handle = dll.chamadas[0]
    assert para == cid and handle == "H123"
    img = msg.imageMessage
    assert img.caption == "Novidade" and img.URL == "https://mmg/c"
    assert img.directPath == "/c" and not img.HasField("mediaKey")
    assert not img.HasField("fileEncSHA256")
    assert not img.contextInfo.stanzaID           # sem resposta em canal
    assert not amb.c.enviadas                     # nada pelo envio comum


def test_voz_e_documento_para_canal(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    dll = _canal_com_dll(amb)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo("120363@newsletter", envio.preparar(str(pdf)))
    esperar(amb.fila, ev.MensagemNova)
    doc = dll.chamadas[-1][1].documentMessage
    assert doc.fileName == "r.pdf" and doc.URL == "https://mmg/c"
    assert amb.c.sobe[-1][1] == "MediaDocument"


def test_midia_para_canal_com_dll_antiga_avisa(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.c._NewClient__client = types.SimpleNamespace()
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo("120363@newsletter", envio.preparar(str(pdf)))
    falha = esperar(amb.fila, ev.EnvioFalhou)
    assert "não envia mídia para canais" in falha.motivo


def test_midia_para_canal_recusada_pelo_whatsapp(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _canal_com_dll(amb, resposta=b"erro:not-authorized")
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF")
    amb.p.enviar_arquivo("120363@newsletter", envio.preparar(str(pdf)))
    assert "not-authorized" in esperar(amb.fila, ev.EnvioFalhou).motivo


def test_texto_com_link_para_canal_vai_pelo_envio_comum(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.enviar_texto("120363@newsletter", "Veja https://exemplo.com/a", "")
    esperar(amb.fila, ev.MensagemNova)
    para, msg = amb.c.enviadas[-1]
    assert para == "120363@newsletter"
    assert "https://exemplo.com/a" in (msg.conversation or
                                       msg.extendedTextMessage.text)


def test_mensagem_de_grupo_com_chave_e_conteudo_no_mesmo_pacote(amb):
    """Quando alguem fala no grupo depois de trocar a chave de envio, o
    pacote traz duas partes cifradas (a chave e o conteudo) e o whatsmeow
    entrega DOIS eventos com o mesmo ID: primeiro so a chave, depois o texto.
    Marcar o ID como visto antes de ver se ha conteudo descartava o texto."""
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    chave = E.Message(senderKeyDistributionMessage=(
        E.SenderKeyDistributionMessage(groupID="g")))
    kw = dict(chat="120363000000000001", grupo=True, remetente="5551977776666")

    amb.f["Message"](amb.c, evento("G1", chave, **kw))
    amb.f["Message"](amb.c, evento("G1", E.Message(conversation="Oi grupo"),
                                   **kw))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.id == "G1" and nova.mensagem.texto == "Oi grupo"

    # o conteudo repetido continua sendo ignorado (nao duplica)
    amb.f["Message"](amb.c, evento("G1", E.Message(conversation="Oi grupo"),
                                   **kw))
    assert amb.banco.conversas("w1")[0].nao_lidas == 1
    assert len([x for x in amb.banco.mensagens("w1", nova.mensagem.conversa_id,
                                               50) if x.id == "G1"]) == 1


# --------------------------------------------- reacoes, edicoes e apagadas
def _chave(id, de_mim=False, grupo=False):
    from neonize.proto.waCommon import WACommon_pb2 as C
    return C.MessageKey(ID=id, fromMe=de_mim)


def _chegou(amb, id="M1", texto="Olá"):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento(id, E.Message(conversation=texto)))
    return esperar(amb.fila, ev.MensagemNova).mensagem


def test_reacao_aparece_na_mensagem_e_pode_ser_trocada(amb):
    original = _chegou(amb)
    reacao = E.Message(reactionMessage=E.ReactionMessage(
        key=_chave("M1"), text="👍"))
    amb.f["Message"](amb.c, evento("R1", reacao, pushname="Bruno"))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert (a.motivo, a.emoji) == ("reacao", "👍")
    assert a.quem                       # o nome do contato ou do perfil
    assert [r["emoji"] for r in m.extras_de(a.mensagem)["reacoes"]] == ["👍"]
    assert m.resumo_reacoes(a.mensagem) == "👍 de " + a.quem

    # a mesma pessoa troca de emoji: continua uma so reacao
    reacao2 = E.Message(reactionMessage=E.ReactionMessage(
        key=_chave("M1"), text="❤"))
    amb.f["Message"](amb.c, evento("R2", reacao2, pushname="Bruno"))
    b = esperar(amb.fila, ev.MensagemAtualizada)
    assert [r["emoji"] for r in m.extras_de(b.mensagem)["reacoes"]] == ["❤"]

    # e depois tira a reacao (texto vazio)
    tirar = E.Message(reactionMessage=E.ReactionMessage(key=_chave("M1"),
                                                        text=""))
    amb.f["Message"](amb.c, evento("R3", tirar, pushname="Bruno"))
    c = esperar(amb.fila, ev.MensagemAtualizada)
    assert m.extras_de(c.mensagem)["reacoes"] == []
    assert original.id == "M1"


def test_edicao_troca_o_texto_e_marca_editada(amb):
    _chegou(amb, texto="Oi")
    novo = E.Message(conversation="Oi, tudo bem?")
    edicao = E.Message(protocolMessage=E.ProtocolMessage(
        key=_chave("M1"), type=E.ProtocolMessage.MESSAGE_EDIT,
        editedMessage=novo))
    amb.f["Message"](amb.c, evento("E1", edicao))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "editada" and a.mensagem.texto == "Oi, tudo bem?"
    assert m.extras_de(a.mensagem)["editada"] is True
    assert "(editada)" in m.formatar(a.mensagem, m.ESTILO_CONTEUDO_PRIMEIRO)
    assert amb.banco.mensagem("w1", a.conversa_id, "M1").texto == \
        "Oi, tudo bem?"


def test_apagar_para_todos_esconde_o_conteudo(amb):
    _chegou(amb, texto="segredo")
    apagar = E.Message(protocolMessage=E.ProtocolMessage(
        key=_chave("M1"), type=E.ProtocolMessage.REVOKE))
    amb.f["Message"](amb.c, evento("D1", apagar))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "apagada" and a.mensagem.texto == ""
    assert m.conteudo(a.mensagem) == "mensagem apagada"
    assert "segredo" not in m.formatar(a.mensagem, m.ESTILO_AUTOR_PRIMEIRO)


def test_manter_apagadas_guarda_o_conteudo_e_so_marca(amb, monkeypatch):
    monkeypatch.setitem(m.MANTER, "apagadas", True)
    _chegou(amb, texto="segredo")
    apagar = E.Message(protocolMessage=E.ProtocolMessage(
        key=_chave("M1"), type=E.ProtocolMessage.REVOKE))
    amb.f["Message"](amb.c, evento("D1", apagar))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "apagada" and a.mensagem.texto == "segredo"
    extras = m.extras_de(a.mensagem)
    assert extras["apagada_pelo_autor"] and not extras["apagada"]
    linha = m.formatar(a.mensagem, m.ESTILO_AUTOR_PRIMEIRO)
    assert "segredo" in linha and "(apagada pelo autor)" in linha
    assert amb.banco.mensagem("w1", a.conversa_id, "M1").texto == "segredo"


def test_alteracao_de_mensagem_desconhecida_e_ignorada(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    reacao = E.Message(reactionMessage=E.ReactionMessage(
        key=_chave("NAOEXISTE"), text="👍"))
    amb.f["Message"](amb.c, evento("R9", reacao))
    # nada novo na fila: uma mensagem de verdade chega em seguida
    amb.f["Message"](amb.c, evento("M2", E.Message(conversation="depois")))
    assert esperar(amb.fila, ev.MensagemNova).mensagem.id == "M2"


def test_reacoes_no_resumo_e_nos_detalhes():
    x = m.Mensagem("w1", "c", "1", autor="Ana", texto="oi")
    m.atualizar_extras(x, reacoes=[
        {"id": "a", "quem": "Bruno", "emoji": "👍"},
        {"id": "b", "quem": "Carla", "emoji": "❤"}])
    assert m.resumo_reacoes(x) == "👍 de Bruno, ❤ de Carla"
    assert "reações: 👍 de Bruno, ❤ de Carla" in m.formatar(
        x, m.ESTILO_CONTEUDO_PRIMEIRO)
    m.atualizar_extras(x, reacoes=[{"id": str(i), "quem": "p", "emoji": "👍"}
                                   for i in range(5)])
    assert m.resumo_reacoes(x) == "5 reações"
    # os outros extras continuam
    m.guardar_extras(x, links=[("https://a.com", "a")])
    m.atualizar_extras(x, editada=True)
    assert m.extras_de(x)["links"] == [["https://a.com", "a"]]
    assert m.extras_de(x)["editada"] is True


# ------------------------------------------ audio e voz "ouvida" na lista
def test_voz_ouvida_aparece_na_linha_mas_nao_na_citacao():
    x = m.Mensagem("w1", "c", "1", autor="Ana", tipo=m.VOZ, segundos=12)
    assert m.conteudo(x) == "mensagem de voz, 12 segundos"
    m.atualizar_extras(x, ouvida=True)
    assert m.conteudo(x) == "mensagem de voz, 12 segundos, ouvida"
    assert "ouvida" in m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)
    assert "ouvida" not in m.citacao(x)
    minha = m.Mensagem("w1", "c", "2", minha=True, tipo=m.VOZ, segundos=5)
    m.atualizar_extras(minha, ouvida=True)
    assert "ouvida" not in m.conteudo(minha)


def test_whatsapp_voz_tocada_no_celular_vira_ouvida(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    voz = E.Message(audioMessage=E.AudioMessage(PTT=True, seconds=7,
                                                fileLength=900))
    amb.f["Message"](amb.c, evento("V1", voz))
    esperar(amb.fila, ev.MensagemNova)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777"),
                                      IsFromMe=True),
        MessageIDs=["V1"], Type=7))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "ouvida" and m.extras_de(a.mensagem)["ouvida"]
    assert amb.banco.mensagem("w1", a.conversa_id, "V1") is not None
    assert m.extras_de(amb.banco.mensagem(
        "w1", a.conversa_id, "V1"))["ouvida"] is True


def test_voz_tocada_no_celular_chega_tambem_como_recibo_de_reproduzida_meu(amb):
    """Com a confirmacao de leitura ligada o celular avisa os outros aparelhos
    com um recibo de reproduzida comum (tipo 6) cujo remetente sou eu."""
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    voz = E.Message(audioMessage=E.AudioMessage(PTT=True, seconds=7,
                                                fileLength=900))
    amb.f["Message"](amb.c, evento("V2", voz))
    esperar(amb.fila, ev.MensagemNova)
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=N.MessageSource(Chat=jid("5551988887777"),
                                      IsFromMe=True),
        MessageIDs=["V2"], Type=6))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "ouvida" and m.extras_de(a.mensagem)["ouvida"]


def test_arquivadas_seguem_o_celular(tmp_path):
    """O armazem local do whatsmeow guarda o que o celular arquivou."""
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    cel = {"5551@s.whatsapp.net": True, "5552@s.whatsapp.net": False}

    class Armazem:
        def get_chat_settings(self, alvo):
            chave = "%s@%s" % (alvo.User, alvo.Server)
            if chave in cel:
                return N.LocalChatSettings(Found=True, Archived=cel[chave])
            return N.LocalChatSettings(Found=False)

    p.cliente = types.SimpleNamespace(
        chat_settings=Armazem(),
        get_lid_from_pn=lambda j: (_ for _ in ()).throw(RuntimeError("n")))
    p._conectada = True
    a = m.Conversa("w1", "5551@s.whatsapp.net", "A", "whatsapp")
    c = m.Conversa("w1", "5552@s.whatsapp.net", "C", "whatsapp",
                   arquivada=True)         # estava marcada aqui, celular nao
    d = m.Conversa("w1", "5553@s.whatsapp.net", "D", "whatsapp")
    p._conversas = {x.id: x for x in (a, c, d)}
    p._conferir_arquivadas()
    assert (a.arquivada, c.arquivada, d.arquivada) == (True, False, False)
    # arquiva aqui: enquanto o celular nao mudar, continua arquivada
    d.arquivada = True
    c.arquivada = True
    p._conferir_arquivadas()
    assert d.arquivada and c.arquivada
    cel["5551@s.whatsapp.net"] = False       # desarquivou no celular
    p._conferir_arquivadas()
    assert a.arquivada is False
    banco.fechar()


def test_conversa_apagada_e_recriada_volta_com_o_silencio_do_celular(tmp_path):
    """Apagar a conversa no celular (ou limpar, em alguns aparelhos) a tira
    daqui; a proxima mensagem a recria sem silencio. A conferencia tem de ler
    o silencio do celular de novo, mesmo ele nao tendo mudado."""
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    cid = "5551@s.whatsapp.net"

    class Armazem:
        def get_chat_settings(self, alvo):
            return N.LocalChatSettings(Found=True, Pinned=True,
                                       MutedUntil=9_999_999_999)

    p.cliente = types.SimpleNamespace(
        chat_settings=Armazem(),
        get_lid_from_pn=lambda j: (_ for _ in ()).throw(RuntimeError("n")))
    p._conectada = True
    conv = m.Conversa("w1", cid, "A", "whatsapp")
    p._conversas = {cid: conv}
    p._conferir_arquivadas()
    assert conv.silenciada_ate == -1 and conv.fixada
    p._ao_apagar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=False))
    assert cid not in p._conversas
    # chegou mensagem nova: a conversa ja nasce com os ajustes do celular
    nova = p._conversa(cid, jid("5551"), "A", False, TS)
    assert nova.silenciada_ate == -1 and nova.fixada
    p._conferir_arquivadas()
    assert nova.silenciada_ate == -1 and nova.fixada
    banco.fechar()


def test_avisos_de_arquivar_e_trancar_do_celular(tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    c = m.Conversa("w1", "5551@s.whatsapp.net", "A", "whatsapp")
    p._conversas = {c.id: c}

    def aviso(**acao):
        return types.SimpleNamespace(JID=jid("5551"),
                                     Action=types.SimpleNamespace(**acao))
    p._ao_arquivar(None, aviso(archived=True))
    p._ao_trancar(None, aviso(locked=True))
    assert c.arquivada and c.trancada
    assert p._arquivada_vista[c.id] is True        # a conferencia nao desfaz
    p._ao_trancar(None, aviso(locked=False))
    assert not c.trancada
    p._ao_arquivar(None, types.SimpleNamespace(
        JID=jid("9999"), Action=types.SimpleNamespace(archived=True)))
    assert [x.arquivada for x in banco.conversas("w1")] == [True]
    banco.fechar()


def test_mensagem_nao_decifrada_deixa_marca_e_a_de_verdade_a_substitui(amb):
    info = N.MessageInfo(
        MessageSource=N.MessageSource(
            Chat=jid("123", "g.us"), IsGroup=True, Sender=jid("5552")),
        ID="G9", Pushname="Bia", Timestamp=TS)
    amb.f["UndecryptableMessage"](amb.c, N.UndecryptableMessage(
        Info=info, IsUnavailable=False,
        DecryptFailMode=N.UndecryptableMessage.DECRYPT_FAIL_SHOW))
    marca = esperar(amb.fila, ev.MensagemNova)
    assert marca.mensagem.tipo == m.AGUARDANDO and marca.silenciosa
    assert marca.mensagem.id == "G9"
    assert "ainda não recebida" in m.conteudo(marca.mensagem)
    # o pedido de novo ao remetente deu certo: a mensagem chega com o mesmo id
    amb.f["Message"](amb.c, evento(
        "G9", E.Message(conversation="oi do grupo"), chat="123", grupo=True,
        remetente="5552"))
    real = esperar(amb.fila, ev.MensagemNova)
    assert real.mensagem.id == "G9" and real.mensagem.texto == "oi do grupo"
    guardadas = amb.banco.mensagens("w1", "123@g.us")
    assert [(x.id, x.tipo) for x in guardadas] == [("G9", m.TEXTO)]


def test_mensagem_nao_decifrada_pede_o_reenvio_so_enquanto_aguarda(amb):
    pedidos = []
    amb.p.cliente.request_unavailable_message =         lambda chat, quem, id_: pedidos.append(id_)
    amb.p._conectada = True
    info = N.MessageInfo(
        MessageSource=N.MessageSource(
            Chat=jid("123", "g.us"), IsGroup=True, Sender=jid("5552")),
        ID="G10", Pushname="Bia", Timestamp=TS)
    amb.f["UndecryptableMessage"](amb.c, N.UndecryptableMessage(
        Info=info, IsUnavailable=False,
        DecryptFailMode=N.UndecryptableMessage.DECRYPT_FAIL_SHOW))
    esperar(amb.fila, ev.MensagemNova)
    cid = "123@g.us"
    amb.p._pedir_reenvio(info.MessageSource.Chat, info.MessageSource.Sender,
                         "G10", cid, 1)          # ainda aguardando: pede
    assert pedidos == ["G10"]
    amb.f["Message"](amb.c, evento(
        "G10", E.Message(conversation="oi"), chat="123", grupo=True,
        remetente="5552"))
    esperar(amb.fila, ev.MensagemNova)
    amb.p._pedir_reenvio(info.MessageSource.Chat, info.MessageSource.Sender,
                         "G10", cid, 1)          # ja chegou: nao pede
    assert pedidos == ["G10"]


def test_mensagem_nao_decifrada_que_o_whatsapp_manda_esconder_so_registra(amb):
    info = N.MessageInfo(
        MessageSource=N.MessageSource(
            Chat=jid("5551"), IsGroup=False, Sender=jid("5551")),
        ID="X1", Timestamp=TS)
    amb.f["UndecryptableMessage"](amb.c, N.UndecryptableMessage(
        Info=info, IsUnavailable=True,
        DecryptFailMode=N.UndecryptableMessage.DECRYPT_FAIL_HIDE))
    amb.f["Message"](amb.c, evento("X2", E.Message(conversation="e")))
    primeira = esperar(amb.fila, ev.MensagemNova)
    assert primeira.mensagem.id == "X2"       # a marca nao foi criada


def test_mensagem_apagada_no_celular_vira_evento(amb):
    amb.f["MessageDeleteForMe"](amb.c, N.MessageDeleteForMe(
        ChatJID=jid("123", "g.us"), IsFromMe=False, MessageID="G7",
        Timestamp=TS, FromFullSync=False))
    e = esperar(amb.fila, ev.MensagemApagadaNoCelular)
    assert (e.conversa_id, e.mensagem_id) == ("123@g.us", "G7")


def test_manter_o_que_foi_apagado_no_celular(amb, monkeypatch):
    monkeypatch.setitem(m.MANTER, "do_celular", True)
    cid = "5551@s.whatsapp.net"
    amb.p._conversas[cid] = m.Conversa("w1", cid, "Ana", "whatsapp")
    amb.p._ao_apagar_mensagem(None, N.MessageDeleteForMe(
        ChatJID=jid("5551"), IsFromMe=False, MessageID="G7", Timestamp=TS,
        FromFullSync=False))
    amb.p._ao_apagar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=False))
    assert cid in amb.p._conversas
    assert amb.fila.empty() or not any(
        isinstance(e, (ev.MensagemApagadaNoCelular,
                       ev.ConversaApagadaNoCelular))
        for e in list(amb.fila.queue))
    # desmarcada, a conversa sai
    monkeypatch.setitem(m.MANTER, "do_celular", False)
    amb.p._ao_apagar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=False))
    assert cid not in amb.p._conversas
    assert esperar(amb.fila, ev.ConversaApagadaNoCelular).conversa_id == cid


def test_arquivar_e_desarquivar_aqui_avisa_o_celular(amb):
    amb.f["Connected"](amb.c, N.Connected())
    assert amb.p.arquivar_conversa("5551@s.whatsapp.net", True)
    patch = amb.c.patches[-1]
    assert patch.Type == N.PatchInfo.REGULAR_LOW
    mut = patch.Mutations[0]
    assert list(mut.Index) == ["archive", "5551@s.whatsapp.net"]
    assert mut.Version == 3
    assert mut.Value.archiveChatAction.archived is True
    assert mut.Value.archiveChatAction.messageRange.lastMessageTimestamp > 0
    assert amb.p.arquivar_conversa("5551@s.whatsapp.net", False)
    assert amb.c.patches[-1].Mutations[0].Value.archiveChatAction.archived         is False


def test_apagar_mensagem_aqui_avisa_o_whatsapp(amb):
    amb.f["Connected"](amb.c, N.Connected())
    outra = m.Mensagem("w1", "123@g.us", "G7", remetente="5552@s.whatsapp.net",
                       data=TS)
    assert amb.p.apagar_mensagem(outra)             # so para mim
    mut = amb.c.patches[0].Mutations[0]
    assert list(mut.Index) == ["deleteMessageForMe", "123@g.us", "G7", "0",
                               "5552@s.whatsapp.net"]
    assert mut.Version == 3 and mut.Value.deleteMessageForMeAction.deleteMedia
    minha = m.Mensagem("w1", "5551@s.whatsapp.net", "M1", minha=True,
                       data=TS)
    assert amb.p.apagar_mensagem(minha, para_todos=True)      # para todos
    assert amb.c.revogadas == [("5551@s.whatsapp.net", "M1")]
    assert not amb.p.apagar_mensagem(outra, para_todos=True)  # so as minhas


def test_modelo_de_empresa_com_pdf_no_cabecalho_vira_documento():
    doc = E.DocumentMessage(fileName="proposta.pdf", fileLength=555,
                            mimetype="application/pdf", directPath="/d",
                            mediaKey=b"k" * 32)
    h = E.TemplateMessage.HydratedFourRowTemplate(
        documentMessage=doc, hydratedContentText="Segue o contrato")
    interna = E.Message(templateMessage=E.TemplateMessage(
        hydratedTemplate=h))
    tipo, texto, _, arquivo, tam = wa.conteudo_de(interna)
    assert (tipo, arquivo, tam) == (m.DOCUMENTO, "proposta.pdf", 555)
    assert "Segue o contrato" in texto
    ficha = wa.ficha_de(interna)
    assert E.Message.FromString(ficha).documentMessage.fileName == \
        "proposta.pdf"
    assert wa.mime_da_ficha(ficha) == "application/pdf"
    # sem anexo no cabecalho continua sendo so texto
    so_texto = E.Message(templateMessage=E.TemplateMessage(
        hydratedTemplate=E.TemplateMessage.HydratedFourRowTemplate(
            hydratedContentText="Oi")))
    assert wa.conteudo_de(so_texto)[0] == m.TEXTO
    assert wa.ficha_de(so_texto) is None


def test_tipos_novos_ganham_texto_e_o_de_edicao_nao_vira_mensagem():
    video = E.VideoMessage(seconds=7, fileLength=1234, caption="")
    tipo, texto, seg, _, tam = wa.conteudo_de(E.Message(ptvMessage=video))
    assert (tipo, seg, tam) == (m.VIDEO, 7, 1234)
    ficha = wa.ficha_de(E.Message(ptvMessage=E.VideoMessage(
        mimetype="video/mp4", directPath="/d", fileLength=9)))
    assert E.Message.FromString(ficha).HasField("videoMessage")
    assert wa.mime_da_ficha(ficha) == "video/mp4"

    contatos = E.ContactsArrayMessage(contacts=[
        E.ContactMessage(displayName="Ana"),
        E.ContactMessage(displayName="Bia")])
    assert wa.conteudo_de(E.Message(contactsArrayMessage=contatos))[1] == \
        "2 contatos: Ana, Bia"

    evento_ = E.EventMessage(name="Aniversário", startTime=TS,
                             location=E.LocationMessage(name="Salão"),
                             description="Levar bolo")
    texto = wa.conteudo_de(E.Message(eventMessage=evento_))[1]
    assert texto.startswith("evento: Aniversário, início ")
    assert "local: Salão" in texto and texto.endswith("\nLevar bolo")

    produto = E.ProductMessage(product=E.ProductMessage.ProductSnapshot(
        title="Cadeira", currencyCode="BRL", priceAmount1000=129900))
    assert wa.conteudo_de(E.Message(productMessage=produto))[1] == \
        "produto: Cadeira, BRL 129.90"

    # edicao de evento ou enquete (cifrada): so controle, nao e mensagem
    assert wa.conteudo_de(E.Message(
        secretEncryptedMessage=E.SecretEncryptedMessage())) is None
    # resposta cifrada a convite de evento (vou / nao vou): so controle
    assert wa.conteudo_de(E.Message(
        encEventResponseMessage=E.EncEventResponseMessage())) is None


def test_contato_salvo_no_aurora_social_vai_ao_whatsapp_sem_tocar_a_agenda(amb):
    amb.f["Connected"](amb.c, N.Connected())
    assert amb.p.salvar_contato("5551988887777@s.whatsapp.net", "Ana Maria")
    patch = amb.c.patches[-1]
    assert patch.Type == N.PatchInfo.CRITICAL_UNBLOCK_LOW
    mut = patch.Mutations[0]
    assert list(mut.Index) == ["contact", "5551988887777@s.whatsapp.net"]
    assert mut.Version == 2
    acao = mut.Value.contactAction
    assert acao.fullName == "Ana Maria" and acao.firstName == "Ana"
    assert acao.saveOnPrimaryAddressbook is False          # so no WhatsApp
    assert acao.pnJID == "5551988887777@s.whatsapp.net"
    # grupos e nome vazio nao sao contatos
    assert not amb.p.salvar_contato("123@g.us", "Grupo")
    assert not amb.p.salvar_contato("5551988887777@s.whatsapp.net", "  ")


def test_pessoa_da_mensagem_de_grupo_vira_telefone_e_renomeia_o_autor(amb):
    amb.f["Connected"](amb.c, N.Connected())
    x = m.Mensagem("w1", "123@g.us", "G1", autor="Bia", data=TS,
                   remetente="5552@s.whatsapp.net")
    id_, tel, ids = amb.p.pessoa_da_mensagem(x)
    assert (id_, tel) == ("5552@s.whatsapp.net", "+5552")
    assert "5552@s.whatsapp.net" in ids
    assert amb.p.pessoa_da_mensagem(
        m.Mensagem("w1", "123@g.us", "G2", minha=True)) is None
    amb.banco.salvar_mensagens([x])
    assert amb.banco.renomear_autor("w1", ids, "Beatriz") == 1
    assert amb.banco.mensagem("w1", "123@g.us", "G1").autor == "Beatriz"


def test_favoritar_vai_ao_whatsapp_e_vem_do_celular(amb):
    from neonize.proto.waSyncAction import WAWebProtobufSyncAction_pb2 as SA
    amb.f["Connected"](amb.c, N.Connected())
    x = m.Mensagem("w1", "123@g.us", "G1", remetente="5552@s.whatsapp.net",
                   data=TS)
    assert amb.p.favoritar_mensagem(x, True)
    mut = amb.c.patches[-1].Mutations[0]
    assert list(mut.Index) == ["star", "123@g.us", "G1", "0",
                               "5552@s.whatsapp.net"]
    assert mut.Version == 2 and mut.Value.starAction.starred
    # do celular: a mensagem guardada ganha a marca
    amb.banco.salvar_mensagens([x])
    amb.f["MessageStar"](amb.c, N.MessageStar(
        ChatJID=jid("123", "g.us"), IsFromMe=False, MessageID="G1",
        Timestamp=TS, FromFullSync=False,
        Action=SA.StarAction(starred=True)))
    e = esperar(amb.fila, ev.MensagemAtualizada)
    assert e.motivo == "favorita" and m.extras_de(e.mensagem)["favorita"]


def test_colecao_fora_de_sincronia_e_recuperada_e_o_envio_repete(amb):
    c = amb.c
    c.sincronias, c.recuperacoes = [], []
    estado = {"regular_high": "estragada"}      # estragada, recuperada

    def fetch_app_state(nome, full_sync=False):
        c.sincronias.append((nome, full_sync))
        if estado.get(nome) == "estragada" and not c.recuperacoes:
            raise RuntimeError("failed to verify patch v59: mismatching LTHash")
        if estado.get(nome) == "estragada":
            estado[nome] = "recuperada"     # o celular respondeu
    c.fetch_app_state = fetch_app_state
    c.request_app_state_recovery = lambda nome: c.recuperacoes.append(nome)
    amb.p.PASSO_DA_RECUPERACAO = 0.01      # sem esperar de verdade
    amb.f["Connected"](amb.c, N.Connected())
    for _ in range(100):
        if estado["regular_high"] == "recuperada":
            break
        threading.Event().wait(0.05)
    assert ("regular_high", False) in c.sincronias
    assert ("regular_high", True) in c.sincronias          # baixou de novo
    assert c.recuperacoes == ["regular_high"]              # e pediu ao celular
    assert estado["regular_high"] == "recuperada"
    assert ("regular_low", True) not in c.sincronias       # as boas ficam

    # um envio recusado por conflito: repara a colecao e tenta mais uma vez
    tentativas = []

    def send_app_state(patch):
        tentativas.append(1)
        if len(tentativas) == 1:
            raise RuntimeError('409 conflict ... mismatching LTHash')
    c.send_app_state = send_app_state
    x = m.Mensagem("w1", "5551@s.whatsapp.net", "M1", data=TS)
    assert amb.p.favoritar_mensagem(x, True)
    assert len(tentativas) == 2


def _apagavel(id_="M1"):
    return m.Mensagem("w1", "5551@s.whatsapp.net", id_, data=TS)


def test_avisos_de_estado_saem_um_por_vez(amb):
    amb.p._conectada = True
    dentro, maximo = [0], [0]

    def send_app_state(patch):
        dentro[0] += 1
        maximo[0] = max(maximo[0], dentro[0])
        threading.Event().wait(0.02)
        dentro[0] -= 1
    amb.c.send_app_state = send_app_state
    tarefas = [threading.Thread(target=amb.p.apagar_mensagem,
                                args=(_apagavel("M%d" % i),))
               for i in range(5)]
    for t in tarefas:
        t.start()
    for t in tarefas:
        t.join()
    assert maximo[0] == 1


def test_apagar_com_estado_fora_fica_pendente_e_sai_quando_voltar(amb):
    c, p = amb.c, amb.p
    p._conectada = True
    p.ESPERA_DA_RECUPERACAO = 0
    enviados, voltou, pedidos = [], [False], []

    def send_app_state(patch):
        if not voltou[0]:
            raise RuntimeError("409 conflict")
        enviados.append(patch.Mutations[0].Index[2])

    def fetch_app_state(nome, full_sync=False):
        if not voltou[0]:
            raise RuntimeError("failed to verify patch: mismatching LTHash")
    c.send_app_state, c.fetch_app_state = send_app_state, fetch_app_state
    c.request_app_state_recovery = pedidos.append
    p._tentar_de_novo = lambda nome: None
    assert p.apagar_mensagem(_apagavel("M1")) == wa.APAGAR_PENDENTE
    # a segunda nem tenta enviar, para nao acumular pedidos
    assert p.apagar_mensagem(_apagavel("M2")) == wa.APAGAR_PENDENTE
    assert [x[1] for x in amb.banco.apagar_pendentes("w1")] == ["M1", "M2"]
    for _ in range(100):
        if pedidos and not p._recuperando:
            break
        threading.Event().wait(0.02)
    assert len(pedidos) == 1

    voltou[0] = True
    p._reparar_colecao("regular_high", forcar=False)
    for _ in range(100):
        if not amb.banco.apagar_pendentes("w1"):
            break
        threading.Event().wait(0.02)
    assert enviados == ["M1", "M2"]
    assert "regular_high" not in p._colecoes_fora
    avisos = []
    while True:
        avisos.append(esperar(amb.fila, ev.Aviso).texto)
        if "apagadas no celular" in avisos[-1]:
            break
    assert "Mensagens apagadas no celular: 2" in avisos[-1]


def test_limpar_conversa_no_celular_manda_clear_chat(amb):
    amb.p._conectada = True
    enviados = []
    amb.c.send_app_state = enviados.append
    assert amb.p.limpar_conversa("5551@s.whatsapp.net",
                                 _apagavel("U1")) is True
    mutacao = enviados[0].Mutations[0]
    assert list(mutacao.Index) == ["clearChat", "5551@s.whatsapp.net", "1", "0"]
    assert mutacao.Version == 6
    assert mutacao.Value.clearChatAction.messageRange.messages[0].key.ID == "U1"
    assert amb.p.apagar_conversa("5551@s.whatsapp.net") is True
    assert list(enviados[1].Mutations[0].Index)[0] == "deleteChat"


def test_varias_mensagens_saem_aos_poucos_e_uma_rodada_so(amb):
    amb.p._conectada = True
    amb.p.PAUSA_ENTRE_EXCLUSOES = 0
    enviados = []
    amb.c.send_app_state = lambda p: enviados.append(p.Mutations[0].Index[2])
    itens = [("5551@s.whatsapp.net", "L%d" % i, False, TS + i, "")
             for i in range(3)]
    assert amb.p.apagar_varias_mensagens(itens) == 3
    assert "3" in esperar(amb.fila, ev.Aviso).texto
    assert enviados == ["L0", "L1", "L2"]
    assert amb.banco.apagar_pendentes("w1") == []


def test_falha_comum_ao_apagar_nao_fica_pendente(amb):
    amb.p._conectada = True

    def send_app_state(patch):
        raise RuntimeError("sem rede")
    amb.c.send_app_state = send_app_state
    assert amb.p.apagar_mensagem(_apagavel()) is False
    assert amb.banco.apagar_pendentes("w1") == []


def test_envelopes_novos_do_whatsapp_sao_abertos():
    for envelope in ("groupMentionedMessage", "spoilerMessage",
                     "questionMessage"):
        msg = E.Message(**{envelope: E.FutureProofMessage(
            message=E.Message(conversation="oi @todos"))})
        assert wa.conteudo_de(wa.desembrulhar(msg))[1] == "oi @todos", envelope


def test_campos_brutos_acha_campo_que_o_proto_nao_conhece():
    # simula um campo novo da Meta (numero 2, ainda sem nome no nosso
    # .proto) dentro de um FutureProofMessage, para confirmar que a leitura
    # bruta (wire format) acha mesmo o que ListFields()/HasField nao veem
    inner = E.Message(conversation="oi").SerializeToString()

    def tag(numero, wire):
        return bytes([(numero << 3) | wire])
    bruto = tag(1, 2) + bytes([len(inner)]) + inner
    bruto += tag(2, 0) + bytes([42])           # campo desconhecido (varint)
    f = E.FutureProofMessage.FromString(bruto)
    assert wa.campos(f) == ["message"]         # so o que o proto conhece
    achados = wa.campos_brutos(f)
    assert (2, 0, 42) in achados               # mas o bruto acha o resto


def test_figurinha_com_audio_embutido_e_reconhecida(amb):
    # 25/11: audioStickerMessage e um envelope (FutureProofMessage) com uma
    # Message contendo stickerMessage, que por sua vez tem um AudioMessage
    # embutido (stickerMessage.audioMessage)
    figurinha = E.StickerMessage(fileLength=5000, audioMessage=E.AudioMessage(
        seconds=3, mediaKey=b"k", URL="https://x"))
    msg = E.Message(audioStickerMessage=E.FutureProofMessage(
        message=E.Message(stickerMessage=figurinha)))
    aberta = wa.desembrulhar(msg)
    assert aberta.HasField("stickerMessage")
    tipo, texto, segundos, nome, tamanho = wa.conteudo_de(aberta)
    assert tipo == m.FIGURINHA and segundos == 3 and tamanho == 5000


def test_figurinha_comum_sem_audio_continua_sem_duracao(amb):
    figurinha = E.StickerMessage(fileLength=2000)
    msg = E.Message(stickerMessage=figurinha)
    tipo, texto, segundos, nome, tamanho = wa.conteudo_de(msg)
    assert tipo == m.FIGURINHA and segundos == 0


def test_mensagem_minha_para_quem_nao_esta_nos_contatos_nao_poe_meu_nome(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("M1", E.Message(conversation="oi"),
                                   chat="5511912617423", de_mim=True,
                                   pushname="Meu Nome"))
    conv = esperar(amb.fila, ev.MensagemNova).conversa
    assert conv.nome != "Meu Nome"
    assert conv.nome.startswith("+")


def test_aviso_de_conversa_lida_no_celular_zera_as_nao_lidas(tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    c = m.Conversa("w1", "5551@s.whatsapp.net", "A", "whatsapp",
                   nao_lidas=3, data=TS)
    banco.salvar_conversas([c])
    p._conversas = {c.id: c}

    def aviso(lida, ate=None):

        class Faixa:
            lastMessageTimestamp = ate or 0

        class Acao:
            read = lida

            @staticmethod
            def HasField(nome):
                return ate is not None
            messageRange = Faixa
        return types.SimpleNamespace(JID=jid("5551"), Action=Acao)
    p._ao_marcar_lida(None, aviso(False))                 # marcada como nao lida
    assert c.nao_lidas == 3
    p._ao_marcar_lida(None, aviso(True, TS - 600))        # ha mensagem mais nova
    assert c.nao_lidas == 3
    p._ao_marcar_lida(None, aviso(True, TS))
    assert c.nao_lidas == 0
    assert banco.conversas("w1")[0].nao_lidas == 0
    banco.fechar()


def test_cartao_de_contato_mostra_o_telefone_e_vira_pessoa_da_mensagem():
    vcard = ("BEGIN:VCARD\nVERSION:3.0\nFN:Ana Souza\n"
             "TEL;type=CELL;waid=5551999998888:+55 51 99999-8888\nEND:VCARD")
    um = E.Message(contactMessage=E.ContactMessage(
        displayName="Ana Souza", vcard=vcard))
    assert wa.conteudo_de(um)[1] == "contato: Ana Souza, +5551999998888"
    assert wa.contatos_da_mensagem(um) == [{
        "nome": "Ana Souza", "telefone": "+5551999998888",
        "id": "5551999998888@s.whatsapp.net"}]
    msg, _ = wa.converter(evento("C1", um), "w1", "c")
    assert m.extras_de(msg)["mencoes"][0]["id"] == \
        "5551999998888@s.whatsapp.net"
    varios = E.Message(contactsArrayMessage=E.ContactsArrayMessage(contacts=[
        E.ContactMessage(displayName="Ana", vcard=vcard),
        E.ContactMessage(displayName="Bia")]))
    texto = wa.conteudo_de(varios)[1]
    assert texto == "2 contatos: Ana, +5551999998888; Bia"
    assert [p["nome"] for p in wa.contatos_da_mensagem(varios)] == [
        "Ana", "Bia"]
    sem_waid = E.Message(contactMessage=E.ContactMessage(
        displayName="Cao", vcard="BEGIN:VCARD\nTEL:11 2222-3333\nEND:VCARD"))
    assert wa.contatos_da_mensagem(sem_waid) == [
        {"nome": "Cao", "telefone": "11 2222-3333", "id": ""}]


def test_resposta_em_particular_a_mensagem_de_grupo_diz_de_qual_grupo(
        tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    banco.salvar_mensagens([m.Mensagem(
        "w1", "123@g.us", "G1", autor="Bia", texto="oi pessoal",
        remetente="5551999990000@s.whatsapp.net")])
    msg = p._mensagem_de_texto("5551999990000@s.whatsapp.net", "falo aqui",
                               "G1")
    ctx = msg.extendedTextMessage.contextInfo
    assert ctx.stanzaID == "G1" and ctx.remoteJID == "123@g.us"
    assert ctx.quotedMessage.conversation == "oi pessoal"
    assert ctx.participant == "5551999990000@s.whatsapp.net"
    # resposta normal, na mesma conversa: sem remoteJID
    banco.salvar_mensagens([m.Mensagem(
        "w1", "5551999990000@s.whatsapp.net", "P1", texto="e ai",
        remetente="5551999990000@s.whatsapp.net")])
    normal = p._mensagem_de_texto("5551999990000@s.whatsapp.net", "ok", "P1")
    assert not normal.extendedTextMessage.contextInfo.remoteJID
    banco.fechar()


def test_grupo_so_de_admins_vira_somente_leitura_para_quem_nao_e_admin(
        tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    c = m.Conversa("w1", "123@g.us", "Aviso", "whatsapp", "grupo")
    banco.salvar_conversas([c])
    p._conversas = {c.id: c}
    p._conectada = True

    def info(anuncio, admin):
        return N.GroupInfo(
            GroupAnnounce=N.GroupAnnounce(IsAnnounce=anuncio),
            Participants=[
                N.GroupParticipant(JID=jid("5551999990000"), IsAdmin=admin),
                N.GroupParticipant(JID=jid("5551888880000"), IsAdmin=True)])
    dados = {"info": info(True, False)}
    p.cliente = types.SimpleNamespace(
        get_group_info=lambda j_: dados["info"],
        get_me=lambda: types.SimpleNamespace(
            JID=jid("5551999990000"), LID=jid("")))
    p._conferir_escrita(c.id, True)
    assert c.somente_leitura and banco.conversas("w1")[0].somente_leitura
    dados["info"] = info(True, True)                 # virei admin
    p._conferir_escrita(c.id, True)
    assert not c.somente_leitura
    dados["info"] = info(False, False)               # todos podem escrever
    p._conferir_escrita(c.id, True)
    assert not c.somente_leitura

    def sai(j_):
        raise RuntimeError("403 forbidden")
    p.cliente.get_group_info = sai                   # nao participo mais
    p._conferir_escrita(c.id, True)
    assert c.somente_leitura
    banco.fechar()


def test_grupo_de_comunidade_sem_minha_conta_na_lista_continua_com_escrita(
        tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    c = m.Conversa("w1", "123@g.us", "Irmao", "whatsapp", "grupo")
    p.adotar_conversa(c)                  # criada pela tela, sem mensagens
    assert p._conversas["123@g.us"] is c
    p._conectada = True

    def info(eu_incluso):
        gente = [N.GroupParticipant(JID=jid("5551888880000"), IsAdmin=True)]
        if eu_incluso:
            gente.append(N.GroupParticipant(JID=jid("5551999990000")))
        return N.GroupInfo(
            GroupLinkedParent=N.GroupLinkedParent(
                LinkedParentJID=jid("999")),
            Participants=gente)
    dados = {"info": info(False)}
    p.cliente = types.SimpleNamespace(
        get_group_info=lambda j_: dados["info"],
        get_me=lambda: types.SimpleNamespace(
            JID=jid("5551999990000"), LID=jid("")))
    # a conta nao aparece na lista (pode vir incompleta ou so com LID):
    # nao e prova de que nao participo, entao a escrita continua liberada
    p._conferir_escrita(c.id, True)
    assert not c.somente_leitura
    dados["info"] = info(True)
    p._conferir_escrita(c.id, True)
    assert not c.somente_leitura
    banco.fechar()


def test_canal_novo_comeca_somente_leitura_e_libera_se_eu_administro(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.c.get_newsletter_info = lambda j: N.NewsletterMetadata(
        ThreadMeta=N.NewsletterThreadMetadata(
            Name=N.NewsletterText(Text="Meu Canal")),
        ViewerMeta=N.NewsletterViewerMetadata(Role=4))      # dono
    conv = _receber(amb, "C2", "120363000000000002", "newsletter")
    assert conv.tipo == "canal"
    for _ in range(50):
        if not conv.somente_leitura:
            break
        threading.Event().wait(0.02)
    assert not amb.p._conversas["120363000000000002@newsletter"]\
        .somente_leitura


def test_canal_que_eu_so_sigo_fica_somente_leitura(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    conv = _receber(amb, "C3", "120363000000000003", "newsletter")
    assert conv.somente_leitura
    threading.Event().wait(0.05)
    assert amb.p._conversas["120363000000000003@newsletter"].somente_leitura


def test_editar_mensagem_manda_a_edicao_e_atualiza_o_texto(tmp_path):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    cid = "5551@s.whatsapp.net"
    x = m.Mensagem("w1", cid, "E1", minha=True, texto="oi", data=TS)
    banco.salvar_mensagens([x])
    enviados = []
    p.cliente = types.SimpleNamespace(
        edit_message=lambda chat, id_, nova: enviados.append(
            (id_, nova.conversation)))
    p._conectada = True
    publicados = []
    p.barramento = types.SimpleNamespace(
        publicar=lambda e: publicados.append(e))
    p._editar(x, "oi, tudo bem?")
    assert enviados == [("E1", "oi, tudo bem?")]
    guardada = banco.mensagem("w1", cid, "E1")
    assert guardada.texto == "oi, tudo bem?"
    assert m.extras_de(guardada)["editada"]
    assert publicados[-1].motivo == "editada"
    p.cliente = types.SimpleNamespace(
        edit_message=lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
    p._editar(x, "outra")
    assert isinstance(publicados[-1], ev.Aviso)
    assert banco.mensagem("w1", cid, "E1").texto == "oi, tudo bem?"
    banco.fechar()


def _provedor_com_cliente(tmp_path, cliente):
    b = ev.Barramento()
    banco = Banco(str(tmp_path / "s.db"))
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    p.cliente = cliente
    p._conectada = True
    return p, banco


def _grupo_info(nome="Turma"):
    return N.GroupInfo(
        JID=jid("123", "g.us"), GroupName=N.GroupName(Name=nome),
        GroupTopic=N.GroupTopic(Topic="Aviso", TopicID="T1"),
        GroupAnnounce=N.GroupAnnounce(IsAnnounce=True),
        GroupCreated=TS,
        Participants=[
            N.GroupParticipant(JID=jid("5551999990000"), IsAdmin=True),
            N.GroupParticipant(JID=jid("5551888880000"),
                               DisplayName="Bia"),
            N.GroupParticipant(JID=jid("77", "lid"),
                               PhoneNumber=jid("5551777770000"),
                               IsSuperAdmin=True, IsAdmin=True)])


def test_detalhes_do_grupo_lista_participantes_e_diz_se_sou_admin(tmp_path):
    cliente = types.SimpleNamespace(
        get_group_info=lambda j_: _grupo_info(),
        get_me=lambda: types.SimpleNamespace(
            JID=jid("5551999990000"), LID=jid("")),
        contact=types.SimpleNamespace(
            get_contact=lambda j_: types.SimpleNamespace(
                FullName="", FirstName="", PushName="", BusinessName="")))
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    d = p.detalhes_do_grupo("123@g.us")
    assert d["nome"] == "Turma" and d["descricao"] == "Aviso"
    assert d["anuncio"] and d["sou_admin"] and not d["comunidade"]
    nomes = [x["id"] for x in d["participantes"]]
    assert nomes[0] == "5551777770000@s.whatsapp.net"      # dono primeiro
    assert [x["admin"] for x in d["participantes"]] == [True, True, False]
    assert sum(1 for x in d["participantes"] if x["eu"]) == 1
    assert p.detalhes_do_grupo("5551@s.whatsapp.net") is None
    banco.fechar()


def test_subgrupos_incluem_o_grupo_de_avisos_que_o_servidor_nao_lista(tmp_path):
    pai = jid("999", "g.us")
    irmao = N.GroupInfo(JID=jid("222", "g.us"),
                        GroupName=N.GroupName(Name="Entradas"),
                        GroupLinkedParent=N.GroupLinkedParent(
                            LinkedParentJID=pai))
    avisos = N.GroupInfo(JID=jid("111", "g.us"),
                         GroupName=N.GroupName(Name="Avisos"),
                         GroupLinkedParent=N.GroupLinkedParent(
                             LinkedParentJID=pai))
    minha = _grupo_info()
    minha.JID.CopyFrom(jid("333", "g.us"))
    minha.GroupLinkedParent.LinkedParentJID.CopyFrom(pai)
    cliente = types.SimpleNamespace(
        get_group_info=lambda j_: minha,
        get_sub_groups=lambda c: [types.SimpleNamespace(
            JID=irmao.JID, GroupName=irmao.GroupName)],
        get_joined_groups=lambda: [minha, irmao, avisos],
        get_me=lambda: types.SimpleNamespace(
            JID=jid("5551999990000"), LID=jid("")),
        contact=types.SimpleNamespace(
            get_contact=lambda j_: types.SimpleNamespace(
                FullName="", FirstName="", PushName="", BusinessName="")))
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    d = p.detalhes_do_grupo("333@g.us")
    assert dict(d["subgrupos"]) == {"222@g.us": "Entradas",
                                    "111@g.us": "Avisos"}
    assert d["subgrupos_fora"] == []
    banco.fechar()


def test_grupo_de_avisos_da_comunidade_se_chama_avisos_com_a_comunidade():
    pai = jid("999", "g.us")
    avisos = N.GroupInfo(JID=jid("111", "g.us"),
                         GroupName=N.GroupName(Name="BETCLUB"),
                         GroupLinkedParent=N.GroupLinkedParent(
                             LinkedParentJID=pai),
                         GroupIsDefaultSub=N.GroupIsDefaultSub(
                             IsDefaultSubGroup=True))
    assert wa.nome_do_grupo(avisos) == "Avisos - BETCLUB"
    comum = N.GroupInfo(JID=jid("222", "g.us"),
                        GroupName=N.GroupName(Name="Entradas"),
                        GroupLinkedParent=N.GroupLinkedParent(
                            LinkedParentJID=pai))
    assert wa.nome_do_grupo(comum) == "Entradas"


def test_grupos_em_comum_acha_pelo_telefone_ou_pelo_lid(tmp_path):
    outro = _grupo_info("Outro")
    outro.JID.CopyFrom(jid("456", "g.us"))
    cliente = types.SimpleNamespace(
        get_joined_groups=lambda: [_grupo_info(), outro,
                                   N.GroupInfo(GroupName=N.GroupName(
                                       Name="Sem ela"))])
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    achados = p.grupos_em_comum("5551888880000@s.whatsapp.net")
    assert [g[1] for g in achados] == ["Outro", "Turma"]
    assert p.grupos_em_comum("5559@s.whatsapp.net") == []
    banco.fechar()


def test_administrar_grupo_chama_o_whatsapp_e_traduz_a_resposta(tmp_path):
    chamadas = []
    cliente = types.SimpleNamespace(
        set_group_name=lambda j_, nome: chamadas.append(("nome", nome)),
        set_group_announce=lambda j_, v: chamadas.append(("anuncio", v)),
        get_group_info=lambda j_: _grupo_info(),
        set_group_topic=lambda j_, ant, novo, t: chamadas.append(
            ("topico", ant, t)),
        update_group_participants=lambda j_, lista, acao: chamadas.append(
            (acao.value, lista[0].User)) or [],
        get_group_invite_link=lambda j_, revogar: "https://chat/x")
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    cid = "123@g.us"
    assert p.administrar_grupo(cid, "nome", "Novo")[0]
    assert p.administrar_grupo(cid, "descricao", "Texto")[0]
    assert p.administrar_grupo(cid, "anuncio", True)[0]
    assert p.administrar_grupo(cid, "adicionar", "+55 51 99999-1111")[0]
    assert p.administrar_grupo(cid, "promover",
                               "5551888880000@s.whatsapp.net")[0]
    assert p.administrar_grupo(cid, "link") == (True, "https://chat/x")
    ok, texto = p.administrar_grupo(cid, "adicionar", "12")
    assert not ok and "número" in texto
    assert chamadas[0] == ("nome", "Novo")
    assert chamadas[1][:2] == ("topico", "T1")
    assert ("add", "5551999991111") in chamadas
    assert ("promote", "5551888880000") in chamadas

    def recusa(*a):
        raise RuntimeError("403")
    cliente.set_group_name = recusa
    ok, texto = p.administrar_grupo(cid, "nome", "X")
    assert not ok and "RuntimeError" in texto
    banco.fechar()


def test_detalhes_do_canal(tmp_path):
    meta = N.NewsletterThreadMetadata(
        Name=N.NewsletterText(Text="Canal"),
        Description=N.NewsletterText(Text="Sobre"), SubscriberCount=1234,
        VerificationState=1, InviteCode="abc")
    info = N.NewsletterMetadata(
        ThreadMeta=meta, ViewerMeta=N.NewsletterViewerMetadata(Mute=1, Role=3))
    p, banco = _provedor_com_cliente(tmp_path, types.SimpleNamespace(
        get_newsletter_info=lambda j_: info))
    d = p.detalhes_do_canal("999@newsletter")
    assert (d["nome"], d["seguidores"], d["verificado"], d["silenciado"],
            d["papel"], d["sou_admin"]) == ("Canal", 1234, True, True,
                                             "administrador", True)
    assert d["link"] == "https://whatsapp.com/channel/abc"
    banco.fechar()


def test_convite_de_grupo_e_link_viram_botao_de_entrar():
    convite = E.Message(groupInviteMessage=E.GroupInviteMessage(
        groupJID="123@g.us", inviteCode="ABCDEFGHIJKLMNOPQRST",
        inviteExpiration=1790000000, groupName="Turma"))
    msg, _ = wa.converter(evento("I1", convite), "w1", "c")
    acoes = m.extras_de(msg)["acoes"]
    assert [a["tipo"] for a in acoes] == ["entrar"]
    assert acoes[0]["rotulo"] == "Entrar no grupo Turma"
    assert acoes[0]["codigo"] == "ABCDEFGHIJKLMNOPQRST"
    assert acoes[0]["expira"] == 1790000000 and acoes[0]["grupo"] == "123@g.us"
    link = E.Message(conversation="entra aqui "
                     "https://chat.whatsapp.com/KLMNOPQRSTABCDEFGHIJ valeu")
    msg, _ = wa.converter(evento("I2", link), "w1", "c")
    acoes = m.extras_de(msg)["acoes"]
    assert len(acoes) == 1 and acoes[0]["codigo"] == "KLMNOPQRSTABCDEFGHIJ"
    assert "link" in acoes[0]["rotulo"]
    # o mesmo codigo no convite e no texto nao vira dois botoes
    dobro = E.Message(extendedTextMessage=E.ExtendedTextMessage(
        text="https://chat.whatsapp.com/ABCDEFGHIJKLMNOPQRST"))
    assert len(wa.entradas_de_grupo(dobro, "https://chat.whatsapp.com/"
                                    "ABCDEFGHIJKLMNOPQRST")) == 1


def test_entrar_no_grupo_pelo_convite_ou_pelo_link(tmp_path):
    chamadas = []
    cliente = types.SimpleNamespace(
        join_group_with_invite=lambda g, q, c, e: chamadas.append(
            ("convite", g.User, q.User, c, e)),
        join_group_with_link=lambda c: chamadas.append(("link", c)),
        get_group_info_from_invite=lambda g, q, c, e: _grupo_info("Turma"),
        get_group_info_from_link=lambda c: _grupo_info("Do link"),
        get_me=lambda: types.SimpleNamespace(JID=jid("1"), LID=jid("")))
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    msg = m.Mensagem("w1", "5551@s.whatsapp.net", "I1",
                     remetente="5551@s.whatsapp.net")
    por_convite = {"tipo": "entrar", "codigo": "ABC", "grupo": "123@g.us",
                   "expira": 17}
    por_link = {"tipo": "entrar", "codigo": "XYZ"}
    assert p.previa_do_convite(msg, por_convite)["nome"] == "Turma"
    assert p.previa_do_convite(msg, por_link)["nome"] == "Do link"
    assert p.previa_do_convite(msg, por_link)["membros"] == 3
    assert p.entrar_no_grupo(msg, por_convite) == (True, "Você entrou no grupo.")
    assert p.entrar_no_grupo(msg, por_link)[0]
    assert chamadas == [("convite", "123", "5551", "ABC", 17),
                        ("link", "XYZ")]

    def recusa(*a):
        raise RuntimeError("gone")
    cliente.join_group_with_link = recusa
    cliente.get_group_info_from_link = recusa
    ok, texto = p.entrar_no_grupo(msg, por_link)
    assert not ok and "convite" in texto
    assert "erro" in p.previa_do_convite(msg, por_link)
    banco.fechar()


def test_link_de_canal_vira_botao_e_segue_o_canal(tmp_path):
    link = E.Message(conversation="veja https://whatsapp.com/channel/"
                     "0029VaAbCdEfGhIj e https://chat.whatsapp.com/"
                     "KLMNOPQRSTABCDEFGHIJ")
    msg, _ = wa.converter(evento("C1", link), "w1", "c")
    acoes = m.extras_de(msg)["acoes"]
    assert [a.get("modo") for a in acoes] == [None, "canal"]
    assert acoes[1]["codigo"] == "0029VaAbCdEfGhIj"
    seguidos = []
    meta = N.NewsletterThreadMetadata(
        Name=N.NewsletterText(Text="Notícias"), SubscriberCount=50,
        Description=N.NewsletterText(Text="Sobre"))
    info = N.NewsletterMetadata(
        ID=jid("999", "newsletter"), ThreadMeta=meta,
        ViewerMeta=N.NewsletterViewerMetadata(Role=2))
    p, banco = _provedor_com_cliente(tmp_path, types.SimpleNamespace(
        get_newsletter_info_with_invite=lambda c: info,
        follow_newsletter=lambda j_: seguidos.append(j_.User)))
    previa = p.previa_do_convite(None, acoes[1])
    assert (previa["nome"], previa["tipo"], previa["membros"],
            previa["ja_participa"]) == ("Notícias", "canal", 50, False)
    assert p.entrar_no_grupo(None, acoes[1]) == (
        True, "Você agora segue o canal.")
    assert seguidos == ["999"]
    info.ViewerMeta.Role = 1
    assert p.previa_do_convite(None, acoes[1])["ja_participa"]
    banco.fechar()


def test_falha_de_pareamento_no_registro_do_whatsmeow_vira_evento(amb):
    registro = logging.getLogger("whatsmeow.Client")
    # outros testes podem deixar lixo na lista de ouvintes
    registro.handlers = [h for h in registro.handlers if h is not None]
    registro.error("Failed to handle code pair notification: x")   # fora
    assert not any(isinstance(x, ev.PareamentoFalhou)
                   for x in list(amb.fila.queue))
    amb.c.event.funcao_qr(amb.c, b"2@abc,def")        # pareando
    esperar(amb.fila, ev.QrPareamento)
    registro.error("Failed to handle code pair notification: x")
    assert esperar(amb.fila, ev.PareamentoFalhou).metodo == "codigo"
    registro.error("Failed to pair device: invalid device identity HMAC")
    assert esperar(amb.fila, ev.PareamentoFalhou).metodo == "qr"
    registro.error("outro erro qualquer")
    amb.f["Connected"](amb.c, N.Connected())          # pareou: ouvinte quieto
    esperar(amb.fila, ev.ContaPronta)
    registro.error("Failed to pair device: tarde")
    assert amb.fila.empty() or not any(
        isinstance(x, ev.PareamentoFalhou) for x in list(amb.fila.queue))


def test_presenca_online_visto_e_digitando(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    p = amb.p
    # abrir a conversa deixa a conta disponivel e assina a pessoa
    p.observar_presenca("5551988887777@s.whatsapp.net")
    for _ in range(100):
        if getattr(amb.c, "assinadas", None):
            break
        threading.Event().wait(0.02)
    assert amb.c.presencas == ["AVAILABLE"] and amb.c.assinadas == [
        "5551988887777"]
    alvo = jid("5551988887777")
    p._ao_presenca(amb.c, types.SimpleNamespace(
        From=alvo, Unavailable=False, LastSeen=0))
    assert esperar(amb.fila, ev.Presenca).estado == "online"
    p._ao_presenca(amb.c, types.SimpleNamespace(
        From=alvo, Unavailable=True, LastSeen=1760000000))
    visto = esperar(amb.fila, ev.Presenca)
    assert (visto.estado, visto.quando, visto.conversa_id) == (
        "offline", 1760000000.0, "5551988887777@s.whatsapp.net")
    origem = types.SimpleNamespace(Chat=alvo, Sender=alvo)
    p._ao_digitando(amb.c, types.SimpleNamespace(
        MessageSource=origem, State=1, Media=1))
    assert esperar(amb.fila, ev.Presenca).estado == "digitando"
    p._ao_digitando(amb.c, types.SimpleNamespace(
        MessageSource=origem, State=1, Media=2))
    assert esperar(amb.fila, ev.Presenca).estado == "gravando"
    p._ao_digitando(amb.c, types.SimpleNamespace(
        MessageSource=origem, State=2, Media=1))
    assert esperar(amb.fila, ev.Presenca).estado == "parou"
    # fechar a conversa volta ao normal; fechar outra, nao
    p.parar_presenca("outra@s.whatsapp.net")
    p.parar_presenca("5551988887777@s.whatsapp.net")
    for _ in range(100):
        if len(amb.c.presencas) == 2:
            break
        threading.Event().wait(0.02)
    assert amb.c.presencas == ["AVAILABLE", "UNAVAILABLE"]


def test_verificar_presenca_assina_cada_pessoa_e_solta_a_conta(amb,
                                                               monkeypatch):
    from aurora_social.nucleo import online
    monkeypatch.setattr(online, "PAUSA_ENTRE_PESSOAS_S", 0)
    monkeypatch.setattr(online, "ESPERA_FINAL_S", 0)
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    p = amb.p
    ana, bia = "5551988887777@s.whatsapp.net", "5551955550002@s.whatsapp.net"
    p.verificar_presenca([ana, bia, ana, "123@g.us"])
    fim = esperar(amb.fila, ev.ProgressoPresenca)
    while not fim.concluida:
        fim = esperar(amb.fila, ev.ProgressoPresenca)
    assert (fim.feitas, fim.total) == (2, 2)
    # so as pessoas, uma vez cada; a conta fica disponivel so durante
    assert amb.c.assinadas == ["5551988887777", "5551955550002"]
    assert amb.c.presencas == ["AVAILABLE", "UNAVAILABLE"]
    assert not p._varrendo
    # a resposta de quem so foi verificado chega com o id dessa pessoa
    p._ao_presenca(amb.c, types.SimpleNamespace(
        From=jid("5551955550002"), Unavailable=False, LastSeen=0))
    e = esperar(amb.fila, ev.Presenca)
    assert (e.conversa_id, e.estado) == (bia, "online")


def test_verificar_presenca_sem_ninguem_termina_na_hora(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.verificar_presenca([])
    fim = esperar(amb.fila, ev.ProgressoPresenca)
    assert fim.concluida and fim.total == 0


def test_conta_fica_disponivel_enquanto_a_janela_esta_em_uso(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    p = amb.p
    p.observar_presenca("5551988887777@s.whatsapp.net")
    for _ in range(100):
        if getattr(amb.c, "assinadas", None):
            break
        threading.Event().wait(0.02)
    p.janela_em_uso(True)                 # aviso de "ficou online" ligado
    p.parar_presenca("5551988887777@s.whatsapp.net")
    threading.Event().wait(0.3)
    assert amb.c.presencas == ["AVAILABLE"]       # a janela ainda pede
    p._janela_usada = False
    p._reavaliar_disponibilidade()
    assert amb.c.presencas == ["AVAILABLE", "UNAVAILABLE"]


def test_pessoas_dos_grupos_e_contatos_salvos(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.c.grupos = (
        N.GroupInfo(JID=jid("111", "g.us"),
                    GroupName=N.GroupName(Name="Família"),
                    Participants=[
                        N.GroupParticipant(JID=jid("5551999998888")),   # eu
                        N.GroupParticipant(JID=jid("5551988887777")),
                        N.GroupParticipant(JID=jid("5551955550002"))]),
        N.GroupInfo(JID=jid("222", "g.us"),
                    GroupName=N.GroupName(Name="Time"),
                    Participants=[
                        N.GroupParticipant(JID=jid("5551988887777"))]))
    gente = amb.p.pessoas_dos_grupos()
    assert [(i, g) for i, _, g in gente] == [
        ("5551988887777@s.whatsapp.net", "Família"),
        ("5551955550002@s.whatsapp.net", "Família")]
    assert gente[0][1]          # tem nome (ou, no minimo, o telefone)


def test_reagir_envia_a_reacao_e_guarda_a_minha(amb):
    original = _chegou(amb)
    amb.p.reagir(original, "👍")
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert (a.motivo, a.emoji, a.quem) == ("reacao", "👍", "Você")
    chat, autor, id_, emoji = amb.c.reacoes[-1]
    assert (id_, emoji) == ("M1", "👍") and autor.startswith("5551")
    assert amb.c.enviadas[-1][1].reactionMessage.text == "👍"
    assert m.minha_reacao(a.mensagem) == "👍"
    # trocar mantem uma so; tirar manda texto vazio
    amb.p.reagir(a.mensagem, "❤️")
    b = esperar(amb.fila, ev.MensagemAtualizada)
    assert [r["emoji"] for r in m.extras_de(b.mensagem)["reacoes"]] == ["❤️"]
    amb.p.reagir(b.mensagem, "")
    c = esperar(amb.fila, ev.MensagemAtualizada)
    assert m.extras_de(c.mensagem)["reacoes"] == [] and not m.minha_reacao(
        c.mensagem)
    assert amb.c.reacoes[-1][3] == ""


def test_reagir_sem_conexao_avisa(amb):
    x = m.Mensagem("w1", "5551988887777@s.whatsapp.net", "M9", texto="oi")
    amb.p.reagir(x, "👍")
    aviso = esperar(amb.fila, ev.Aviso)
    assert "reação" in aviso.texto


def _chamada(evento, id_, quem="5551988887777", **campos):
    meta = N.BasicCallMeta(callCreator=jid(quem), callID=id_,
                           timestamp=campos.pop("ts", TS))
    if evento == "oferta":
        no = N.Node(Tag="offer", Nodes=[N.Node(Tag="video")
                                        ] if campos.pop("video", False)
                    else [N.Node(Tag="audio")])
        return N.CallOffer(basicCallMeta=meta, data=no)
    if evento == "atendida":
        return N.CallAccept(basicCallMeta=meta)
    return N.CallTerminate(basicCallMeta=meta,
                           reason=campos.pop("reason", "timeout"))


def test_oferta_velha_da_fila_nao_avisa_que_esta_tocando(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "V1"))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.texto == "Chamada de voz encerrada"
    assert amb.p._oferta_velha("V1")
    # o fim que vem na fila acerta a linha, sem aviso
    amb.f["CallTerminate"](amb.c, _chamada("fim", "V1", ts=TS + 30))
    assert esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto == \
        "Chamada de voz perdida"
    assert amb.p._oferta_velha("V1")
    # recente, mesmo na fila, toca
    amb.f["CallOffer"](amb.c, _chamada("oferta", "V2", ts=int(time.time())))
    assert esperar(amb.fila, ev.ChamadaWhatsApp).chamada_id == "V2"
    assert not amb.p._oferta_velha("V2")
    # acabada a fila, uns minutos de diferenca do relogio nao calam a chamada
    amb.p._ao_fim_sincronia(None, None)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "V3",
                                       ts=int(time.time()) - 300))
    assert esperar(amb.fila, ev.ChamadaWhatsApp).chamada_id == "V3"
    # mas oferta de horas atras (sincronizacao de mensagens antigas) nao toca
    amb.f["CallOffer"](amb.c, _chamada("oferta", "V4",
                                       ts=int(time.time()) - 7200))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.id == "chamada-V4"
    assert nova.mensagem.texto == "Chamada de voz encerrada"
    assert amb.p._oferta_velha("V4")
    assert not any(isinstance(x, ev.ChamadaWhatsApp) and
                   x.chamada_id == "V4" for x in list(amb.fila.queue))


def test_oferta_marcada_offline_nao_toca_nem_depois_do_fim_da_fila(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    # a DLL passa a marca "offline" nos atributos do no "offer"
    marca = N.NodeAttrs(name="offline", text="3")
    antiga = _chamada("oferta", "M1", ts=int(time.time()) - 300)
    antiga.data.Attrs.append(marca)
    amb.f["CallOffer"](amb.c, antiga)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.texto == "Chamada de voz encerrada"
    assert amb.p._oferta_velha("M1")
    # a mesma idade, sem a marca (ao vivo, relogio atrasado), toca
    amb.f["CallOffer"](amb.c, _chamada("oferta", "M2",
                                       ts=int(time.time()) - 300))
    assert esperar(amb.fila, ev.ChamadaWhatsApp).chamada_id == "M2"
    # marcada, mas de agora (tocando quando o app reconectou): toca
    fresca = _chamada("oferta", "M3", ts=int(time.time()) - 5)
    fresca.data.Attrs.append(marca)
    amb.f["CallOffer"](amb.c, fresca)
    assert esperar(amb.fila, ev.ChamadaWhatsApp).chamada_id == "M3"


def test_chamada_recebida_vira_aviso_e_linha_na_conversa(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "C1", video=True,
                                       ts=int(time.time())))
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.silenciosa and nova.mensagem.id == "chamada-C1"
    assert nova.mensagem.texto == "Chamada de vídeo recebida, tocando"
    assert nova.conversa.nao_lidas == 1
    aviso = esperar(amb.fila, ev.ChamadaWhatsApp)
    assert (aviso.fase, aviso.video, aviso.chamada_id) == (
        "tocando", True, "C1")
    assert aviso.conversa_id == "5551988887777@s.whatsapp.net"
    # a mesma chamada de novo nao duplica
    amb.f["CallOffer"](amb.c, _chamada("oferta", "C1", video=True))
    # ninguem atendeu: perdida, e a linha da conversa muda
    amb.f["CallTerminate"](amb.c, _chamada("fim", "C1", ts=TS + 30))
    atual = esperar(amb.fila, ev.MensagemAtualizada)
    assert atual.mensagem.texto == "Chamada de vídeo perdida"
    assert esperar(amb.fila, ev.ChamadaWhatsApp).fase == "perdida"
    guardada = amb.banco.mensagem("w1", aviso.conversa_id, "chamada-C1")
    assert guardada.texto == "Chamada de vídeo perdida"


def test_chamada_atendida_pelo_aurora_social_nao_vira_perdida(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    agora = int(time.time())
    amb.f["CallOffer"](amb.c, _chamada("oferta", "A1", ts=agora))
    esperar(amb.fila, ev.ChamadaWhatsApp)
    # atendida aqui: o servidor nao manda "atendida", so o gerenciador sabe
    amb.p._chamada_atendida_aqui("A1")
    assert esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto == (
        "Chamada de voz atendida, em andamento")
    amb.f["CallTerminate"](amb.c, _chamada("fim", "A1", ts=agora + 125))
    texto = esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto
    assert texto.startswith("Chamada de voz atendida, durou ")
    assert "perdida" not in texto and "outro aparelho" not in texto


def test_desligar_aqui_fecha_a_linha_da_chamada(amb):
    """Quem desliga (ou recusa) pelo Aurora Social nao recebe o aviso de fim do
    servidor: o modulo de voz avisa e a linha deixa de ser "tocando"."""
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    agora = int(time.time())
    amb.f["CallOffer"](amb.c, _chamada("oferta", "D1", ts=agora))
    esperar(amb.fila, ev.ChamadaWhatsApp)
    amb.p._chamada_atendida_aqui("D1")
    assert "em andamento" in esperar(
        amb.fila, ev.MensagemAtualizada).mensagem.texto
    amb.p._chamada_encerrada_aqui("D1", "")
    texto = esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto
    assert texto.startswith("Chamada de voz atendida")
    assert "tocando" not in texto
    guardada = amb.banco.mensagem(
        "w1", "5551988887777@s.whatsapp.net", "chamada-D1")
    assert "tocando" not in guardada.texto
    # o aviso do servidor que chegar depois nao muda nada de novo
    amb.f["CallTerminate"](amb.c, _chamada("fim", "D1", ts=agora + 60))
    amb.fila.put(None)
    # recusada por mim antes de atender
    amb.f["CallOffer"](amb.c, _chamada("oferta", "D2", ts=int(time.time())))
    esperar(amb.fila, ev.ChamadaWhatsApp)
    amb.p._chamada_encerrada_aqui("D2", "recusada")
    assert esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto ==         "Chamada de voz recusada"


def test_chamada_atendida_em_outro_aparelho_e_recusada(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "C2", ts=int(time.time())))
    esperar(amb.fila, ev.ChamadaWhatsApp)
    amb.f["CallAccept"](amb.c, _chamada("atendida", "C2", ts=TS + 5))
    assert esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto == (
        "Chamada de voz atendida em outro aparelho, em andamento")
    amb.f["CallTerminate"](amb.c, _chamada("fim", "C2", ts=TS + 70))
    assert esperar(amb.fila, ev.MensagemAtualizada).mensagem.texto == \
        "Chamada de voz atendida em outro aparelho, durou 1 minuto e 5 segundos"
    fim = esperar(amb.fila, ev.ChamadaWhatsApp)
    assert (fim.fase, fim.segundos) == ("atendida", 65)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "C3", ts=int(time.time())))
    esperar(amb.fila, ev.ChamadaWhatsApp)
    amb.f["CallTerminate"](amb.c, _chamada("fim", "C3", reason="rejected"))
    assert esperar(amb.fila, ev.ChamadaWhatsApp).fase == "recusada"
    # chamada que eu mesmo fiz em outro aparelho: nada
    amb.f["CallOffer"](amb.c, _chamada("oferta", "C4", quem="5551999998888"))
    amb.f["CallTerminate"](amb.c, _chamada("fim", "C9"))      # desconhecida
    assert not any(isinstance(x, ev.ChamadaWhatsApp)
                   for x in list(amb.fila.queue))


def _status(amb, id_, texto, quem="5551988887777", ts=None, minha=False):
    origem = N.MessageSource(Chat=jid("status", "broadcast"),
                             Sender=jid(quem), IsFromMe=minha)
    amb.f["Message"](amb.c, N.Message(
        Info=N.MessageInfo(MessageSource=origem, ID=id_, Pushname="Ana",
                           Timestamp=ts or int(__import__("time").time())),
        Message=E.Message(conversation=texto)))
    return esperar(amb.fila, ev.MensagemNova)


def test_status_responder_curtir_e_marcar_como_visto(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    nova = _status(amb, "S1", "viajando")
    sid = nova.mensagem.conversa_id
    assert nova.conversa.nao_lidas == 1
    x = nova.mensagem
    assert x.remetente == "5551988887777@s.whatsapp.net" and not x.minha
    # responder em particular: vai para a conversa da pessoa, citando o status
    amb.p.responder_status(x, "que lindo")
    enviada = esperar(amb.fila, ev.MensagemNova)
    assert enviada.enviada_daqui and enviada.mensagem.conversa_id == \
        "5551988887777@s.whatsapp.net"
    assert enviada.mensagem.resposta_a == ""            # sem o marcador interno
    para, corpo = amb.c.enviadas[-1]
    ctx = corpo.extendedTextMessage.contextInfo
    assert para == "5551988887777@s.whatsapp.net"
    assert (ctx.stanzaID, ctx.remoteJID, ctx.participant) == (
        "S1", "status@broadcast", "5551988887777@s.whatsapp.net")
    assert ctx.quotedMessage.conversation == "viajando"
    # curtir: reacao citando o status, enviada a conversa da pessoa
    amb.p.reagir(x, "❤️")
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "reacao" and a.mensagem.conversa_id == sid
    para, corpo = amb.c.enviadas[-1]
    chave = corpo.reactionMessage.key
    assert para == "5551988887777@s.whatsapp.net"
    assert (chave.remoteJID, chave.ID, chave.fromMe) == (
        "status@broadcast", "S1", False)
    assert corpo.reactionMessage.text == "❤️"
    # visto: o recibo vai para o chat de status
    amb.c.lidas = []
    amb.p.marcar_como_lida(sid)
    for _ in range(100):
        if amb.c.lidas:
            break
        threading.Event().wait(0.02)
    assert amb.c.lidas and amb.c.lidas[-1][1] == "status@broadcast"
    assert amb.banco.conversas("w1")[0].nao_lidas == 0 or all(
        c.nao_lidas == 0 for c in amb.banco.conversas("w1")
        if c.tipo == "status")


def test_status_com_mais_de_um_dia_some_e_a_conversa_vazia_tambem(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    velho = _status(amb, "S0", "ontem", ts=TS - 3 * 86400)
    sid = velho.mensagem.conversa_id
    import time as _t
    novo = _status(amb, "S9", "agora", quem="5551977776666",
                   ts=int(_t.time()))
    amb.p._limpar_status_antigos()
    assert amb.banco.mensagens("w1", sid, 10) == []
    assert sid not in [c.id for c in amb.banco.conversas("w1")]
    assert novo.mensagem.conversa_id in [c.id
                                         for c in amb.banco.conversas("w1")]


def test_previa_de_link_que_veio_na_mensagem_do_whatsapp(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("L1", E.Message(
        extendedTextMessage=E.ExtendedTextMessage(
            text="veja https://exemplo.com/a", matchedText="https://exemplo.com/a",
            title="Exemplo", description="Uma página de exemplo"))))
    x = esperar(amb.fila, ev.MensagemNova).mensagem
    previa = m.extras_de(x)["previa"]
    assert (previa["titulo"], previa["descricao"], previa["url"]) == (
        "Exemplo", "Uma página de exemplo", "https://exemplo.com/a")
    amb.f["Message"](amb.c, evento("L2", E.Message(
        extendedTextMessage=E.ExtendedTextMessage(text="https://sem.previa"))))
    y = esperar(amb.fila, ev.MensagemNova).mensagem
    assert m.extras_de(y)["previa"] == {}


def test_envio_com_previa_ligada_leva_titulo_e_descricao(amb, monkeypatch):
    from aurora_social.nucleo import previa_links as pl
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    buscados = []
    monkeypatch.setattr(pl, "buscar", lambda url: buscados.append(url) or {
        "url": url, "titulo": "Exemplo", "descricao": "Uma página",
        "site": "ex.com"})
    cid = "5551988887777@s.whatsapp.net"
    try:
        pl.definir(False, False)
        amb.p.enviar_texto(cid, "veja https://ex.com/a")
        x = esperar(amb.fila, ev.MensagemNova).mensagem
        assert buscados == [] and amb.c.enviadas[-1][1].conversation
        pl.definir(False, True)
        amb.p.enviar_texto(cid, "veja https://ex.com/a")
        x = esperar(amb.fila, ev.MensagemNova).mensagem
        corpo = amb.c.enviadas[-1][1].extendedTextMessage
        assert buscados == ["https://ex.com/a"]
        assert (corpo.matchedText, corpo.title, corpo.description) == (
            "https://ex.com/a", "Exemplo", "Uma página")
        assert m.extras_de(x)["previa"]["titulo"] == "Exemplo"
        # sem link, nada a buscar
        amb.p.enviar_texto(cid, "oi")
        esperar(amb.fila, ev.MensagemNova)
        assert buscados == ["https://ex.com/a"]
    finally:
        pl.definir(False, False)


def test_publicar_status_de_texto_e_de_foto(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    assert wa.ProvedorWhatsApp.PODE_PUBLICAR_STATUS
    amb.p.publicar_status("bom dia", None)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.enviada_daqui and nova.conversa.tipo == "status"
    assert nova.mensagem.conversa_id == "status:5551999998888@s.whatsapp.net"
    assert nova.mensagem.minha and nova.mensagem.texto == "bom dia"
    assert esperar(amb.fila, ev.Aviso).texto == "Status publicado."
    para, corpo = amb.c.enviadas[-1]
    assert para == "status@broadcast"
    assert corpo.extendedTextMessage.text == "bom dia"
    assert corpo.extendedTextMessage.backgroundArgb
    # foto com legenda
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    amb.p.publicar_status("praia", envio.preparar(str(foto)))
    esperar(amb.fila, ev.MensagemNova)
    assert esperar(amb.fila, ev.Aviso).texto == "Status publicado."
    para, corpo = amb.c.enviadas[-1]
    assert para == "status@broadcast" and corpo[0] == "imagem"
    assert corpo[2] == "praia"
    # o status proprio fica guardado em "Meu status"
    assert [x.texto for x in amb.banco.mensagens(
        "w1", "status:5551999998888@s.whatsapp.net", 10)] == [
        "bom dia", "praia"]


def test_publicar_status_de_voz_e_recompartilhar(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    voz = tmp_path / "v.ogg"
    voz.write_bytes(b"OggS" + b"0" * 50)
    amb.c.upload = lambda dados: types.SimpleNamespace(
        url="u", DirectPath="d", FileEncSHA256=b"e", FileLength=len(dados),
        MediaKey=b"k", FileSHA256=b"s")
    anexo = envio.preparar(str(voz), voz=True, temporario=True)
    anexo.segundos = 3
    amb.p.publicar_status("", anexo)
    assert esperar(amb.fila, ev.Aviso).texto == "Status publicado."
    para, corpo = amb.c.enviadas[-1]
    assert para == "status@broadcast" and corpo.audioMessage.PTT
    assert corpo.audioMessage.backgroundArgb
    assert not corpo.audioMessage.contextInfo.statusAttributions
    # recompartilhar: texto e foto levam a marca
    amb.p.recompartilhar_status("oi de novo", None)
    assert esperar(amb.fila, ev.Aviso).texto == "Status recompartilhado."
    para, corpo = amb.c.enviadas[-1]
    ctx = corpo.extendedTextMessage.contextInfo
    assert para == "status@broadcast" and corpo.extendedTextMessage.text == \
        "oi de novo"
    assert ctx.statusAttributions[0].type == \
        ctx.statusAttributions[0].RESHARE
    assert ctx.statusAttributionType == ctx.RESHARED_FROM_POST
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    amb.p.recompartilhar_status("praia", envio.preparar(str(foto)))
    assert esperar(amb.fila, ev.Aviso).texto == "Status recompartilhado."
    _, corpo = amb.c.enviadas[-1]
    assert corpo.imageMessage.caption == "praia"
    assert corpo.imageMessage.contextInfo.statusAttributions


def test_publicar_status_com_mencoes_passa_pela_dll(amb, monkeypatch):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    chamadas = []

    def enviar(mensagem, mencoes):
        chamadas.append((mensagem.extendedTextMessage.text, mencoes))
        return types.SimpleNamespace(ID="S1", Timestamp=TS), chamadas[-1][1][1:]\
            and 1 or 0
    monkeypatch.setattr(amb.p, "_enviar_status_com_mencoes", enviar)
    amb.p.publicar_status("oi", None, mencoes=["5551@s.whatsapp.net"])
    assert esperar(amb.fila, ev.Aviso).texto == \
        "Status publicado, com 1 pessoa mencionada."
    amb.p.publicar_status("oi", None, mencoes=["1@s.whatsapp.net",
                                               "2@s.whatsapp.net"])
    assert "não chegou a 1" in esperar(amb.fila, ev.Aviso).texto
    assert chamadas[0] == ("oi", ("5551@s.whatsapp.net",))


def test_mencoes_leem_a_resposta_da_dll(amb):
    funcoes = types.SimpleNamespace(StatusComMencoes=lambda *a: b"ok:ABC:1792000000:2")
    amb.c._NewClient__client = funcoes
    amb.c.uuid = "w1"
    resp, falhas = amb.p._enviar_status_com_mencoes(E.Message(conversation="x"),
                                                    ("1@s.whatsapp.net",))
    assert (resp.ID, resp.Timestamp, falhas) == ("ABC", 1792000000, 2)
    funcoes.StatusComMencoes = lambda *a: b"erro:sem rede"
    with pytest.raises(RuntimeError):
        amb.p._enviar_status_com_mencoes(E.Message(conversation="x"),
                                         ("1@s.whatsapp.net",))


def test_publicar_status_sem_conexao_avisa(amb):
    amb.p.publicar_status("oi", None)
    assert "Não consegui publicar o status" in esperar(
        amb.fila, ev.Aviso).texto


class _ComTransferencias:
    """Adiciona ao cliente falso o download e o envio por arquivo (com a DLL
    de teste do Aurora Social)."""

    def instalar(c):
        c.tem_transferencias = lambda: True
        c.cancelados = []
        c.progresso_do_upload = [10, 55, 90]
        c.transfer_cancel = c.cancelados.append

        def baixar(mensagem, caminho, chave):
            c.chave_do_download = chave
            with open(caminho, "wb") as f:
                f.write(b"x" * 50)                 # metade do tamanho
            threading.Event().wait(0.8)            # o vigia olha o arquivo
            with open(caminho, "ab") as f:
                f.write(b"x" * 50)
        c.download_any_to_file = baixar

        def subir(caminho, tipo, chave):
            c.subidas = getattr(c, "subidas", []) + [(caminho, tipo.name)]
            threading.Event().wait(0.9)
            return types.SimpleNamespace(
                url="https://mmg/y", DirectPath="/d", FileEncSHA256=b"e",
                FileLength=99, FileSHA256=b"s", MediaKey=b"k")
        c.upload_file = subir

        def progresso(chave):
            return c.progresso_do_upload.pop(0) if c.progresso_do_upload \
                else 90
        c.transfer_progress = progresso


def test_download_por_arquivo_mostra_o_avanco_pelo_tamanho_do_arquivo(
        amb, dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("F9", msg_foto("F9")))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    nova.tamanho = 100
    _ComTransferencias.instalar(amb.c)
    progressos = []
    caminho = amb.p.baixar_arquivo(nova, base_de(nova), progressos.append,
                                   lambda: False)
    assert amb.c.chave_do_download.startswith("dl-")
    assert os.path.getsize(caminho) == 100
    assert progressos[0] == 0 and progressos[-1] == 100
    assert any(40 <= p <= 60 for p in progressos)       # metade vista
    assert not os.path.exists(caminho + ".parte")
    assert not getattr(amb.c, "baixadas", [])           # nao usou o antigo


def test_download_por_arquivo_cancela_na_dll(amb, dados_midia):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("F8", msg_foto("F8")))
    nova = esperar(amb.fila, ev.MensagemNova).mensagem
    _ComTransferencias.instalar(amb.c)

    def baixar(mensagem, caminho, chave):
        threading.Event().wait(0.8)                     # o vigia ve o pedido
        if amb.c.cancelados:
            raise RuntimeError("context canceled")
    amb.c.download_any_to_file = baixar
    chamadas = []

    def cancelado():
        chamadas.append(1)
        return len(chamadas) > 1        # a primeira e a checagem inicial

    with pytest.raises(base.DownloadCancelado):
        amb.p.baixar_arquivo(nova, base_de(nova), lambda p: None, cancelado)
    assert amb.c.cancelados and amb.c.cancelados[0].startswith("dl-")


def test_envio_grande_sobe_do_disco_e_publica_o_avanco(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _ComTransferencias.instalar(amb.c)
    video = tmp_path / "grande.mp4"
    video.write_bytes(b"0" * 100)
    anexo = envio.Anexo(str(video), m.VIDEO, "grande.mp4", "video/mp4",
                        9 * 1024 * 1024, segundos=12, largura=640, altura=360)
    cid = "5551988887777@s.whatsapp.net"
    amb.p.enviar_arquivo(cid, anexo, "olha")
    vistos = []
    while True:
        x = amb.fila.get(timeout=5)
        vistos.append(x)
        if isinstance(x, ev.MensagemNova):
            break
    nova = vistos[-1]
    assert nova.enviada_daqui and nova.mensagem.tipo == m.VIDEO
    assert amb.c.subidas == [(str(video), "MediaVideo")]
    corpo = amb.c.enviadas[-1][1].videoMessage
    assert (corpo.caption, corpo.seconds, corpo.URL) == (
        "olha", 12, "https://mmg/y")
    avancos = [x.percentual for x in vistos
               if isinstance(x, ev.ProgressoEnvio)]
    assert avancos[-1] == 100 and set(avancos) & {10, 55, 90}
    # um documento grande tambem: monta DocumentMessage com o nome
    doc = tmp_path / "relatorio.pdf"
    doc.write_bytes(b"%PDF")
    amb.p.enviar_arquivo(cid, envio.Anexo(
        str(doc), m.DOCUMENTO, "relatorio.pdf", "application/pdf",
        9 * 1024 * 1024), "")
    esperar(amb.fila, ev.MensagemNova)
    d = amb.c.enviadas[-1][1].documentMessage
    assert (d.fileName, d.mimetype) == ("relatorio.pdf", "application/pdf")


def test_envio_pequeno_continua_pelo_caminho_antigo(amb, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _ComTransferencias.instalar(amb.c)
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    amb.p.enviar_arquivo("5551988887777@s.whatsapp.net",
                         envio.preparar(str(foto)), "praia")
    esperar(amb.fila, ev.MensagemNova)
    assert not getattr(amb.c, "subidas", [])
    assert amb.c.enviadas[-1][1][0] == "imagem"


def _fala_no_grupo(amb, id_, quem, alternativo=None, pushname="Ana Souza",
                   servidor="s.whatsapp.net", texto="oi"):
    """Alguem fala no grupo 1203; `alternativo` e o outro endereco dela."""
    origem = N.MessageSource(
        Chat=jid("1203", "g.us"), IsGroup=True,
        Sender=jid(quem, servidor),
        SenderAlt=jid(*alternativo) if alternativo else N.JID())
    amb.f["Message"](amb.c, N.Message(
        Info=N.MessageInfo(MessageSource=origem, ID=id_, Pushname=pushname,
                           Timestamp=TS),
        Message=E.Message(conversation=texto)))
    return esperar(amb.fila, ev.MensagemNova).mensagem


def _menciona(amb, id_, telefone):
    amb.f["Message"](amb.c, evento(
        id_, _com_mencoes("oi @" + telefone, telefone + "@s.whatsapp.net"),
        grupo=True, chat="1203", remetente="5551988887777"))
    return esperar(amb.fila, ev.MensagemNova).mensagem


def test_mencao_acha_o_nome_de_quem_falou_pelo_outro_endereco(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    # ela fala como LID, e a mensagem informa o telefone dela
    _fala_no_grupo(amb, "G1", "lidana", ("5551955550001", "s.whatsapp.net"),
                   servidor="lid")
    nova = _menciona(amb, "G2", "5551955550001")
    assert nova.texto == "oi @Ana Souza"
    men = m.extras_de(nova)["mencoes"][0]
    assert men["nome"] == "Ana Souza" and men["telefone"] == "+5551955550001"


def test_mensagem_editada_com_mencao_mostra_o_nome_e_a_antiga_e_corrigida(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _fala_no_grupo(amb, "H1", "5551955550004", pushname="Edu Ferreira")
    amb.f["Message"](amb.c, evento(
        "H2", E.Message(conversation="quando o ligou"), grupo=True,
        chat="1203", remetente="5551988887777"))
    esperar(amb.fila, ev.MensagemNova)
    edicao = E.Message(protocolMessage=E.ProtocolMessage(
        key=_chave("H2"), type=E.ProtocolMessage.MESSAGE_EDIT,
        editedMessage=_com_mencoes(
            "quando o @5551955550004 ligou",
            "5551955550004@s.whatsapp.net")))
    amb.f["Message"](amb.c, evento("H3", edicao, grupo=True, chat="1203",
                                   remetente="5551988887777"))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "editada"
    assert a.mensagem.texto == "quando o @Edu Ferreira ligou"
    assert m.extras_de(a.mensagem)["mencoes"][0]["nome"] == "Edu Ferreira"
    # mensagem editada antes desta correcao: nome achado, texto com numero
    velha = amb.banco.mensagem("w1", "1203@g.us", "H2")
    velha.texto = "quando o @5551955550004 ligou"
    amb.banco.salvar_mensagens([velha])
    corrigidas = amb.p._reavaliar_mencoes([velha])
    assert corrigidas and corrigidas[0].texto == "quando o @Edu Ferreira ligou"


def test_mencao_acha_o_nome_nas_mensagens_guardadas_pelo_lid(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _fala_no_grupo(amb, "G3", "lidana", servidor="lid")      # so o LID
    # o app reiniciou: nada na memoria, so o banco e o armazem de LIDs
    amb.p._apelidos.clear()
    amb.p._lid_para_numero.clear()
    amb.p._cache_mencoes.clear()
    nova = _menciona(amb, "G4", "5551955550001")
    assert nova.texto == "oi @Ana Souza"


def test_mencao_antiga_so_com_telefone_e_corrigida_ao_abrir_a_conversa(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    antiga = _menciona(amb, "G5", "5551955550002")
    assert antiga.texto == "oi @+5551955550002"       # ninguem conhecido
    _fala_no_grupo(amb, "G6", "5551955550002", pushname="Bia Lima")
    amb.p.carregar_mensagens("1203@g.us")
    carregadas = esperar(amb.fila, ev.MensagensCarregadas).mensagens
    # a abertura nao espera a correcao: ela vem depois, em segundo plano
    x = esperar(amb.fila, ev.MensagemAtualizada)
    assert x.motivo == "mencao"
    x = x.mensagem
    assert x.id == "G5" and x.texto == "oi @Bia Lima"
    assert m.extras_de(x)["mencoes"][0]["nome"] == "Bia Lima"
    assert amb.banco.mensagem("w1", "1203@g.us", "G5").texto == \
        "oi @Bia Lima"
    # sem novidade nenhuma, nada muda nem e regravado
    assert amb.p._reavaliar_mencoes(
        amb.banco.mensagens("w1", "1203@g.us", 100)) == []


def test_mencao_sem_nome_nao_e_procurada_de_novo_logo_em_seguida(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _menciona(amb, "G7", "5551955550003")           # ninguem conhecido
    msgs = amb.banco.mensagens("w1", "1203@g.us", 100)
    chamadas = []
    original = amb.p._dados_mencao
    amb.p._dados_mencao = lambda *a, **k: (chamadas.append(a),
                                           original(*a, **k))[1]
    assert amb.p._reavaliar_mencoes(msgs) == []
    assert len(chamadas) == 1
    assert amb.p._reavaliar_mencoes(msgs) == []
    assert len(chamadas) == 1                       # cache negativo


def test_nome_de_quem_recebeu_ou_abriu_vem_do_perfil_visto_no_grupo(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    _fala_no_grupo(amb, "R1", "lidana", ("5551955550001", "s.whatsapp.net"),
                   servidor="lid", pushname="Ana Souza")
    # pelos dois enderecos da pessoa
    assert amb.p.nome_de_participante("5551955550001@s.whatsapp.net") == \
        "Ana Souza"
    assert amb.p.nome_de_participante("lidana@lid") == "Ana Souza"
    # depois de reiniciar, o banco ainda sabe quem e
    amb.p._apelidos.clear()
    amb.p._lid_para_numero.clear()
    amb.p._cache_mencoes.clear()
    assert amb.p.nome_de_participante("5551955550001@s.whatsapp.net") == \
        "Ana Souza"
    assert amb.p.nome_de_participante("lidana@lid") == "Ana Souza"
    # quem nunca apareceu: telefone, ou nada se so ha o codigo interno
    assert amb.p.nome_de_participante("5551900000099@s.whatsapp.net") == \
        "+5551900000099"
    assert amb.p.nome_de_participante("lidsemnome@lid") == ""


def test_mensagem_de_grupo_que_menciona_esta_conta_fica_marcada(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    # pelo telefone da conta
    amb.f["Message"](amb.c, evento("MC1", _com_mencoes(
        "oi @5551999998888", "5551999998888@s.whatsapp.net"),
        grupo=True, chat="1203", remetente="5551988887777"))
    assert m.extras_de(esperar(amb.fila, ev.MensagemNova).mensagem)[
        "citou_voce"]
    # so outra pessoa mencionada: nao
    amb.f["Message"](amb.c, evento("MC2", _com_mencoes(
        "oi @5551977770001", "5551977770001@s.whatsapp.net"),
        grupo=True, chat="1203", remetente="5551988887777"))
    assert not m.extras_de(esperar(amb.fila, ev.MensagemNova).mensagem)[
        "citou_voce"]
    # pelo LID da conta (o WhatsApp novo menciona por ele)
    amb.c.get_me = lambda: N.Device(JID=jid("5551999998888"),
                                    LID=jid("lidminha", "lid"),
                                    PushName="Juan")
    amb.f["Message"](amb.c, evento("MC3", _com_mencoes(
        "oi @lidminha", "lidminha@lid"),
        grupo=True, chat="1203", remetente="5551988887777"))
    assert m.extras_de(esperar(amb.fila, ev.MensagemNova).mensagem)[
        "citou_voce"]
    # sem mencao: nada
    amb.f["Message"](amb.c, evento("MC4", E.Message(conversation="oi"),
                                   grupo=True, chat="1203",
                                   remetente="5551988887777"))
    assert not m.extras_de(esperar(amb.fila, ev.MensagemNova).mensagem)[
        "citou_voce"]


def test_ultima_vez_so_aceita_datas_que_servem():
    from aurora_social.provedores import whatsapp as w
    assert w._ultima_vez(1.7e9) == 1.7e9
    assert w._ultima_vez(1.7e12) == 1.7e9          # milissegundos
    for ruim in (None, 0, -62135596800, "x", 1e30):
        assert w._ultima_vez(ruim) == 0.0


# ------------------------------------------------ mensagens temporarias
def _com_prazo(texto, segundos):
    ctx = E.ContextInfo(expiration=segundos) if segundos else None
    est = E.ExtendedTextMessage(text=texto)
    if ctx is not None:
        est.contextInfo.CopyFrom(ctx)
    return E.Message(extendedTextMessage=est)


def test_converter_guarda_quando_a_mensagem_temporaria_some():
    msg, _ = wa.converter(evento("T1", _com_prazo("oi", 604800)), "w1", "c")
    assert msg.expira == TS + 604800
    msg, _ = wa.converter(evento("T2", _com_prazo("oi", 0)), "w1", "c")
    assert msg.expira == 0


def test_com_expiracao_poe_o_prazo_na_mensagem_a_enviar():
    texto = wa.com_expiracao(E.Message(conversation="oi"), 86400)
    assert not texto.HasField("conversation")
    assert texto.extendedTextMessage.text == "oi"
    assert texto.extendedTextMessage.contextInfo.expiration == 86400
    foto = wa.com_expiracao(E.Message(imageMessage=E.ImageMessage(
        caption="x")), 604800)
    assert foto.imageMessage.contextInfo.expiration == 604800
    citada = E.Message(extendedTextMessage=E.ExtendedTextMessage(
        text="r", contextInfo=E.ContextInfo(stanzaID="A0")))
    c = wa.com_expiracao(citada, 86400).extendedTextMessage.contextInfo
    assert c.stanzaID == "A0" and c.expiration == 86400
    sem = E.Message(conversation="oi")
    assert wa.com_expiracao(sem, 0).conversation == "oi"


def test_prazo_da_conversa_vem_das_mensagens_e_do_aviso_de_ajuste(amb):
    cid = "5551988887777@s.whatsapp.net"
    amb.f["Message"](amb.c, evento("T1", _com_prazo("a", 604800)))
    esperar(amb.fila, ev.MensagemNova)
    assert amb.banco.conversas("w1")[0].temporaria_s == 604800
    assert amb.banco.mensagens("w1", cid)[0].expira == TS + 604800
    # uma mensagem sem prazo: as temporarias foram desligadas
    amb.f["Message"](amb.c, evento("T2", _com_prazo("b", 0)))
    esperar(amb.fila, ev.MensagemNova)
    assert amb.banco.conversas("w1")[0].temporaria_s == 0
    # o aviso do ajuste muda a conversa e fala
    ajuste = E.Message(protocolMessage=E.ProtocolMessage(
        type=E.ProtocolMessage.EPHEMERAL_SETTING, ephemeralExpiration=86400))
    amb.f["Message"](amb.c, evento("T3", ajuste, de_mim=True))
    aviso = esperar(amb.fila, ev.Aviso)
    assert "24 horas" in aviso.texto and aviso.texto.startswith("Você mudou")
    assert amb.banco.conversas("w1")[0].temporaria_s == 86400


def test_envio_numa_conversa_temporaria_leva_o_prazo(amb):
    cid = "5551988887777@s.whatsapp.net"
    amb.f["Connected"](amb.c, N.Connected())
    amb.f["Message"](amb.c, evento("T1", _com_prazo("a", 604800)))
    esperar(amb.fila, ev.MensagemNova)
    amb.p.enviar_texto(cid, "resposta")
    enviada = esperar(amb.fila, ev.MensagemNova)
    _, proto = amb.c.enviadas[-1]
    assert proto.extendedTextMessage.text == "resposta"
    assert proto.extendedTextMessage.contextInfo.expiration == 604800
    assert enviada.mensagem.expira == enviada.mensagem.data + 604800


def test_definir_temporaria_chama_a_dll_em_nanossegundos(amb):
    cid = "5551988887777@s.whatsapp.net"
    amb.f["Connected"](amb.c, N.Connected())
    amb.f["Message"](amb.c, evento("T1", _com_prazo("a", 0)))
    esperar(amb.fila, ev.MensagemNova)
    chamadas = []
    resposta = [b""]
    amb.c.uuid = b"id"
    amb.c._NewClient__client = types.SimpleNamespace(
        SetDisappearingTimer=lambda *a: (chamadas.append(a), resposta[0])[1])
    assert amb.p.PODE_TEMPORARIAS
    amb.p.definir_temporaria(cid, 604800)
    aviso = esperar(amb.fila, ev.Aviso)
    assert "7 dias" in aviso.texto
    uuid, dados, tam, ns, agora_ms = chamadas[0]
    assert (uuid, tam, ns) == (b"id", len(dados), 604800 * 10 ** 9)
    assert agora_ms > 1.7e12            # milissegundos de agora
    assert amb.banco.conversas("w1")[0].temporaria_s == 604800
    # a DLL recusou: avisa e nao muda
    resposta[0] = b"nao deu"
    amb.p.definir_temporaria(cid, 86400)
    aviso = esperar(amb.fila, ev.Aviso)
    assert aviso.grave and "nao deu" in aviso.texto
    assert amb.banco.conversas("w1")[0].temporaria_s == 604800


def test_grupo_sem_autor_ganha_o_nome_pela_lista_de_participantes(amb):
    gid = "12345@g.us"
    lid = "101198187253781@lid"
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    antigas = [m.Mensagem("w1", gid, "H1", autor="", minha=False, data=100,
                          texto="oi", remetente=lid),
               m.Mensagem("w1", gid, "H2", autor="", minha=False, data=101,
                          texto="de novo", remetente=lid),
               m.Mensagem("w1", gid, "H3", autor="", minha=False, data=102,
                          texto="de outro", remetente="999@lid")]
    amb.banco.salvar_mensagens(antigas)
    amb.c.get_group_info = lambda j: N.GroupInfo(
        GroupName=N.GroupName(Name="Família"),
        Participants=[N.GroupParticipant(
            JID=jid("5551966665555"), LID=jid("101198187253781", "lid"),
            PhoneNumber=jid("5551966665555"), DisplayName="Bia")])
    amb.p.conversa_aberta(gid)
    e = esperar(amb.fila, ev.AutoresAtualizados)
    assert e.conversa_id == gid and e.nomes == {lid: "Bia"}
    por_id = {x.id: x.autor for x in amb.banco.mensagens("w1", gid)}
    assert por_id == {"H1": "Bia", "H2": "Bia", "H3": ""}


def test_registro_da_mensagem_interativa_nao_leva_o_texto():
    texto = "Olá! *Recebemos seu pedido* 701-4795929-3141840 de 1 produto"
    forma = wa.forma_sem_textos({"templateMessage": {"hydratedTemplate": {
        "hydratedTitleText": "", "hydratedContentText": texto,
        "templateID": "1440738371050375",
        "hydratedButtons": [{"quickReplyButton": {"displayText": "Sim"}}],
        "tipo": "QUICK_REPLY", "n": 7}}})
    dump = str(forma)
    assert "pedido" not in dump and "701-" not in dump and "Sim" not in dump
    assert "hydratedContentText" in dump and "<texto 60>" in dump
    assert "QUICK_REPLY" in dump and "'n': '<n>'" in dump
    assert len(wa.forma_sem_textos(list(range(20)))) == 5


def _wav_estereo(caminho, segundos=1.0, taxa=44100):
    import numpy as np
    import soundfile as sf
    t = np.arange(int(segundos * taxa)) / taxa
    onda = 0.3 * np.sin(2 * np.pi * 440 * t).astype("float32")
    sf.write(str(caminho), np.stack([onda, onda], axis=1), taxa)


def test_wav_pelo_botao_de_anexar_vai_como_documento(amb, dados_midia,
                                                      tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    wav = tmp_path / "som.wav"
    _wav_estereo(wav)
    anexo = envio.preparar(str(wav))
    assert anexo.tipo == m.AUDIO              # o programa ainda o ve como audio
    amb.p.enviar_arquivo(cid, anexo)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.tipo == m.DOCUMENTO
    enviada = amb.c.enviadas[-1][1]
    assert enviada[0] == "documento" and enviada[3] == "som.wav"
    assert wav.exists()


def test_wav_colado_vira_audio_ogg_opus_comum(amb, dados_midia, tmp_path):
    from aurora_social.midia import envio
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    wav = tmp_path / "som.wav"
    _wav_estereo(wav, segundos=1.0)
    anexo = envio.preparar(str(wav))
    anexo.colado = True
    amb.p.enviar_arquivo(cid, anexo)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.tipo == m.AUDIO
    audio = amb.c.enviadas[-1][1].audioMessage
    assert not audio.PTT and audio.mimetype == "audio/ogg; codecs=opus"
    assert audio.seconds == 1
    assert wav.exists()                        # o original fica onde estava


def test_mimes_dos_audios_que_o_whatsapp_toca(tmp_path):
    from aurora_social.midia import envio
    for ext, mime in ((".m4a", "audio/mp4"), (".aac", "audio/aac"),
                      (".mp3", "audio/mpeg")):
        arq = tmp_path / ("a" + ext)
        arq.write_bytes(b"x" * 100)
        assert envio.preparar(str(arq)).mime == mime


def _enquete_chegou(amb, id="M1", maximo=1):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    criacao = E.Message(pollCreationMessage=E.PollCreationMessage(
        name="Qual dia?", selectableOptionsCount=maximo,
        options=[E.PollCreationMessage.Option(optionName=o)
                 for o in ("Sexta", "Sábado", "Domingo")]))
    amb.f["Message"](amb.c, evento(id, criacao))
    return esperar(amb.fila, ev.MensagemNova).mensagem


def test_enquete_recebida_guarda_pergunta_e_opcoes(amb):
    msg = _enquete_chegou(amb, maximo=2)
    e = m.enquete_de(msg)
    assert e["pergunta"] == "Qual dia?"
    assert e["opcoes"] == ["Sexta", "Sábado", "Domingo"] and e["maximo"] == 2
    assert msg.tipo == m.OUTRO and msg.texto == "enquete: Qual dia?"
    assert "3 opções" in m.formatar(msg, m.ESTILO_AUTOR_PRIMEIRO)


def test_voto_de_outra_pessoa_entra_na_contagem(amb):
    import hashlib
    _enquete_chegou(amb)
    amb.c.voto_decifrado = E.PollVoteMessage(selectedOptions=[
        hashlib.sha256("Sábado".encode()).digest()])
    voto = E.Message(pollUpdateMessage=E.PollUpdateMessage(
        pollCreationMessageKey=_chave("M1")))
    amb.f["Message"](amb.c, evento("V1", voto, pushname="Bruno"))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "enquete"
    e = m.enquete_de(a.mensagem)
    assert m.contagens_da_enquete(e) == [0, 1, 0]
    assert m.quem_votou_em(e, 1) and e["meus"] == []
    # a mesma pessoa muda o voto: continua um voto so
    amb.c.voto_decifrado = E.PollVoteMessage(selectedOptions=[
        hashlib.sha256("Sexta".encode()).digest()])
    amb.f["Message"](amb.c, evento("V2", voto, pushname="Bruno"))
    b = esperar(amb.fila, ev.MensagemAtualizada)
    assert m.contagens_da_enquete(m.enquete_de(b.mensagem)) == [1, 0, 0]


def test_voto_que_nao_da_para_decifrar_e_ignorado(amb):
    _enquete_chegou(amb)
    voto = E.Message(pollUpdateMessage=E.PollUpdateMessage(
        pollCreationMessageKey=_chave("M1")))
    amb.f["Message"](amb.c, evento("V1", voto, pushname="Bruno"))
    assert amb.fila.empty() or not isinstance(
        amb.fila.get_nowait(), ev.MensagemAtualizada)


def test_votar_envia_o_voto_e_guarda_o_meu(amb):
    msg = _enquete_chegou(amb)
    amb.p.votar_enquete(msg, [0, 2])
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "enquete" and a.quem == "Você"
    assert m.enquete_de(a.mensagem)["meus"] == [0, 2]
    assert amb.c.votos_montados[-1][:2] == ("M1", ["Sexta", "Domingo"])
    assert amb.c.enviadas[-1][1].HasField("pollUpdateMessage")
    # tirar o voto
    amb.p.votar_enquete(a.mensagem, [])
    b = esperar(amb.fila, ev.MensagemAtualizada)
    assert m.enquete_de(b.mensagem)["meus"] == []


class _VotarEmCanalFalso:
    """A funcao VotarEmEnqueteDeCanal da DLL (ctypes): guarda o que recebeu."""
    argtypes = restype = None

    def __init__(self, resposta=b"ok:V1"):
        self.resposta, self.chamadas = resposta, []

    def __call__(self, uuid, para, servidor_id, hashes):
        self.chamadas.append((para.decode(), servidor_id, hashes.decode()))
        return self.resposta


def _enquete_de_canal_chegou(amb, servidor_id=4321):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    criacao = E.Message(pollCreationMessage=E.PollCreationMessage(
        name="Qual dia?", selectableOptionsCount=1,
        options=[E.PollCreationMessage.Option(optionName=o)
                 for o in ("Sexta", "Sábado", "Domingo")]))
    e = evento("M9", criacao, chat="120363172556943876",
               servidor="newsletter")
    e.Info.ServerID = servidor_id
    amb.f["Message"](amb.c, e)
    return esperar(amb.fila, ev.MensagemNova).mensagem


def test_enquete_de_canal_guarda_o_id_do_servidor(amb):
    msg = _enquete_de_canal_chegou(amb)
    assert m.enquete_de(msg)["servidor_id"] == 4321
    # enquete comum nao guarda
    assert m.enquete_de(_enquete_chegou(amb, id="M2"))["servidor_id"] == 0


def test_votar_em_enquete_de_canal_manda_o_hash_das_opcoes(amb):
    import hashlib
    msg = _enquete_de_canal_chegou(amb)
    voto = _VotarEmCanalFalso()
    amb.c._NewClient__client = types.SimpleNamespace(
        VotarEmEnqueteDeCanal=voto)
    amb.c.uuid = b"u1"
    antes = len(amb.c.enviadas)
    amb.p.votar_enquete(msg, [0, 2])
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "enquete" and m.enquete_de(a.mensagem)["meus"] == [0, 2]
    para, servidor_id, hashes = voto.chamadas[-1]
    assert para == "120363172556943876@newsletter" and servidor_id == 4321
    assert hashes.split(",") == [
        hashlib.sha256(o.encode()).hexdigest() for o in ("Sexta", "Domingo")]
    assert len(amb.c.enviadas) == antes     # nao passou pelo voto cifrado
    # retirar o voto: lista vazia
    amb.p.votar_enquete(a.mensagem, [])
    b = esperar(amb.fila, ev.MensagemAtualizada)
    assert voto.chamadas[-1][2] == "" and m.enquete_de(b.mensagem)["meus"] == []


def test_entrar_no_grupo_da_comunidade_chama_a_dll_e_traduz_a_resposta(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    chamadas = []
    resposta = {"v": b"ok:entrou"}

    def entrar(uuid, comunidade, grupo):
        chamadas.append((comunidade.decode(), grupo.decode()))
        return resposta["v"]
    entrar.argtypes = entrar.restype = None
    amb.c._NewClient__client = types.SimpleNamespace(
        EntrarEmGrupoDaComunidade=entrar)
    amb.c.uuid = b"u1"
    assert amb.p.entrar_no_grupo_da_comunidade(
        "999@g.us", "123@g.us") == "entrou"
    assert chamadas == [("999@g.us", "123@g.us")]
    resposta["v"] = b"ok:pedido"
    assert amb.p.entrar_no_grupo_da_comunidade(
        "999@g.us", "123@g.us") == "pedido"
    resposta["v"] = b"erro:grupo indisponivel"
    with pytest.raises(RuntimeError, match="indisponivel"):
        amb.p.entrar_no_grupo_da_comunidade("999@g.us", "123@g.us")
    # DLL antiga, sem a funcao
    amb.c._NewClient__client = types.SimpleNamespace()
    with pytest.raises(RuntimeError, match="Entre pelo celular"):
        amb.p.entrar_no_grupo_da_comunidade("999@g.us", "123@g.us")


def test_voto_em_canal_com_dll_antiga_avisa(amb):
    msg = _enquete_de_canal_chegou(amb)
    amb.c._NewClient__client = types.SimpleNamespace()
    amb.p.votar_enquete(msg, [0])
    aviso = esperar(amb.fila, ev.Aviso)
    assert "canais" in aviso.texto


def test_voto_em_canal_de_enquete_antiga_sem_id_avisa(amb):
    msg = _enquete_de_canal_chegou(amb, servidor_id=0)
    voto = _VotarEmCanalFalso()
    amb.c._NewClient__client = types.SimpleNamespace(
        VotarEmEnqueteDeCanal=voto)
    amb.c.uuid = b"u1"
    amb.p.votar_enquete(msg, [0])
    aviso = esperar(amb.fila, ev.Aviso)
    assert "número" in aviso.texto and not voto.chamadas


def test_voto_em_canal_recusado_pela_dll_avisa_e_nao_marca(amb):
    msg = _enquete_de_canal_chegou(amb)
    voto = _VotarEmCanalFalso(resposta=b"erro:not connected")
    amb.c._NewClient__client = types.SimpleNamespace(
        VotarEmEnqueteDeCanal=voto)
    amb.c.uuid = b"u1"
    amb.p.votar_enquete(msg, [1])
    aviso = esperar(amb.fila, ev.Aviso)
    assert "voto" in aviso.texto


def test_info_da_enquete_pode_ser_serializada_como_o_neonize_faz():
    # o cliente falso nao serializa; o verdadeiro recusa MessageInfo sem os
    # campos obrigatorios (o voto falhava com EncodeError em 23/10/2026)
    from aurora_social.provedores import whatsapp as w
    jid = w._jid_obj("5551999998888", "s.whatsapp.net")
    info = w.info_da_mensagem(jid, jid, "M1", False, False)
    assert info.ID == "M1" and info.SerializeToString()


def test_criar_enquete_no_whatsapp_envia_e_guarda_a_mensagem(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    amb.p.criar_enquete(cid, "Qual dia?", ["Sexta", "Sábado"], True)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.enviada_daqui and nova.mensagem.tipo == m.OUTRO
    e = m.enquete_de(nova.mensagem)
    assert e["pergunta"] == "Qual dia?" and e["opcoes"] == ["Sexta", "Sábado"]
    assert e["maximo"] == 2
    assert amb.c.enquetes_montadas[-1] == ("Qual dia?", ["Sexta", "Sábado"],
                                           "MULTIPLE")
    assert amb.c.enviadas[-1][1].HasField("pollCreationMessage")
    amb.p.criar_enquete(cid, "Sim ou não?", ["Sim", "Não"], False)
    outra = esperar(amb.fila, ev.MensagemNova)
    assert m.enquete_de(outra.mensagem)["maximo"] == 1
    assert amb.c.enquetes_montadas[-1][2] == "SINGLE"


def test_enviar_localizacao_no_whatsapp(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    amb.p.enviar_localizacao(cid, -30.5, -51.25)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.enviada_daqui and nova.mensagem.tipo == m.OUTRO
    assert "coordenadas -30.50000, -51.25000" in nova.mensagem.texto
    enviada = amb.c.enviadas[-1][1].locationMessage
    assert (enviada.degreesLatitude, enviada.degreesLongitude) == (-30.5, -51.25)


def test_enviar_localizacao_sem_conexao_avisa(amb):
    amb.p.enviar_localizacao("5551@s.whatsapp.net", 1.0, 2.0)
    assert "Não consegui enviar a localização" in esperar(
        amb.fila, ev.Aviso).texto


def test_criar_enquete_sem_conexao_avisa(amb):
    amb.p.criar_enquete("5551@s.whatsapp.net", "Q?", ["A", "B"], False)
    aviso = esperar(amb.fila, ev.Aviso)
    assert "Não consegui criar a enquete" in aviso.texto


def test_consertar_decifrar_voto_poe_o_tratamento_que_faltava():
    class Funcao:
        errcheck = None

    class Go:
        DecryptPollVote = Funcao()
        liberados = []

        def FreeBytesStruct(self, ponteiro):
            self.liberados.append(ponteiro)

    class Cliente:
        _NewClient__client = Go()
    assert wa.consertar_decifrar_voto(Cliente()) is True
    assert Go.DecryptPollVote.errcheck is not None
    assert wa.consertar_decifrar_voto(Cliente()) is False     # so uma vez
    # sem resultado: bytes vazios, e nada a liberar
    assert Go.DecryptPollVote.errcheck(None, None, ()) == b""
    # um cliente sem a biblioteca (os testes) nao quebra
    assert wa.consertar_decifrar_voto(object()) is False


def test_criar_grupo_comunidade_e_canal_no_whatsapp(tmp_path):
    chamadas = []

    def criar_grupo(nome, participantes=(), group_parent=None, **kw):
        chamadas.append((nome, [j_.User for j_ in participantes],
                         bool(group_parent and group_parent.IsParent)))
        return N.GroupInfo(JID=jid("999", "g.us"),
                           GroupName=N.GroupName(Name=nome))
    cliente = types.SimpleNamespace(
        create_group=criar_grupo,
        set_group_topic=lambda j_, ant, novo, t: chamadas.append(
            ("descricao", t)),
        create_newsletter=lambda nome, desc, foto: N.NewsletterMetadata(
            ID=jid("55", "newsletter")))
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    assert p.CRIA == ("grupo", "canal", "comunidade")
    ok, texto, cid = p.criar_conversa(
        "grupo", "Turma", "Sobre", ["+55 51 99999-1111", "12", "@x"])
    assert ok and cid == "999@g.us"
    assert chamadas[0] == ("Turma", ["5551999991111"], False)
    assert ("descricao", "Sobre") in chamadas
    conv = banco.conversas("w1")[0]
    assert (conv.id, conv.nome, conv.tipo) == ("999@g.us", "Turma", "grupo")
    ok, _, cid = p.criar_conversa("comunidade", "Bairro", "",
                                  ["+5551999991111"])
    assert ok and chamadas[-1] == ("Bairro", [], True)   # sem participantes
    ok, _, cid = p.criar_conversa("canal", "Notícias", "Sobre")
    assert ok and cid == "55@newsletter"
    assert any(c.tipo == "canal" for c in banco.conversas("w1"))

    def recusa(*a, **k):
        raise RuntimeError("nome longo")
    cliente.create_group = recusa
    ok, texto, cid = p.criar_conversa("grupo", "X")
    assert not ok and "nome longo" in texto and cid == ""
    banco.fechar()


def test_recibo_de_reproduzida_leva_a_voz_ao_estado_reproduzida(amb):
    cid = "5551988887777@s.whatsapp.net"
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.f["Message"](amb.c, evento("V1", E.Message(
        audioMessage=E.AudioMessage(seconds=3, PTT=True,
                                    mimetype="audio/ogg; codecs=opus")),
        de_mim=True))
    esperar(amb.fila, ev.MensagemNova)
    origem = N.MessageSource(Chat=jid("5551988887777"),
                             Sender=jid("5551988887777"))
    seguidos = []
    for tipo in (1, 4, 6):                  # recebida, aberta, reproduzida
        amb.f["Receipt"](amb.c, N.Receipt(
            MessageSource=origem, MessageIDs=["V1"], Type=tipo,
            Timestamp=TS + tipo))
        seguidos.append(esperar(amb.fila, ev.EstadosMensagens).estado)
    assert seguidos == [m.ENTREGUE, m.LIDA, m.REPRODUZIDA]
    assert amb.banco.mensagem("w1", cid, "V1").estado == m.REPRODUZIDA
    assert [r[1] for r in amb.banco.recibos("w1", cid, "V1")] == [
        "entregue", "lida", "ouvida"]
    # um recibo atrasado nao faz o estado voltar
    amb.f["Receipt"](amb.c, N.Receipt(
        MessageSource=origem, MessageIDs=["V1"], Type=4, Timestamp=TS + 9))
    assert amb.banco.mensagem("w1", cid, "V1").estado == m.REPRODUZIDA


def test_detalhes_dizem_reproduzida_e_a_linha_fala_o_estado():
    x = m.Mensagem("w1", "5551@s.whatsapp.net", "V1", tipo=m.VOZ,
                   minha=True, segundos=4, data=TS, estado=m.REPRODUZIDA)
    texto = m.detalhes(x, "Ana", recibos=[
        ("5551@s.whatsapp.net", "ouvida", TS + 6)])
    assert "Estado: reproduzida" in texto and "Reproduzida a +5551" in texto
    assert "reproduzida" in m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)


def test_erro_de_estado_fora_de_sincronia_numa_notificacao_e_reconhecido():
    texto = ("Failed to sync app state after notification: failed to decode "
             "app state regular_low patches: failed to verify patch v29: "
             "mismatching LTHash")
    assert wa.colecao_fora_de_sincronia(texto) == "regular_low"
    assert wa.colecao_fora_de_sincronia("Failed to pair device") is None
    assert wa.colecao_fora_de_sincronia(
        "failed to decode app state regular_low patches: outro erro") is None


def test_reparo_do_estado_nao_se_repete_antes_do_intervalo(tmp_path):
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    chamadas = []
    p._reparar_colecao = lambda nome, forcar=True: chamadas.append(nome)
    p._reparar_em_segundo_plano("regular_low")
    p._reparar_em_segundo_plano("regular_low")       # logo depois: ignorado
    p._reparar_em_segundo_plano("regular_high")      # outra colecao: vale
    for t in threading.enumerate():
        if t.name == "reparo-estado":
            t.join(2)
    assert sorted(chamadas) == ["regular_high", "regular_low"]
    banco.fechar()


def test_estado_fora_de_sincronia_tenta_de_novo_ate_o_celular_responder(
        tmp_path):
    """O iPhone so manda a copia do estado com o WhatsApp aberto: se nao
    respondeu, o Aurora Social repete o pedido sozinho e registra quando voltar."""
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    p.ESPERA_DA_RECUPERACAO = 0.2
    p.PASSO_DA_RECUPERACAO = 0.05
    p.ESPERA_ENTRE_TENTATIVAS = 0.05
    pedidos, chamadas = [], []

    class Cliente:
        def fetch_app_state(self, nome, full_sync=False):
            chamadas.append((nome, full_sync))
            # volta depois do segundo pedido de copia ao celular
            if len(pedidos) < 2:
                raise RuntimeError("failed to verify patch: mismatching LTHash")

        def request_app_state_recovery(self, nome):
            pedidos.append(nome)
    p.cliente = Cliente()
    assert p._reparar_colecao("regular_low", forcar=False) is False
    for _ in range(100):
        if len(pedidos) >= 2 and not p._em_nova_tentativa:
            break
        time.sleep(0.05)
    assert pedidos == ["regular_low", "regular_low"]
    assert not p._em_nova_tentativa
    banco.fechar()


def test_busca_periodica_do_estado_pula_a_colecao_em_reparo(tmp_path):
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    buscadas = []

    class Cliente:
        def fetch_app_state(self, nome, full_sync=False):
            buscadas.append(nome)
    p.cliente = Cliente()
    p._buscar_mudancas_de_estado()
    assert buscadas == ["regular_low", "regular_high"]
    buscadas.clear()
    p._em_nova_tentativa.add("regular_low")          # esta ja esta em reparo
    p._buscar_mudancas_de_estado()
    assert buscadas == ["regular_high"]
    p._conectada = False                             # desconectada: nao busca
    buscadas.clear()
    p._buscar_mudancas_de_estado()
    assert buscadas == []
    banco.fechar()


def test_nao_marca_as_mensagens_enviadas_como_de_bot(amb):
    # sem isto o neonize poe <bot biz_bot="1"/> e o destinatario ve "IA"
    assert os.environ.get("NEONIZE_BOT_TAG") == "off"


def test_arquitetura_do_processo_corrige_windows_arm(monkeypatch):
    import platform
    from aurora_social.provedores import whatsapp as w
    monkeypatch.setattr(w.sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(platform, "machine", lambda: "ARM64")
    with w.arquitetura_do_processo():
        assert platform.machine() == "AMD64"
    assert platform.machine() == "ARM64"


def test_buscar_mensagens_que_faltam_pede_ao_celular_e_guarda_a_resposta(
        amb, monkeypatch):
    monkeypatch.setattr(wa, "ESPERA_ENTRE_RODADAS", 0)
    pedidos = []
    amb.p.cliente.request_history_sync = (
        lambda chat, id_, meu, hora, n: pedidos.append((id_, n)))
    cid = "5551988887777@s.whatsapp.net"
    assert "não está conectada" in amb.p.buscar_mensagens_que_faltam(cid)
    amb.p._conectada = True
    assert "referência" in amb.p.buscar_mensagens_que_faltam(cid)
    amb.f["Message"](amb.c, evento("H5", E.Message(conversation="atual")))
    esperar(amb.fila, ev.MensagemNova)
    assert amb.p.buscar_mensagens_que_faltam(cid) == ""
    for _ in range(50):
        if pedidos:
            break
        threading.Event().wait(0.1)
    assert pedidos == [("H5", wa.QUANTAS_SOB_DEMANDA)]
    # a resposta (ON_DEMAND): uma mensagem nova e uma que ja existia
    h = H.HistorySync(syncType=wa.SYNC_SOB_DEMANDA, conversations=[
        H.Conversation(ID=cid, unreadCount=9, messages=[
            H.HistorySyncMsg(message=wmi("H4", "perdida", ts=TS - 10)),
            H.HistorySyncMsg(message=wmi("H5", "atual", ts=TS))])])
    amb.f["HistorySync"](amb.c, N.HistorySync(Data=h))
    # a varredura segue para tras: a mais antiga (H4) vira a proxima ancora
    for _ in range(100):
        if len(pedidos) == 2:
            break
        threading.Event().wait(0.05)
    assert pedidos[1] == ("H4", wa.QUANTAS_SOB_DEMANDA)
    vazio = H.HistorySync(syncType=wa.SYNC_SOB_DEMANDA, conversations=[
        H.Conversation(ID=cid, messages=[])])
    amb.f["HistorySync"](amb.c, N.HistorySync(Data=vazio))
    aviso = esperar(amb.fila, ev.Aviso)
    assert aviso.texto == ("Encontrei 1 mensagem que faltava (conferi 2 "
                           "mensagens do celular).")
    ids = [x.id for x in amb.banco.mensagens("w1", cid)]
    assert ids == ["H4", "H5"]
    assert amb.banco.conversas("w1")[0].nao_lidas != 9   # nao mexe nas contas


def test_nomes_de_grupo_esperam_e_tentam_de_novo_quando_o_whatsapp_limita(
        amb, monkeypatch):
    monkeypatch.setattr(wa, "ESPERA_LIMITE", 0)
    monkeypatch.setattr(wa, "PASSO_NOMES_GRUPO", 0)
    amb.p._conectada = True
    chamadas = []

    def info(j):
        chamadas.append(1)
        if len(chamadas) == 1:
            raise RuntimeError("info query returned status 429: "
                               "rate-overlimit")
        return N.GroupInfo(GroupName=N.GroupName(Name="Turma"))
    amb.c.get_group_info = info
    gid = "123@g.us"
    amb.banco.salvar_conversas([m.Conversa("w1", gid, "Grupo", "whatsapp",
                                           "grupo", data=1)])
    amb.p._conversas[gid] = amb.banco.conversas("w1")[0]
    amb.p._buscar_nome_grupo(gid, jid("123", "g.us"))
    for _ in range(100):
        if len(chamadas) >= 2 and amb.p._conversas[gid].nome == "Turma":
            break
        threading.Event().wait(0.05)
    assert len(chamadas) == 2 and amb.p._conversas[gid].nome == "Turma"


def test_o_modulo_de_eventos_tambem_carrega_com_a_arquitetura_do_processo(
        monkeypatch):
    """Windows ARM: o primeiro import do neonize na conexao e o dos eventos;
    fora da arquitetura do processo ele pedia a DLL arm64 (que nao existe)."""
    dentro = []

    @contextlib.contextmanager
    def contexto():
        dentro.append(True)
        yield
        dentro.append(False)
    monkeypatch.setattr(wa, "arquitetura_do_processo", contexto)
    assert wa.eventos_do_neonize().__name__ == "neonize.events"
    assert dentro == [True, False]


def test_arquitetura_do_processo_mostra_amd64_num_windows_arm(monkeypatch):
    monkeypatch.setattr(wa.sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(wa.platform, "machine", lambda: "ARM64")
    with wa.arquitetura_do_processo():
        assert wa.platform.machine() == "AMD64"
    assert wa.platform.machine() == "ARM64"


def test_localizacao_fixa_e_em_tempo_real_mostram_lugar_coordenadas_e_mapa():
    fixa = E.LocationMessage(degreesLatitude=-23.5505, degreesLongitude=-46.6333,
                             name="Praça da Sé", address="Centro, São Paulo",
                             comment="Encontro aqui")
    tipo, texto, *_ = wa.conteudo_de(E.Message(locationMessage=fixa))
    assert tipo == m.OUTRO
    assert texto.split("\n") == [
        "localização: Praça da Sé, Centro, São Paulo", "Encontro aqui",
        "coordenadas -23.55050, -46.63330",
        "https://www.google.com/maps?q=-23.550500,-46.633300"]

    viva = E.LiveLocationMessage(degreesLatitude=1.5, degreesLongitude=2.5,
                                 caption="A caminho")
    texto = wa.conteudo_de(E.Message(liveLocationMessage=viva))[1]
    assert texto.startswith("localização em tempo real\nA caminho\n"
                            "Este é o ponto de quando")
    assert texto.endswith("https://www.google.com/maps?q=1.500000,2.500000")

    sem = wa.conteudo_de(E.Message(locationMessage=E.LocationMessage()))[1]
    assert sem == "localização"


def test_movimento_da_localizacao_ao_vivo_vai_ao_log_sem_coordenadas(
        amb, caplog):
    def viva(lat, seq):
        return E.Message(liveLocationMessage=E.LiveLocationMessage(
            degreesLatitude=lat, degreesLongitude=-51.25, sequenceNumber=seq,
            timeOffset=seq * 10))
    with caplog.at_level(logging.INFO, logger="aurora_social.whatsapp"):
        amb.f["Message"](amb.c, evento("V1", viva(-30.5, 1)))
        amb.f["Message"](amb.c, evento("V2", viva(-30.501, 2)))
        amb.f["Message"](amb.c, evento("V2", viva(-30.502, 3)))
        amb.f["Message"](amb.c, evento("V3", E.Message(conversation="oi")))
    linhas = [r.getMessage() for r in caplog.records
              if "localização ao vivo" in r.getMessage()]
    assert len(linhas) == 3
    assert "movimento=primeira" in linhas[0] and "seq=1 offset=10" in linhas[0]
    assert "movimento=111 m em" in linhas[1] and "repetida=False" in linhas[1]
    assert "repetida=True" in linhas[2]
    assert "30.5" not in caplog.text and "51.25" not in caplog.text


def _pedir_historico_de_teste(amb, monkeypatch, espera):
    monkeypatch.setattr(wa, "ESPERA_DO_HISTORICO", espera)
    amb.p.cliente.request_history_sync = lambda chat, id_, meu, hora, n: None
    cid = "5551988887777@s.whatsapp.net"
    amb.p._conectada = True
    amb.f["Message"](amb.c, evento("H5", E.Message(conversation="atual")))
    esperar(amb.fila, ev.MensagemNova)
    assert amb.p.buscar_mensagens_que_faltam(cid) == ""
    return cid


def test_celular_que_nao_responde_ao_pedido_de_historico_e_avisado(
        amb, monkeypatch):
    _pedir_historico_de_teste(amb, monkeypatch, 0.2)
    aviso = esperar(amb.fila, ev.Aviso)
    assert "não respondeu" in aviso.texto
    assert amb.p._pedidos_de_historico == 0


def test_resposta_do_historico_cancela_o_aviso_de_sem_resposta(
        amb, monkeypatch):
    cid = _pedir_historico_de_teste(amb, monkeypatch, 0.5)
    for _ in range(50):
        if amb.p._relogios_de_historico:
            break
        threading.Event().wait(0.05)
    h = H.HistorySync(syncType=wa.SYNC_SOB_DEMANDA, conversations=[
        H.Conversation(ID=cid, messages=[
            H.HistorySyncMsg(message=wmi("H5", "atual", ts=TS))])])
    amb.f["HistorySync"](amb.c, N.HistorySync(Data=h))
    assert esperar(amb.fila, ev.Aviso).texto.startswith(
        "O celular não tem mensagens que faltem aqui")
    threading.Event().wait(0.8)
    assert amb.fila.empty() or "não respondeu" not in str(
        getattr(amb.fila.queue[0], "texto", ""))


def test_resposta_do_historico_que_falha_ainda_avisa(amb, monkeypatch):
    cid = _pedir_historico_de_teste(amb, monkeypatch, 30)
    for _ in range(50):
        if amb.p._relogios_de_historico:
            break
        threading.Event().wait(0.05)

    def quebra(dados):
        raise RuntimeError("falhou")
    monkeypatch.setattr(amb.p, "_guardar_sob_demanda", quebra)
    h = H.HistorySync(syncType=wa.SYNC_SOB_DEMANDA, conversations=[
        H.Conversation(ID=cid, messages=[])])
    amb.f["HistorySync"](amb.c, N.HistorySync(Data=h))
    assert "não consegui ler" in esperar(amb.fila, ev.Aviso).texto


def test_historico_nao_consulta_a_rede_para_nomes_de_mencoes(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    consultas = []
    amb.c.get_user_info = lambda *jids: consultas.append(jids) or []
    amb.p._aprender_do_grupo = lambda g: consultas.append(g)

    def mensagem(numero):
        x = m.Mensagem("w1", "1203@g.us", "H" + numero, data=TS,
                       texto="oi @" + numero)
        m.guardar_extras(x, [], [], [{"jid": numero + "@s.whatsapp.net"}],
                         [], None)
        return x
    amb.p._enriquecer_mencoes(mensagem("5551900000001"), rede=False)
    assert consultas == []
    amb.p._enriquecer_mencoes(mensagem("5551900000002"), rede=True)
    assert consultas                              # ao vivo continua consultando


def _conversa_so_com_telefone(amb, usuario="5551900001111"):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = usuario + "@s.whatsapp.net"
    conv = m.Conversa("w1", cid, "+" + usuario, "whatsapp", "privada", data=1)
    amb.banco.salvar_conversas([conv])
    amb.p._conversas[cid] = conv
    return cid, conv


def test_completar_nome_acha_o_perfil_no_cadastro_de_contatos(amb):
    cid, conv = _conversa_so_com_telefone(amb)
    amb.c.outros = {"5551900001111": dict(PushName="Carla do Perfil")}
    assert amb.p.completar_nome(cid) == "Carla do Perfil"
    assert conv.nome == "Carla do Perfil"
    assert amb.banco.conversas("w1")[0].nome == "Carla do Perfil"
    nomes = []
    while "Carla do Perfil" not in nomes:
        nomes = [c.nome for c in esperar(
            amb.fila, ev.ConversasAtualizadas).conversas]


def test_completar_nome_procura_nos_participantes_dos_grupos(amb):
    cid, conv = _conversa_so_com_telefone(amb, "5551900002222")
    amb.c.grupos = [N.GroupInfo(
        JID=jid("123", "g.us"), GroupName=N.GroupName(Name="Turma"),
        Participants=[N.GroupParticipant(
            JID=jid("5551900002222"), DisplayName="Beto do Grupo")])]
    assert amb.p.completar_nome(cid) == "Beto do Grupo"
    assert conv.nome == "Beto do Grupo"


def test_completar_nome_nao_mexe_em_quem_ja_tem_nome_e_so_busca_a_cada_10_min(
        amb):
    cid, conv = _conversa_so_com_telefone(amb, "5551900003333")
    assert amb.p.completar_nome(cid) == ""          # nada achado
    assert conv.nome == "+5551900003333"
    amb.c.outros = {"5551900003333": dict(PushName="Dani")}
    assert amb.p.completar_nome(cid) == ""          # muito cedo para repetir
    amb.p._nomes_completados[cid] -= 700
    assert amb.p.completar_nome(cid) == "Dani"
    assert amb.p.completar_nome(cid) == ""          # ja tem nome
    amb.c.grupos = None                              # sem rede: nao quebra
    outro, _ = ("5551900004444@s.whatsapp.net", None)
    amb.p._conversas[outro] = m.Conversa("w1", outro, "+5551900004444",
                                         "whatsapp", "privada", data=1)
    assert amb.p.completar_nome(outro) == ""


def test_detalhes_do_contato_trazem_o_recado_ou_dizem_que_nao_veio(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551900005555@s.whatsapp.net"

    def com_recado(*jids):
        return [N.GetUserInfoSingleReturnFunction(
            JID=jids[0], UserInfo=N.UserInfo(Status="Ocupado, falo depois"))]
    amb.c.get_user_info = com_recado
    dados = amb.p.dados_do_contato(cid)
    assert dados["recado"] == "Ocupado, falo depois"
    assert dados["recado_consultado"]

    amb.c.get_user_info = lambda *jids: [N.GetUserInfoSingleReturnFunction(
        JID=jids[0], UserInfo=N.UserInfo())]
    dados = amb.p.dados_do_contato(cid)
    assert "recado" not in dados and dados["recado_consultado"]

    amb.c.get_user_info = lambda *jids: []
    assert "recado_consultado" not in amb.p.dados_do_contato(cid)


def test_recado_so_com_espacos_ou_invisiveis_conta_como_vazio():
    assert wa.recado_visivel("  Ocupado \n") == "Ocupado"
    assert wa.recado_visivel(" ") == ""
    assert wa.recado_visivel("‎ ​⠀") == ""
    assert wa.recado_visivel("") == "" and wa.recado_visivel(None) == ""


def test_ler_contatos_antes_da_dll_registrar_o_cliente_nao_derruba_o_programa(
        amb):
    """A DLL derruba o processo (nil pointer em Go) se o cadastro de contatos
    for lido antes de ela registrar o cliente; aqui vira um erro comum."""
    lidos = []
    amb.c.contact = types.SimpleNamespace(
        get_contact=lambda j: lidos.append(j) or N.ContactInfo())
    amb.p._go_pronto.clear()
    with pytest.raises(RuntimeError):
        amb.p._contatos()
    nome = amb.p._nome_contato(jid("5551900009999"))
    assert nome == "+5551900009999" and lidos == []
    amb.f["Connected"](amb.c, N.Connected())     # o primeiro aviso prova
    esperar(amb.fila, ev.ContaPronta)
    amb.p._nome_contato(jid("5551900009999"))
    assert lidos


# ----------------------------------------- varredura para tras (historico)
def _resposta_de_historico(cid, ids_e_horas):
    return N.HistorySync(Data=H.HistorySync(
        syncType=wa.SYNC_SOB_DEMANDA, conversations=[
            H.Conversation(ID=cid, messages=[
                H.HistorySyncMsg(message=wmi(i, "texto " + i, ts=ts))
                for i, ts in ids_e_horas])]))


def _preparar_varredura(amb, monkeypatch, local=("L5",), maximo=60):
    """Conversa com `local` guardado (a ultima e a ancora) e um celular de
    mentira que so anota os pedidos."""
    monkeypatch.setattr(wa, "ESPERA_ENTRE_RODADAS", 0)
    monkeypatch.setattr(wa, "RODADAS_MAXIMAS", maximo)
    pedidos = []
    amb.c.request_history_sync = (
        lambda chat, id_, meu, hora, n: pedidos.append(id_))
    amb.p._conectada = True
    cid = "5551988887777@s.whatsapp.net"
    for k, i in enumerate(local):
        amb.f["Message"](amb.c, evento(i, E.Message(conversation="x"),
                                       ts=TS + k))
        esperar(amb.fila, ev.MensagemNova)
    return cid, pedidos


def _esperar_pedidos(pedidos, n):
    for _ in range(200):
        if len(pedidos) >= n:
            return
        threading.Event().wait(0.02)
    raise AssertionError("o pedido %d nao saiu: %r" % (n, pedidos))


def _ultimo_aviso(amb):
    ultimo = None
    for _ in range(100):
        try:
            e = amb.fila.get(timeout=0.05)
        except queue.Empty:
            if ultimo is not None:
                return ultimo
            continue
        if isinstance(e, ev.Aviso):
            ultimo = e
    return ultimo


def test_varredura_pede_para_tras_ate_o_celular_nao_ter_mais_nada(
        amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L5",))
    assert amb.p.buscar_mensagens_que_faltam(cid) == ""
    assert "Já estou" in amb.p.buscar_mensagens_que_faltam(cid)
    _esperar_pedidos(pedidos, 1)
    # rodada 1: duas novas; a mais antiga (A1) e a proxima ancora
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("A2", TS - 5), ("A1", TS - 10)]))
    _esperar_pedidos(pedidos, 2)
    assert pedidos == ["L5", "A1"]
    # rodada 2: mais uma nova
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("B1", TS - 20)]))
    _esperar_pedidos(pedidos, 3)
    assert pedidos[2] == "B1"
    # rodada 3: o celular nao tem mais nada
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, []))
    aviso = _ultimo_aviso(amb)
    assert aviso.texto == ("Encontrei 3 mensagens que faltavam (conferi 3 "
                           "mensagens do celular).")
    assert [x.id for x in amb.banco.mensagens("w1", cid)] == [
        "B1", "A1", "A2", "L5"]
    assert cid not in amb.p._varreduras


def test_varredura_para_quando_ja_cobriu_o_que_havia_e_nada_e_novo(
        amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L4", "L5"))
    amb.p.buscar_mensagens_que_faltam(cid)
    _esperar_pedidos(pedidos, 1)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("L3x", TS - 50), ("L2x", TS - 60)]))
    _esperar_pedidos(pedidos, 2)       # ha novas: continua
    # a segunda rodada so traz o que ja temos, e mais antigo que o guardado
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("L3x", TS - 50)]))
    aviso = _ultimo_aviso(amb)
    assert aviso.texto == ("Encontrei 2 mensagens que faltavam (conferi 3 "
                           "mensagens do celular).")
    assert len(pedidos) == 2


def test_varredura_nao_entra_em_laco_e_respeita_o_limite(amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L5",), maximo=2)
    amb.p.buscar_mensagens_que_faltam(cid)
    _esperar_pedidos(pedidos, 1)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("A1", TS - 10)]))
    _esperar_pedidos(pedidos, 2)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("B1", TS - 20)]))
    aviso = _ultimo_aviso(amb)
    assert "limite de 2 rodadas" in aviso.texto and len(pedidos) == 2
    # resposta que repete a propria ancora: para sem pedir de novo
    cid2, pedidos2 = pedidos, None
    amb.p.buscar_mensagens_que_faltam(cid)
    _esperar_pedidos(pedidos, 3)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("L5", TS)]))
    aviso = _ultimo_aviso(amb)
    assert aviso.texto.startswith("O celular não tem mensagens que faltem")
    assert len(pedidos) == 3


def test_varredura_que_perde_a_resposta_no_meio_diz_o_que_achou(
        amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L5",))
    monkeypatch.setattr(wa, "ESPERA_DO_HISTORICO", 0.3)
    amb.p.buscar_mensagens_que_faltam(cid)
    _esperar_pedidos(pedidos, 1)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, [("A1", TS - 10)]))
    _esperar_pedidos(pedidos, 2)       # a rodada 2 nunca recebe resposta
    aviso = _ultimo_aviso(amb)
    assert "parou de responder" in aviso.texto
    assert "encontrei 1 mensagem que faltava" in aviso.texto
    assert cid not in amb.p._varreduras


# ------------------ busca sozinha ao reconectar (mensagens atrasadas)
def _reconectar_com_atrasadas(amb, monkeypatch, antes=("OLD", TS - 3600),
                              entregues=(("NEW1", TS), ("NEW2", TS + 5))):
    """Conversa com uma mensagem antiga guardada; a conta reconecta e o
    WhatsApp entrega so as `entregues` na sincronia."""
    monkeypatch.setattr(wa, "ESPERA_ENTRE_RODADAS", 0)
    cid = "5551988887777@s.whatsapp.net"
    if antes:
        amb.f["Message"](amb.c, evento(antes[0], E.Message(conversation="x"),
                                       ts=antes[1]))
        esperar(amb.fila, ev.MensagemNova)
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    pedidos = []
    amb.c.request_history_sync = (
        lambda chat, id_, meu, hora, n: pedidos.append(id_))
    for i, ts in entregues:
        amb.f["Message"](amb.c, evento(i, E.Message(conversation="y"), ts=ts))
        esperar(amb.fila, ev.MensagemNova)
    amb.f["OfflineSyncCompleted"](amb.c, N.OfflineSyncCompleted(Count=2))
    return cid, pedidos


def test_ao_reconectar_busca_sozinha_o_buraco_antes_da_mais_antiga_entregue(
        amb, monkeypatch):
    cid, pedidos = _reconectar_com_atrasadas(amb, monkeypatch)
    _esperar_pedidos(pedidos, 1)
    assert pedidos == ["NEW1"]           # a mais antiga entregue, nao a mais nova
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("G2", TS - 10), ("G1", TS - 20)]))
    _esperar_pedidos(pedidos, 2)
    assert pedidos[1] == "G1"
    # a rodada seguinte so traz o que ja havia: o buraco acabou
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("OLD", TS - 3600)]))
    aviso = None
    for _ in range(100):
        try:
            e = amb.fila.get(timeout=0.05)
        except queue.Empty:
            continue
        if isinstance(e, ev.Aviso) and \
                e.texto.startswith("Busca automática:"):
            aviso = e
            break
    assert aviso is not None
    assert aviso.texto.startswith("Busca automática: encontrei 2 mensagens")
    assert len(pedidos) == 2 and not amb.p._varreduras
    fim = None
    for _ in range(100):
        try:
            e = amb.fila.get(timeout=0.05)
        except queue.Empty:
            continue
        if isinstance(e, ev.Aviso) and "concluída" in e.texto:
            fim = e
            break
    assert fim is not None and "encontrei 2 mensagens" in fim.texto
    ids = [x.id for x in amb.banco.mensagens("w1", cid)]
    assert ids == ["OLD", "G1", "G2", "NEW1", "NEW2"]


def test_busca_sozinha_e_silenciosa_quando_nao_acha_nada(amb, monkeypatch):
    cid, pedidos = _reconectar_com_atrasadas(amb, monkeypatch)
    _esperar_pedidos(pedidos, 1)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("OLD", TS - 3600)]))
    for _ in range(30):
        threading.Event().wait(0.02)
    avisos = []
    while not amb.fila.empty():
        e = amb.fila.get_nowait()
        if isinstance(e, ev.Aviso):
            avisos.append(e.texto)
    # sem achados nao ha aviso por conversa, mas o fim da busca e anunciado
    assert not [a for a in avisos if "encontrei" in a or "celular" in a]
    assert any(a.startswith("Busca automática concluída em 1 conversa: não "
                            "faltava nenhuma mensagem") for a in avisos)
    assert len(pedidos) == 1 and not amb.p._varreduras


def test_busca_sozinha_nao_roda_sem_buraco_nem_sem_a_opcao(
        amb, monkeypatch):
    # a mensagem entregue vem logo depois da guardada: nao ha buraco
    cid, pedidos = _reconectar_com_atrasadas(
        amb, monkeypatch, antes=("OLD", TS - 10),
        entregues=(("NEW1", TS), ("NEW2", TS + 5)))
    threading.Event().wait(0.3)
    assert pedidos == []
    # conversa nova (nada guardado antes): tambem nao
    nova = "5551900009999@s.whatsapp.net"
    amb.p._ancoras_da_sincronia = {nova: ("Z", False, "", TS)}
    amb.p._agendar_varreduras_automaticas()
    threading.Event().wait(0.3)
    assert pedidos == []


def test_fila_offline_anunciada_pelo_whatsapp_fica_no_log(amb, caplog):
    import logging
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    with caplog.at_level(logging.INFO, logger="aurora_social.whatsapp"):
        amb.f["OfflineSyncPreview"](amb.c, N.OfflineSyncPreview(
            Total=900, AppDataChanges=3, Message=750, Notifications=100,
            Receipts=47))
        amb.f["Message"](amb.c, evento("P1", E.Message(conversation="a")))
        esperar(amb.fila, ev.MensagemNova)
        amb.f["OfflineSyncCompleted"](amb.c, N.OfflineSyncCompleted(Count=1))
        esperar(amb.fila, ev.SincronizacaoConcluida)
    texto = caplog.text
    assert "fila do WhatsApp para este aparelho: 900 itens (750 mensagens" \
        in texto
    assert "1 mensagens recebidas; o WhatsApp anunciou 750 e contou 1" in texto


def test_enviar_um_contato_no_whatsapp(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    amb.p.enviar_contatos(cid, [("Ana; Souza", "+5551999998888")])
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.enviada_daqui and nova.mensagem.tipo == m.OUTRO
    assert nova.mensagem.texto == "contato: Ana; Souza, +5551999998888"
    enviada = amb.c.enviadas[-1][1].contactMessage
    assert enviada.displayName == "Ana; Souza"
    assert "FN:Ana\\; Souza\n" in enviada.vcard
    assert wa.telefones_do_vcard(enviada.vcard) == [
        ("+5551999998888", "5551999998888@s.whatsapp.net")]
    assert m.extras_de(nova.mensagem)["mencoes"][0]["id"] == \
        "5551999998888@s.whatsapp.net"


def test_enviar_varios_contatos_no_whatsapp(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.enviar_contatos("5551988887777@s.whatsapp.net", [
        ("Ana", "+5551999998888"), ("Bia", "+5551977776666")])
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.texto.startswith("2 contatos: Ana, +5551999998888")
    enviada = amb.c.enviadas[-1][1].contactsArrayMessage
    assert [c.displayName for c in enviada.contacts] == ["Ana", "Bia"]


def test_contato_em_conversa_temporaria_leva_o_prazo():
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    um = Message()
    um.contactMessage.displayName = "Ana"
    assert wa.com_expiracao(um, 60).contactMessage.contextInfo.expiration == 60
    varios = Message()
    varios.contactsArrayMessage.displayName = "2 contatos"
    assert wa.com_expiracao(
        varios, 60).contactsArrayMessage.contextInfo.expiration == 60


def test_enviar_contatos_sem_conexao_avisa(amb):
    amb.p.enviar_contatos("5551@s.whatsapp.net", [("Ana", "+5551999998888")])
    assert "Não consegui enviar o contato" in esperar(
        amb.fila, ev.Aviso).texto


def test_fixar_no_whatsapp_e_o_limite_de_tres(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551999990000@s.whatsapp.net"
    msgs = [m.Mensagem(amb.p.conta.id, cid, "F%d" % i, data=float(i + 1),
                       texto="t") for i in range(4)]
    amb.p.banco.salvar_mensagens(msgs)
    amb.p.fixar_mensagem(msgs[0], True, 604800)
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert (a.motivo, a.quem) == ("fixada", "Você") and m.fixada_agora(a.mensagem)
    enviada = amb.c.enviadas[-1][1]
    assert enviada.pinInChatMessage.key.ID == "F0"
    assert enviada.pinInChatMessage.type == enviada.pinInChatMessage.PIN_FOR_ALL
    assert enviada.messageContextInfo.messageAddOnDurationInSecs == 604800
    for i in (1, 2, 3):
        amb.p._marcar_fixada(cid, "F%d" % i, True, 604800, 1000.0 * i + 2e9, "Ana")
    guardadas = {x.id for x in amb.p.banco.mensagens_fixadas(amb.p.conta.id, cid)}
    assert guardadas == {"F1", "F2", "F3"}
    amb.p.fixar_mensagem(msgs[1], False)
    while True:
        b = esperar(amb.fila, ev.MensagemAtualizada)
        if b.quem == "Você":
            break
    assert not m.fixada_agora(b.mensagem)
    assert amb.c.enviadas[-1][1].pinInChatMessage.type == \
        E.PinInChatMessage.UNPIN_FOR_ALL


def test_fixacao_recebida_nao_vira_mensagem(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    alvo = _recebida(amb, "P1", "fixe-me") if "_recebida" in globals() else None
    if alvo is None:
        amb.f["Message"](amb.c, evento("P1", E.Message(conversation="fixe-me")))
        alvo = esperar(amb.fila, ev.MensagemNova).mensagem
    pino = E.Message(
        pinInChatMessage=E.PinInChatMessage(
            key=_chave("P1"), type=E.PinInChatMessage.PIN_FOR_ALL,
            senderTimestampMS=int(time.time() * 1000)),
        messageContextInfo=E.MessageContextInfo(
            messageAddOnDurationInSecs=86400))
    amb.f["Message"](amb.c, evento("P2", pino))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    assert a.motivo == "fixada" and a.mensagem.id == alvo.id
    assert m.fixada_agora(a.mensagem)
    assert m.extras_de(a.mensagem)["fixada_ate"] > time.time()



def _antigas_preparadas(amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L4", "L5"))
    assert amb.p.buscar_mais_antigas(cid, 100) == ""
    assert "Já estou" in amb.p.buscar_mais_antigas(cid, 100)
    _esperar_pedidos(pedidos, 1)
    assert pedidos == ["L4"]          # a partir da mais antiga guardada
    return cid, pedidos


def test_mais_antigas_faz_uma_rodada_e_responde(amb, monkeypatch):
    cid, pedidos = _antigas_preparadas(amb, monkeypatch)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(
        cid, [("V2", TS - 500), ("V1", TS - 510)]))
    fim = esperar(amb.fila, ev.MaisAntigas)
    assert (fim.conversa_id, fim.novas, fim.texto) == (cid, 2, "")
    assert len(pedidos) == 1 and cid not in amb.p._varreduras
    assert amb.banco.mensagem_mais_antiga("w1", cid).id == "V1"


def test_mais_antigas_sem_nada_no_celular_diz_o_motivo(amb, monkeypatch):
    cid, _ = _antigas_preparadas(amb, monkeypatch)
    amb.f["HistorySync"](amb.c, _resposta_de_historico(cid, []))
    fim = esperar(amb.fila, ev.MaisAntigas)
    assert fim.novas == 0 and "não tem mensagens mais antigas" in fim.texto


def test_mais_antigas_sem_resposta_do_celular_avisa(amb, monkeypatch):
    monkeypatch.setattr(wa, "ESPERA_DO_HISTORICO", 0.05)
    cid, _ = _antigas_preparadas(amb, monkeypatch)
    fim = esperar(amb.fila, ev.MaisAntigas)
    assert fim.novas == 0 and "não respondeu" in fim.texto
    assert cid not in amb.p._varreduras


def test_mais_antigas_com_o_celular_sem_decifrar_explica_o_defeito(
        amb, monkeypatch):
    monkeypatch.setattr(wa, "ESPERA_DO_HISTORICO", 0.2)
    amb.c.get_me = lambda: types.SimpleNamespace(
        JID=types.SimpleNamespace(User="5500"),
        LID=types.SimpleNamespace(User="77"))
    cid, _ = _antigas_preparadas(amb, monkeypatch)
    # reenvio pedido por outra conversa nao conta; o do meu numero, sim
    alheio = types.SimpleNamespace(IsFromMe=True,
                                   Chat=types.SimpleNamespace(User="5599"))
    amb.p._anotar_reenvio(alheio)
    assert amb.p._celular_pediu_reenvio_em == 0.0
    meu = types.SimpleNamespace(IsFromMe=True,
                                Chat=types.SimpleNamespace(User="77"))
    amb.p._anotar_reenvio(meu)
    fim = esperar(amb.fila, ev.MaisAntigas)
    assert fim.novas == 0 and fim.texto == wa.TEXTO_SESSAO_COM_DEFEITO


def test_mais_antigas_com_a_conta_desconectada_nao_pede(amb, monkeypatch):
    cid, pedidos = _preparar_varredura(amb, monkeypatch, ("L5",))
    amb.p._conectada = False
    assert "não está conectada" in amb.p.buscar_mais_antigas(cid, 100)
    assert pedidos == []


class _CelularFalso:
    """A DLL com o pedido de midia: responde o que o teste mandar."""

    def __init__(self, respostas, expirada=True):
        self.respostas = list(respostas)
        self.pedidos, self.cancelados, self.baixados = [], [], []
        self.expirada = expirada
        self.tem = types.SimpleNamespace(
            MediaRetryStart=lambda *a: self._inicio(*a),
            MediaRetryWait=lambda *a: self._espera(*a),
            MediaRetryCancel=lambda u, i: self.cancelados.append(i))
        self.uuid = b"u1"

    def _inicio(self, uuid, chat, remetente, idm, minha, chave, tamanho):
        self.pedidos.append((uuid, chat, remetente, idm, minha, chave))
        return b""

    def _espera(self, uuid, idm, ms):
        return self.respostas.pop(0) if self.respostas else b""

    def tem_transferencias(self):
        return False

    def get_me(self):
        return types.SimpleNamespace(
            JID=types.SimpleNamespace(User="5500", Server="s.whatsapp.net"))

    def download_any(self, mensagem, caminho):
        self.baixados.append(mensagem.imageMessage)
        if mensagem.imageMessage.URL and self.expirada:
            raise RuntimeError("download failed with status code 410")
        with open(caminho, "wb") as f:
            f.write(b"foto")


def _com_midia_expirada(tmp_path, cel, cid="5551@s.whatsapp.net", **extras):
    banco = Banco(str(tmp_path / "s.db"))
    avisos = []
    b = ev.Barramento()
    b.ouvir(lambda e: avisos.append(e) if isinstance(e, ev.Aviso) else None)
    p = wa.ProvedorWhatsApp(m.Conta("w1", "whatsapp"), b, banco,
                            pasta_sessoes=str(tmp_path),
                            fabrica_cliente=ClienteFalso)
    cel._NewClient__client = cel.tem
    p.cliente, p._conectada = cel, True
    ficha = E.Message(imageMessage=E.ImageMessage(
        URL="https://velho", directPath="/velho", mediaKey=b"chave",
        mimetype="image/jpeg")).SerializeToString()
    banco.salvar_fichas([("w1", cid, "M1", ficha)])
    msg = m.Mensagem("w1", cid, "M1", tipo=m.FOTO, **extras)
    return p, msg, banco, avisos


def test_midia_expirada_e_pedida_ao_celular(tmp_path):
    cel = _CelularFalso([b"", b"ok:/novo"])
    p, msg, banco, avisos = _com_midia_expirada(tmp_path, cel)
    caminho = p.baixar_arquivo(msg, str(tmp_path / "foto"), lambda v: None,
                               lambda: False)
    assert open(caminho, "rb").read() == b"foto"
    assert cel.pedidos == [(b"u1", b"5551@s.whatsapp.net",
                            b"5551@s.whatsapp.net", b"M1", 0, b"chave")]
    assert len(avisos) == 1 and "Pedindo ao celular" in avisos[0].texto
    # a ficha guarda o caminho novo, sem o endereco velho
    guardada = E.Message.FromString(banco.ficha("w1", msg.conversa_id, "M1"))
    assert guardada.imageMessage.directPath == "/novo"
    assert not guardada.imageMessage.URL
    assert guardada.imageMessage.mediaKey == b"chave"


def test_pedido_em_grupo_diz_quem_enviou(tmp_path):
    cel = _CelularFalso([b"ok:/novo"])
    p, msg, _, _ = _com_midia_expirada(
        tmp_path, cel, "9@g.us", remetente="5552:7@s.whatsapp.net")
    p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None, lambda: False)
    assert cel.pedidos[0][1:3] == (b"9@g.us", b"5552@s.whatsapp.net")


def test_midia_que_nao_expirou_nao_incomoda_o_celular(tmp_path):
    cel = _CelularFalso([], expirada=False)
    p, msg, _, _ = _com_midia_expirada(tmp_path, cel)
    p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None, lambda: False)
    assert cel.pedidos == []
    assert wa.midia_expirou("download failed with status code 404")
    assert not wa.midia_expirou("download failed with status code 500")
    assert not wa.midia_expirou("connection reset")


def test_celular_sem_a_midia_ou_cancelado(tmp_path):
    cel = _CelularFalso([b"sem_midia"])
    p, msg, _, _ = _com_midia_expirada(tmp_path, cel)
    with pytest.raises(wa.MidiaForaDoCelular, match="não a tem mais"):
        p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None,
                         lambda: False)
    assert p._celular_mudo_ate == 0.0       # ele respondeu
    # cancelado durante a espera: sem esperar a resposta
    cel = _CelularFalso([])
    p.cliente = cel
    cel._NewClient__client = cel.tem
    vezes = []

    def cancelado():
        vezes.append(1)
        return len(vezes) > 2
    with pytest.raises(wa.DownloadCancelado):
        p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None, cancelado)
    assert cel.cancelados == [b"M1"]


def test_celular_que_nao_responde_pausa_os_pedidos(tmp_path, monkeypatch):
    monkeypatch.setattr(wa, "ESPERA_DO_CELULAR", 0)
    cel = _CelularFalso([])
    p, msg, _, _ = _com_midia_expirada(tmp_path, cel)
    with pytest.raises(wa.CelularSemResposta, match="não respondeu"):
        p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None,
                         lambda: False)
    assert cel.cancelados == [b"M1"] and p._celular_mudo_ate > time.time()
    # o proximo do lote nem pergunta
    with pytest.raises(wa.CelularSemResposta, match="não respondeu"):
        p.baixar_arquivo(msg, str(tmp_path / "f"), lambda v: None,
                         lambda: False)
    assert len(cel.pedidos) == 1


def test_comunidade_vem_dos_dados_do_grupo(amb):
    cid = "120363@g.us"
    conv = m.Conversa("w1", cid, "Turma", "whatsapp", "grupo")
    amb.p._conversas[cid] = conv
    amb.banco.salvar_conversas([conv])
    amb.c.grupos = [N.GroupInfo(
        JID=jid("120363", "g.us"), GroupName=N.GroupName(Name="Turma"),
        GroupLinkedParent=N.GroupLinkedParent(
            LinkedParentJID=jid("999", "g.us")))]
    amb.p._conectada = True
    amb.p._atualizar_nomes_de_grupos()
    assert conv.comunidade is True
    salvas = {c.id: c for c in amb.banco.conversas("w1")}
    assert salvas[cid].comunidade
    amb.c.grupos = [N.GroupInfo(JID=jid("120363", "g.us"),
                                GroupName=N.GroupName(Name="Turma"))]
    amb.p._atualizar_nomes_de_grupos()
    assert conv.comunidade is False


def test_grupo_da_conta_sem_mensagem_ganha_conversa(amb):
    avisos = jid("111", "g.us")
    amb.c.grupos = [
        N.GroupInfo(JID=avisos, GroupName=N.GroupName(Name="Avisos"),
                    GroupLinkedParent=N.GroupLinkedParent(
                        LinkedParentJID=jid("999", "g.us"))),
        N.GroupInfo(JID=jid("999", "g.us"),
                    GroupName=N.GroupName(Name="Comunidade"),
                    GroupParent=N.GroupParent(IsParent=True))]
    amb.p._conectada = True
    amb.p._atualizar_nomes_de_grupos()
    conv = amb.p._conversas["111@g.us"]
    assert conv.nome == "Avisos" and conv.tipo == "grupo" and conv.comunidade
    assert "999@g.us" not in amb.p._conversas        # o contêiner não é conversa
    assert "111@g.us" in {c.id for c in amb.banco.conversas("w1")}


def test_opcao_desligada_nao_cria_conversa_de_grupo(amb):
    wa.config.Config().set("conversas_dos_grupos_da_conta", False)
    amb.c.grupos = [N.GroupInfo(JID=jid("111", "g.us"),
                                GroupName=N.GroupName(Name="Avisos"))]
    amb.p._conectada = True
    amb.p._atualizar_nomes_de_grupos()
    assert "111@g.us" not in amb.p._conversas


def test_enviar_texto_com_all_menciona_todos_do_grupo(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.enviar_texto("120363@g.us", "@All reunião às 8")
    esperar(amb.fila, ev.MensagemNova)
    ext = amb.c.enviadas[-1][1].extendedTextMessage
    assert ext.text == "@all reunião às 8"
    assert ext.contextInfo.nonJIDMentions == 1
    assert list(ext.contextInfo.mentionedJID) == []


def test_all_junto_com_mencao_e_em_resposta(amb):
    p = amb.p
    msg = p._mensagem_de_texto("120363@g.us", "@all e @Ana", "", mencoes=[
        {"id": "5552@s.whatsapp.net", "nome": "Ana"}])
    ctx = msg.extendedTextMessage.contextInfo
    assert ctx.nonJIDMentions == 1
    assert list(ctx.mentionedJID) == ["5552@s.whatsapp.net"]
    resp = p._mensagem_de_texto("120363@g.us", "@all olhem", "P1")
    assert resp.extendedTextMessage.contextInfo.nonJIDMentions == 1


def test_all_fora_de_grupo_e_texto_comum(amb):
    msg = amb.p._mensagem_de_texto("5551999990000@s.whatsapp.net", "@all oi",
                                   "")
    assert msg.conversation == "@all oi"


def test_legenda_com_all_menciona_todos(amb):
    legenda, ctx = amb.p._contexto_da_midia("120363@g.us", "veja @all", "",
                                            None)
    assert legenda == "veja @all" and ctx.nonJIDMentions == 1
    _, nada = amb.p._contexto_da_midia("120363@g.us", "veja", "", None)
    assert nada is None


def test_all_recebido_cita_voce(amb):
    x = m.Mensagem(amb.p.conta.id, "120363@g.us", "R1", autor="Ana",
                   texto="@all reunião às 8")
    assert amb.p._cita_voce(x)
    x.texto = "mail@all.com"
    assert not amb.p._cita_voce(x)


def test_conversa_de_grupo_nao_pergunta_numero_de_lid(amb):
    # cada exclusao em grupo gravava "sem número para um endereço LID"
    perguntas = []
    amb.c.get_pn_from_lid = lambda j: perguntas.append(j) or jid("5551")
    amb.p._conectada = True
    assert amb.p._id_da_conversa(jid("120363", "g.us")) == "120363@g.us"
    assert amb.p._id_da_conversa(jid("5551")) == "5551@s.whatsapp.net"
    assert perguntas == []
    assert amb.p._id_da_conversa(jid("lid1", "lid")) == "5551@s.whatsapp.net"


def test_forma_da_exclusao_sem_numeros():
    f = wa.forma_da_exclusao
    assert f("120363@g.us", False, "9999@lid") == \
        "grupo, de outra pessoa, remetente LID"
    assert f("120363@g.us", False, "5551@s.whatsapp.net") == \
        "grupo, de outra pessoa, remetente número"
    assert f("120363@g.us", True, "") == "grupo, minha"
    assert f("5551@s.whatsapp.net", False, "") == \
        "individual por número, de outra pessoa, sem remetente"
    assert f("88@lid", True, "") == "individual por LID, minha"
    assert "5551" not in f("5551@s.whatsapp.net", False, "5551@s.whatsapp.net")


def test_exclusao_devolvida_diz_se_veio_do_aurora_social(amb, caplog):
    amb.p._conectada = True
    amb.p._apagadas_daqui.add("M1")
    with caplog.at_level(logging.INFO, logger="aurora_social.whatsapp"):
        for mid in ("M1", "M2"):
            amb.p._ao_apagar_mensagem(amb.c, N.MessageDeleteForMe(
                ChatJID=jid("120363", "g.us"), MessageID=mid,
                SenderJID=jid("9999", "lid"), IsFromMe=False))
    assert "(aviso que o Aurora Social mandou; grupo, de outra pessoa, " \
        "remetente LID)" in caplog.text
    assert "(feito em outro aparelho; grupo" in caplog.text
    assert "9999" not in caplog.text


ERRO_429 = ("failed to fetch app state after sending update: failed to fetch "
            "app state regular_high patches: info query returned status 429: "
            "rate-overlimit")


def test_limite_do_whatsapp_espera_e_continua(amb):
    # relato do Valderi (03/11/2026): no 429 a rodada parava em 91 de 212
    amb.p._conectada = True
    amb.p.PAUSA_ENTRE_EXCLUSOES = 0
    amb.p.ESPERA_NO_LIMITE = 0
    enviados, recusas = [], [1]

    def send_app_state(patch):
        mid = patch.Mutations[0].Index[2]
        if mid == "L1" and recusas[0]:
            recusas[0] -= 1
            raise RuntimeError(ERRO_429)
        enviados.append(mid)
    amb.c.send_app_state = send_app_state
    itens = [("120363@g.us", "L%d" % i, False, TS + i, "9@lid")
             for i in range(3)]
    amb.p.apagar_varias_mensagens(itens)
    assert esperar(amb.fila, ev.Aviso).texto == \
        "Mensagens apagadas no celular: 3."
    assert enviados == ["L0", "L1", "L2"]
    assert amb.banco.apagar_pendentes("w1") == []


def test_limite_que_nao_passa_deixa_o_resto_e_diz_quantas_faltam(amb):
    amb.p._conectada = True
    amb.p.PAUSA_ENTRE_EXCLUSOES = 0
    amb.p.ESPERA_NO_LIMITE = 0
    amb.p.VEZES_NO_LIMITE = 2
    enviados = []

    def send_app_state(patch):
        mid = patch.Mutations[0].Index[2]
        if mid != "L0":
            raise RuntimeError(ERRO_429)
        enviados.append(mid)
    amb.c.send_app_state = send_app_state
    amb.p.apagar_varias_mensagens([("120363@g.us", "L%d" % i, False, TS + i,
                                    "9@lid") for i in range(3)])
    texto = esperar(amb.fila, ev.Aviso).texto
    assert texto.startswith("Mensagens apagadas no celular: 1.")
    assert "Faltam 2" in texto
    assert len(amb.banco.apagar_pendentes("w1")) == 2
    assert wa.limite_de_pedidos(RuntimeError(ERRO_429))
    assert not wa.limite_de_pedidos(RuntimeError("sem rede"))


def test_todos_digitado_vai_como_all(amb):
    # pergunta do Wanderlei: "@todos" so abria a escolha de um membro
    msg = amb.p._mensagem_de_texto("120363@g.us", "@todos bom dia", "")
    ext = msg.extendedTextMessage
    assert ext.text == "@all bom dia" and ext.contextInfo.nonJIDMentions == 1


def test_enviar_voz_estereo_m4a_vai_como_ptt_com_mime_mp4(amb, dados_midia,
                                                          tmp_path):
    """Voz estereo: M4A (AAC) como mensagem de voz, mimetype audio/mp4 (o
    iPhone toca e mostra o controle de velocidade)."""
    import numpy as np
    import soundfile as sf
    from aurora_social.midia import envio, gravador
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    wav = tmp_path / "e.wav"
    sf.write(str(wav), np.zeros((48000, 2), dtype="float32"), 48000)
    m4a = tmp_path / "voz-2.m4a"
    gravador.converter_m4a(str(wav), str(m4a))
    voz = envio.preparar(str(m4a), voz=True, temporario=True)
    amb.p.enviar_arquivo(cid, voz)
    nova = esperar(amb.fila, ev.MensagemNova)
    assert nova.mensagem.tipo == m.VOZ
    audio = amb.c.enviadas[-1][1].audioMessage
    assert audio.PTT and audio.mimetype == "audio/mp4"


# ------------------------------------------- telefone com e sem o 9 (Brasil)
@pytest.mark.parametrize("digitado,formas", [
    ("5562983220258", ["5562983220258", "556283220258"]),    # com 9: tenta sem
    ("556283220258", ["556283220258", "5562983220258"]),     # sem 9: tenta com
    ("551133334444", ["551133334444"]),                      # fixo: so a digitada
    ("14155550123", ["14155550123"]),                        # fora do Brasil
    ("", []),
])
def test_formas_do_telefone(digitado, formas):
    assert m.formas_do_telefone(digitado) == formas


def _prov_com_consulta(respostas, erro=None):
    """Provedor minimo, so com o cliente simulado de is_on_whatsapp."""
    p = object.__new__(wa.ProvedorWhatsApp)
    p._conectada = True
    consultados = []

    def is_on_whatsapp(*numeros):
        consultados.append(numeros)
        if erro:
            raise erro
        return [N.IsOnWhatsAppResponse(Query=q, IsIn=ok, JID=jid(q.lstrip("+")))
                for q, ok in respostas if q in numeros]
    p.cliente = types.SimpleNamespace(is_on_whatsapp=is_on_whatsapp)
    return p, consultados


def test_confirmar_telefone_usa_a_forma_sem_o_9_quando_so_ela_existe():
    p, consultados = _prov_com_consulta([("+5562983220258", False),
                                         ("+556283220258", True)])
    assert p.confirmar_telefone("+5562983220258") == (
        "556283220258@s.whatsapp.net", "")
    assert consultados == [("+5562983220258", "+556283220258")]


def test_confirmar_telefone_prefere_a_forma_digitada_se_as_duas_existem():
    p, _ = _prov_com_consulta([("+5562983220258", True),
                               ("+556283220258", True)])
    assert p.confirmar_telefone("+5562983220258")[0] == \
        "5562983220258@s.whatsapp.net"


def test_confirmar_telefone_so_diz_que_nao_existe_se_nenhuma_forma_existe():
    p, _ = _prov_com_consulta([("+5562983220258", False),
                               ("+556283220258", False)])
    id_, motivo = p.confirmar_telefone("+5562983220258")
    assert id_ == "" and "não está registrado no WhatsApp" in motivo


def test_consulta_com_endereco_interno_guarda_o_lid_para_enviar():
    """27/11: ao enviar a quem nao esta salvo, "<telefone>@s.whatsapp.net"
    falhava com "no LID found"; a consulta devolve o LID e o envio o usa."""
    p, _ = _prov_com_consulta([])
    lid = jid("123931415584828", "lid")
    p.cliente.is_on_whatsapp = lambda *numeros: [N.IsOnWhatsAppResponse(
        Query="+5551988887777", IsIn=True, JID=lid)]
    # o telefone segue sendo o id da conversa (nunca "+<LID>")
    assert p.confirmar_telefone("+5551988887777") == (
        "5551988887777@s.whatsapp.net", "")
    destino = p._jid("5551988887777@s.whatsapp.net")
    assert (destino.User, destino.Server) == ("123931415584828", "lid")
    outro = p._jid("5551999990000@s.whatsapp.net")      # nao consultado
    assert (outro.User, outro.Server) == ("5551999990000", "s.whatsapp.net")


def _prov_com_lid(pn_do_lid):
    """is_on_whatsapp que responde com endereco LID (as duas formas existem)
    e get_pn_from_lid simulado."""
    p = object.__new__(wa.ProvedorWhatsApp)
    p._conectada = True

    def is_on_whatsapp(*numeros):
        return [N.IsOnWhatsAppResponse(Query=q, IsIn=True,
                                       JID=jid("2000111222333", "lid"))
                for q in numeros]
    p.cliente = types.SimpleNamespace(is_on_whatsapp=is_on_whatsapp,
                                      get_pn_from_lid=pn_do_lid)
    return p


def test_confirmar_telefone_com_resposta_lid_usa_o_telefone_do_mapa_do_lid():
    # o numero digitado tem 13 digitos, mas a conta registrada e a de 12
    p = _prov_com_lid(lambda lid: jid("556182921123"))
    assert p.confirmar_telefone("+5561982921123") == (
        "556182921123@s.whatsapp.net", "")


def test_confirmar_telefone_com_lid_sem_mapa_vale_o_digitado():
    def sem_mapa(lid):
        raise RuntimeError("sem mapa")
    p = _prov_com_lid(sem_mapa)
    assert p.confirmar_telefone("+5561982921123")[0] ==         "5561982921123@s.whatsapp.net"
    p = _prov_com_lid(lambda lid: jid("2000111222333", "lid"))   # nao e telefone
    assert p.confirmar_telefone("+5561982921123")[0] ==         "5561982921123@s.whatsapp.net"


def test_confirmar_telefone_com_erro_na_rede_vale_o_digitado():
    p, _ = _prov_com_consulta([], erro=RuntimeError("rede"))
    assert p.confirmar_telefone("+5562983220258") == (
        "5562983220258@s.whatsapp.net", "")
    p._conectada = False        # sem conexao: nem consulta
    assert p.confirmar_telefone("+5562983220258")[1] == ""


def test_chamada_recebida_some_por_completo_com_o_aviso_desligado(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._ao_fim_sincronia(None, None)
    wa.config.Config().set("avisar_chamadas_whatsapp", False)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "O1", video=True, ts=int(time.time())))
    amb.f["CallAccept"](amb.c, _chamada("atendida", "O1", ts=TS + 5))
    amb.f["CallTerminate"](amb.c, _chamada("fim", "O1", ts=TS + 30))
    # nem aviso, nem linha na conversa, nem nao lida, e o motor de voz ignora
    assert not any(isinstance(x, (ev.ChamadaWhatsApp, ev.MensagemNova,
                                  ev.MensagemAtualizada))
                   for x in list(amb.fila.queue))
    assert amb.banco.mensagem("w1", "5551988887777@s.whatsapp.net",
                              "chamada-O1") is None
    assert amb.p._oferta_velha("O1")
    assert amb.p._chamadas_ocultas == set()      # o fim limpou
    # ligando o aviso de novo, a proxima chamada volta ao normal
    wa.config.Config().set("avisar_chamadas_whatsapp", True)
    amb.f["CallOffer"](amb.c, _chamada("oferta", "O2", ts=int(time.time())))
    assert esperar(amb.fila, ev.MensagemNova).mensagem.id == "chamada-O2"
    assert esperar(amb.fila, ev.ChamadaWhatsApp).chamada_id == "O2"


def test_conversa_limpa_no_celular_vira_evento_e_zera_nao_lidas(amb):
    cid = "5551@s.whatsapp.net"
    amb.p._conversas[cid] = m.Conversa("w1", cid, "Ana", "whatsapp",
                                        nao_lidas=3, data=TS)
    amb.p._ao_limpar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=False, Action=None))
    e = esperar(amb.fila, ev.ConversaLimpaNoCelular)
    assert (e.conversa_id, e.data) == (cid, float(TS))
    assert amb.p._conversas[cid].nao_lidas == 0     # a conversa fica


def test_conversa_limpa_antiga_ou_com_opcao_de_manter_nao_avisa(amb,
                                                               monkeypatch):
    cid = "5551@s.whatsapp.net"
    amb.p._conversas[cid] = m.Conversa("w1", cid, "Ana", "whatsapp",
                                        nao_lidas=3, data=TS)
    amb.p._ao_limpar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=True, Action=None))
    monkeypatch.setitem(m.MANTER, "do_celular", True)
    amb.p._ao_limpar_conversa(None, types.SimpleNamespace(
        JID=jid("5551"), Timestamp=TS, FromFullSync=False, Action=None))
    assert amb.fila.empty() or not any(
        isinstance(e, ev.ConversaLimpaNoCelular)
        for e in list(amb.fila.queue))
    assert amb.p._conversas[cid].nao_lidas == 3


def _resposta_bot(resposta_a="", data=None, texto="resposta"):
    return m.Mensagem("w1", "999@bot", "R" + resposta_a + texto, minha=False,
                      data=float(TS if data is None else data), texto=texto,
                      resposta_a=resposta_a)


def test_meta_ai_so_aceita_resposta_ao_pedido_atual(amb):
    import threading
    amb.p._espera_meta_ai = {"respostas": [], "ultima": 0.0, "ids": ["P2"],
                             "inicio": float(TS),
                             "chegou": threading.Event()}
    # resposta a um pedido anterior que estourou o tempo: fora
    amb.p._resposta_da_meta_ai(_resposta_bot("P1", texto="velha"), "999@bot")
    assert amb.p._espera_meta_ai["respostas"] == []
    # mais velha que o pedido: fora
    amb.p._resposta_da_meta_ai(_resposta_bot("", TS - 60, "antiga"), "999@bot")
    assert amb.p._espera_meta_ai["respostas"] == []
    # a que cita este pedido, e a que nao cita nada, valem
    amb.p._resposta_da_meta_ai(_resposta_bot("P2", texto="certa"), "999@bot")
    amb.p._resposta_da_meta_ai(_resposta_bot("", texto="solta"), "999@bot")
    assert amb.p._espera_meta_ai["respostas"] == ["certa", "solta"]


def test_ler_conversa_com_mensagem_apagada_pelo_autor_avisa_o_estado(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    amb.f["Message"](amb.c, evento("M1", E.Message(conversation="Oi")))
    esperar(amb.fila, ev.MensagemNova)
    comum = amb.banco.mensagem("w1", cid, "M1")
    # leitura comum: recibo e tambem o aviso de estado
    amb.p.marcar_como_lida(cid)
    amb.p.enviar_texto(cid, "x")
    esperar(amb.fila, ev.MensagemNova)
    assert len(getattr(amb.c, "patches", [])) == 1
    # o autor apaga a mensagem, que fica guardada pela opcao de manter
    amb.f["Message"](amb.c, evento("M2", E.Message(conversation="Segredo")))
    esperar(amb.fila, ev.MensagemNova)
    x = amb.banco.mensagem("w1", cid, "M2")
    m.atualizar_extras(x, apagada_pelo_autor=True)
    amb.banco.salvar_mensagens([x])
    amb.p.marcar_como_lida(cid)
    amb.p.enviar_texto(cid, "y")
    esperar(amb.fila, ev.MensagemNova)
    patches = getattr(amb.c, "patches", [])
    assert len(patches) == 2
    mut = patches[-1].Mutations[0]
    assert list(mut.Index)[0] == "markChatAsRead"
    assert mut.Value.markChatAsReadAction.read is True
    # a faixa leva a chave da ultima mensagem, como no WhatsApp Web
    faixa = mut.Value.markChatAsReadAction.messageRange
    assert len(faixa.messages) == 1
    assert faixa.messages[0].key.ID
    assert faixa.messages[0].key.remoteJID == cid
    assert comum is not None


def test_buscar_canais_monta_a_consulta_e_le_a_resposta(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    vistos = []

    def falso(consulta, variaveis, espera_ms=None):
        vistos.append((consulta, variaveis))
        return {"xwa2_newsletters_directory_search": {"result": [
            {"id": "9@newsletter", "thread_metadata": {
                "name": {"text": "Bom dia"}, "subscribers_count": "10"},
             "viewer_metadata": {"role": "GUEST"}}]}}
    amb.p._mex = falso
    pagina = amb.p.buscar_canais("bom", "NEWS", "", 10)
    canais = pagina.canais
    assert [c.nome for c in canais] == ["Bom dia"] and not canais[0].seguindo
    assert pagina.proximo == ""
    consulta, variaveis = vistos[0]
    assert consulta == "8422355807877290"
    assert variaveis["input"]["search_text"] == "bom"
    assert variaveis["input"]["categories"] == ["NEWS"]


def test_buscar_canais_resposta_estranha_e_dll_sem_a_funcao(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._mex = lambda *a, **k: {"outro_campo": []}
    with pytest.raises(RuntimeError, match="não entende"):
        amb.p.buscar_canais("x")
    del amb.p._mex                       # volta ao metodo real
    with pytest.raises(RuntimeError, match="não busca canais"):
        amb.p.buscar_canais("x")         # o cliente falso nao tem a DLL


def test_seguir_canal_achado_segue_e_poe_o_canal_na_lista(amb):
    from aurora_social.nucleo import canais_whatsapp as cw
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    seguidos = []
    amb.c.follow_newsletter = lambda jid: seguidos.append(wa.jid_texto(jid))
    canal = cw.CanalWA("555@newsletter", "Receitas", "", 3, False, False, "")
    ok, texto = amb.p.seguir_canal_achado(canal)
    assert ok and "Receitas" in texto and seguidos == ["555@newsletter"]
    conv = [c for c in amb.banco.conversas("w1") if c.id == "555@newsletter"]
    assert conv and conv[0].tipo == "canal" and conv[0].nome

    def recusa(jid):
        raise RuntimeError("não")
    amb.c.follow_newsletter = recusa
    assert amb.p.seguir_canal_achado(canal)[0] is False


def test_buscar_canais_passa_para_a_proxima_consulta_se_o_whatsapp_recusa(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    tentadas = []

    def falso(consulta, variaveis, espera_ms=None):
        tentadas.append(consulta)
        if consulta == "8629852843766813" or (
                consulta == "6190824427689257" and
                "start_cursor" not in variaveis["input"]):
            raise wa._ConsultaRecusada("recusou")
        return {"xwa2_newsletters_directory_list": {"result": [
            {"id": "9@newsletter", "thread_metadata": {
                "name": {"text": "Bom dia"}}}]}}
    amb.p._mex = falso
    amb.p._consulta_de_canais_que_valeu = {}
    canais = amb.p.buscar_canais("", "", "").canais
    assert [c.nome for c in canais] == ["Bom dia"]
    assert tentadas[:7] == ["8629852843766813"] * 6 + ["6190824427689257"]
    assert tentadas[-1] == "6190824427689257"    # a primeira que deu certo
    n = len(tentadas)
    tentadas.clear()
    amb.p.buscar_canais("", "", "")             # lembra a que deu certo
    assert tentadas == ["6190824427689257"] or len(tentadas) < n


def test_buscar_canais_todas_recusadas_mostra_o_motivo_e_timeout_nao_insiste(
        amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._consulta_de_canais_que_valeu = {}
    contadas = []

    def recusa(consulta, variaveis, espera_ms=None):
        contadas.append(consulta)
        raise wa._ConsultaRecusada("O WhatsApp recusou a busca de canais "
                                   "(graphql error: 400).")
    amb.p._mex = recusa
    with pytest.raises(RuntimeError, match="recusou"):
        amb.p.buscar_canais("bom")
    assert len(contadas) == 6                   # 3 ids x 2 variantes (busca)
    contadas.clear()

    def demora(consulta, variaveis, espera_ms=None):
        contadas.append(consulta)
        raise RuntimeError("O WhatsApp demorou demais para responder.")
    amb.p._mex = demora
    with pytest.raises(RuntimeError, match="demorou"):
        amb.p.buscar_canais("bom")
    assert len(contadas) == 1


def test_buscar_canais_pagina_seguinte_repete_o_formato_que_valeu(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p._consulta_de_canais_que_valeu = {}
    vistas = []

    def falso(consulta, variaveis, espera_ms=None):
        vistas.append((consulta, variaveis))
        if consulta == "8629852843766813" and \
                "start_cursor" not in variaveis["input"] and \
                not variaveis["input"]["filters"]["country_codes"]:
            pagina = "C2" if variaveis["input"].get("start_cursor") else "C1"
            return {"xwa2_newsletters_directory_list": {
                "result": [{"id": "%s@newsletter" % pagina[1]}],
                "page_info": {"endCursor": pagina}}}
        if consulta == "8629852843766813" and \
                variaveis["input"].get("start_cursor") == "C1" and \
                not variaveis["input"]["filters"]["country_codes"]:
            return {"xwa2_newsletters_directory_list": {
                "result": [{"id": "2@newsletter"}], "page_info": {}}}
        raise wa._ConsultaRecusada("recusou")
    amb.p._mex = falso
    primeira = amb.p.buscar_canais("", "", "")
    assert [c.id for c in primeira.canais] == ["1@newsletter"]
    assert primeira.proximo == "C1"
    vistas.clear()
    segunda = amb.p.buscar_canais("", "", "", cursor="C1")
    assert [c.id for c in segunda.canais] == ["2@newsletter"]
    assert segunda.proximo == ""
    assert len(vistas) == 1                      # foi direto ao formato que valeu
    assert vistas[0][1]["input"]["start_cursor"] == "C1"


def test_sinal_e_causa_da_queda():
    assert wa.sinal_de_queda("Received stream end frame") == "servidor"
    assert wa.sinal_de_queda("Got 503 stream error, assuming") == "servidor"
    assert wa.sinal_de_queda("Keepalive timed out") == "keepalive"
    assert wa.sinal_de_queda(
        "Error reading from websocket: failed to get reader: failed to read "
        "frame header: EOF") == "EOF"
    assert wa.sinal_de_queda(
        "Error reading from websocket: failed to read frame header: read "
        "tcp [::1]:1->[::2]:2: wsarecv: reset") == "rede"
    assert wa.sinal_de_queda("outra coisa") == ""
    assert wa.causa_da_queda({"EOF", "servidor"}) == "servidor"
    assert wa.causa_da_queda({"EOF"}) == "EOF"
    assert wa.causa_da_queda(set()) == "desconhecida"


def test_queda_registra_causa_e_duracao_no_log(tmp_path, caplog):
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    p._sinais_de_queda = [(time.monotonic(), "servidor"),
                          (time.monotonic(), "EOF")]
    p._no_ar_desde = time.monotonic() - 100
    with caplog.at_level(logging.INFO):
        p._ao_desconectar(None, None)
        p._ao_conectar(None, types.SimpleNamespace())
    texto = " ".join(r.getMessage() for r in caplog.records)
    assert "queda do WhatsApp" in texto and "servidor" in texto
    assert "100 s no ar" in texto or "99 s no ar" in texto
    assert p._queda_desde is None


# ------------------------------------------------ mensagens agendadas (daqui)
def test_agendada_do_whatsapp_fica_no_banco_e_pode_mudar_e_cancelar(tmp_path):
    from datetime import datetime
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    assert p.PODE_AGENDAR and p.AGENDA_LOCAL
    quando = datetime(2026, 11, 12, 9, 0)
    assert p.agendar_texto("5551@s.whatsapp.net", "bom dia", quando, "R1",
                           [{"nome": "Ana", "id": "x"}]) == (True, "")
    itens = p.agendadas("5551@s.whatsapp.net")
    assert [(x["texto"], x["quando"], x["atrasada"]) for x in itens] == [
        ("bom dia", quando, False)]
    assert p.agendadas("outra@s.whatsapp.net") == []
    novo = datetime(2026, 11, 13, 10, 30)
    p.mudar_horario_agendada("5551@s.whatsapp.net", itens[0]["id"], novo)
    assert p.agendadas("5551@s.whatsapp.net")[0]["quando"] == novo
    p.cancelar_agendadas("5551@s.whatsapp.net", [itens[0]["id"]])
    assert p.agendadas("5551@s.whatsapp.net") == []


def test_agenda_do_whatsapp_envia_o_que_chegou_na_hora_e_separa_as_atrasadas(
        tmp_path):
    from datetime import datetime
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    enviados = []
    p.enviar_texto = lambda c, t, r="", mencoes=None: \
        enviados.append((c, t, r, mencoes))
    agora = datetime(2026, 11, 12, 9, 0, 30).timestamp()
    p.agendar_texto("c1", "na hora", datetime(2026, 11, 12, 9, 0), "R1",
                    [{"nome": "Ana", "id": "x"}])
    p.agendar_texto("c2", "atrasada", datetime(2026, 11, 12, 7, 0))
    p.agendar_texto("c3", "futura", datetime(2026, 11, 12, 18, 0))
    prontas, atrasadas = p.vencidas_da_agenda(agora, 120)
    assert [x["texto"] for x in prontas] == ["na hora"]
    assert [x["texto"] for x in atrasadas] == ["atrasada"]
    # a atrasada nao volta a ser perguntada
    assert p.vencidas_da_agenda(agora, 120) == ([prontas[0]], [])
    assert p.enviar_agendada(prontas[0]["id"]) is True
    assert enviados == [("c1", "na hora", "R1", [{"nome": "Ana", "id": "x"}])]
    assert p.enviar_agendada(prontas[0]["id"]) is False       # ja saiu
    assert [x["texto"] for x in p.agendadas("c2")] == ["atrasada"]
    assert p.agendadas("c2")[0]["atrasada"] is True
    # mudar o horario da atrasada a devolve para a fila
    p.mudar_horario_agendada("c2", p.agendadas("c2")[0]["id"],
                             datetime(2026, 11, 13, 8, 0))
    assert p.agendadas("c2")[0]["atrasada"] is False
    p.descartar_agendadas([x["id"] for x in atrasadas])
    assert p.agendadas("c2") == []


def test_agendar_arquivo_guarda_copia_e_envia_na_hora_pelo_caminho_de_arquivo(
        tmp_path, monkeypatch):
    from datetime import datetime
    from aurora_social import config
    from aurora_social.midia.envio import Anexo
    monkeypatch.setattr(config, "pasta",
                        lambda *a: str(tmp_path / "dados"))
    (tmp_path / "dados").mkdir()
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    original = tmp_path / "foto.jpg"
    original.write_bytes(b"jpeg")
    anexo = Anexo(str(original), m.FOTO, "foto.jpg", "image/jpeg", 4)
    quando = datetime(2026, 11, 12, 9, 0)
    assert p.agendar_arquivo("c1", anexo, "olha", quando, "R1",
                             [{"nome": "Ana", "id": "x"}]) == (True, "")
    original.unlink()                           # o original pode sumir
    itens = p.agendadas("c1")
    assert itens[0]["texto"] == "foto (foto.jpg): olha"
    enviados = []
    p.enviar_arquivo = lambda c, a, legenda="", resposta="", mencoes=None: \
        enviados.append((c, a, legenda, resposta, mencoes))
    assert p.enviar_agendada(itens[0]["id"]) is True
    c, a, legenda, resposta, mencoes = enviados[0]
    assert (c, legenda, resposta) == ("c1", "olha", "R1")
    assert mencoes == [{"nome": "Ana", "id": "x"}]
    assert a.tipo == m.FOTO and a.temporario and os.path.isfile(a.caminho)
    assert open(a.caminho, "rb").read() == b"jpeg"
    assert p.agendadas("c1") == []


def test_cancelar_agendada_com_arquivo_apaga_a_copia(tmp_path, monkeypatch):
    from datetime import datetime
    from aurora_social import config
    from aurora_social.midia.envio import Anexo
    monkeypatch.setattr(config, "pasta",
                        lambda *a: str(tmp_path / "dados"))
    (tmp_path / "dados").mkdir()
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    arq = tmp_path / "d.pdf"
    arq.write_bytes(b"pdf")
    anexo = Anexo(str(arq), m.DOCUMENTO, "d.pdf", "application/pdf", 3)
    p.agendar_arquivo("c1", anexo, "", datetime(2026, 11, 12, 9, 0))
    copia = banco.agendadas("w1")[0]["anexo"]
    caminho = __import__("json").loads(copia)["caminho"]
    assert os.path.isfile(caminho) and caminho != str(arq)
    p.cancelar_agendadas("c1", [p.agendadas("c1")[0]["id"]])
    assert not os.path.exists(caminho) and p.agendadas("c1") == []


def test_agendada_com_arquivo_que_sumiu_avisa_a_falha(tmp_path, monkeypatch):
    from datetime import datetime
    from aurora_social import config
    from aurora_social.midia.envio import Anexo
    monkeypatch.setattr(config, "pasta",
                        lambda *a: str(tmp_path / "dados"))
    (tmp_path / "dados").mkdir()
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    arq = tmp_path / "f.jpg"
    arq.write_bytes(b"x")
    p.agendar_arquivo("c1", Anexo(str(arq), m.FOTO, "f.jpg", "image/jpeg", 1),
                      "", datetime(2026, 11, 12, 9, 0))
    for f in (tmp_path / "dados").iterdir():
        f.unlink()
    falhas = []
    p.barramento.ouvir(lambda e: falhas.append(e))
    p.enviar_arquivo = lambda *a, **k: falhas.append("enviou")
    assert p.enviar_agendada(p.agendadas("c1")[0]["id"]) is True
    assert "enviou" not in falhas
    assert any(isinstance(e, ev.EnvioFalhou) and e.nome_arquivo == "f.jpg"
               for e in falhas)


def _mutacao(nome="regular_low", indice=("setting_unarchiveChats",),
             desarquiva=False, remove=False, completo=False):
    from neonize.proto.waSyncAction.WAWebProtobufSyncAction_pb2 import (
        SyncActionValue, UnarchiveChatsSetting)
    return types.SimpleNamespace(
        Name=nome, Index=list(indice), Version=4, Remove=remove,
        FromFullSync=completo,
        Action=SyncActionValue(unarchiveChatsSetting=UnarchiveChatsSetting(
            unarchiveChats=desarquiva)))


def test_manter_arquivadas_segue_o_que_o_celular_avisa(tmp_path):
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    assert p._manter_arquivadas_visto() is None
    p._ao_mutacao_de_estado(None, _mutacao(desarquiva=True))   # desativado
    assert p._manter_arquivadas_visto() is False
    p._ao_mutacao_de_estado(None, _mutacao(desarquiva=False))  # ativado
    assert p._manter_arquivadas_visto() is True
    p._ao_mutacao_de_estado(None, _mutacao(desarquiva=True))
    p._ao_mutacao_de_estado(None, _mutacao(remove=True))       # volta ao padrao
    assert p._manter_arquivadas_visto() is True
    # outras mutacoes nao mexem
    p._ao_mutacao_de_estado(None, _mutacao(desarquiva=True, nome="regular_high"))
    p._ao_mutacao_de_estado(None, _mutacao(desarquiva=True, indice=("pin_v1",)))
    assert p._manter_arquivadas_visto() is True


def test_privacidade_baixa_a_colecao_uma_vez_quando_nunca_viu_o_ajuste(
        tmp_path):
    cliente = ClienteFalso()
    baixadas = []

    def baixar(nome, full_sync=False):
        baixadas.append((nome, full_sync))
        cliente_p._ao_mutacao_de_estado(None, _mutacao(desarquiva=True))
    cliente.fetch_app_state = baixar
    cliente_p, banco = _provedor_com_cliente(tmp_path, cliente)
    assert cliente_p._manter_arquivadas() == "unarchive"
    assert baixadas == [("regular_low", True)]
    assert cliente_p._manter_arquivadas() == "unarchive"       # sem baixar de novo
    assert len(baixadas) == 1


def test_sem_o_ajuste_no_celular_vale_o_padrao_manter(tmp_path, monkeypatch):
    cliente = ClienteFalso()
    cliente.fetch_app_state = lambda nome, full_sync=False: None   # nada chega
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    import aurora_social.provedores.whatsapp as w
    monkeypatch.setattr(w.time, "sleep", lambda s: None)
    assert p._manter_arquivadas() == "keep"


def test_se_nao_deu_para_baixar_a_colecao_fica_sem_escolha(tmp_path):
    cliente = ClienteFalso()

    def baixar(nome, full_sync=False):
        raise RuntimeError("sem resposta")
    cliente.fetch_app_state = baixar
    p, banco = _provedor_com_cliente(tmp_path, cliente)
    assert p._manter_arquivadas() is None
    assert p._manter_arquivadas_visto() is None


def test_definir_manter_arquivadas_manda_o_ajuste_e_lembra(tmp_path):
    p, banco = _provedor_com_cliente(tmp_path, ClienteFalso())
    enviados = []
    p._mandar_estado = enviados.append
    p.definir_privacidade("keeparchived", "keep")
    patch = enviados[-1]
    assert patch.Type == patch.REGULAR_LOW
    mut = patch.Mutations[0]
    assert list(mut.Index) == ["setting_unarchiveChats"] and mut.Version == 4
    # no WhatsApp o ajuste diz se DESARQUIVA: manter arquivadas = falso
    assert mut.Value.unarchiveChatsSetting.unarchiveChats is False
    assert p._manter_arquivadas_visto() is True
    p.definir_privacidade("keeparchived", "unarchive")
    assert enviados[-1].Mutations[0].Value.unarchiveChatsSetting \
        .unarchiveChats is True
    assert p._manter_arquivadas_visto() is False


def test_go_sem_preempcao_assincrona_acrescenta_ao_godebug():
    amb = {}
    assert wa.go_sem_preempcao_assincrona(amb) is True
    assert amb["GODEBUG"] == "asyncpreemptoff=1"
    assert wa.go_sem_preempcao_assincrona(amb) is False        # ja esta
    assert amb["GODEBUG"] == "asyncpreemptoff=1"
    amb = {"GODEBUG": "madvdontneed=1"}                        # preserva o resto
    assert wa.go_sem_preempcao_assincrona(amb) is True
    assert amb["GODEBUG"] == "madvdontneed=1,asyncpreemptoff=1"
    amb = {"GODEBUG": "asyncpreemptoff=0"}                     # a pessoa decidiu
    assert wa.go_sem_preempcao_assincrona(amb) is False
    assert amb["GODEBUG"] == "asyncpreemptoff=0"


def test_so_no_windows_arm_o_go_perde_a_preempcao_assincrona(monkeypatch):
    import os
    chamadas = []
    monkeypatch.setattr(wa, "go_sem_preempcao_assincrona",
                        lambda amb=None: chamadas.append(1))
    monkeypatch.setattr(wa.sysconfig, "get_platform", lambda: "win-amd64")
    monkeypatch.setattr(wa.platform, "machine", lambda: "AMD64")
    with wa.arquitetura_do_processo():
        pass
    assert chamadas == []                                      # x64 de verdade
    monkeypatch.setattr(wa.platform, "machine", lambda: "ARM64")
    with wa.arquitetura_do_processo():
        pass
    assert chamadas == [1]                                     # ARM emulando x64


def test_criar_enquete_avancada_vai_no_formato_novo_com_as_caracteristicas(
        amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    cid = "5551988887777@s.whatsapp.net"
    fim = 2000000000
    amb.p.criar_enquete(
        cid, "Capital?", ["Rio", "Brasília"], False, avancada={
            "quiz": 1, "oculta": True, "permite_adicionar": True,
            "encerra_em": fim})
    nova = esperar(amb.fila, ev.MensagemNova)
    enviada = amb.c.enviadas[-1][1]
    assert enviada.HasField("pollCreationMessageV6")
    assert not enviada.HasField("pollCreationMessage")
    p = enviada.pollCreationMessageV6
    assert p.pollType == 1 and p.correctAnswer.optionName == "Brasília"
    assert p.hideParticipantName and p.allowAddOption and p.endTime == fim
    assert p.selectableOptionsCount == 1
    e = m.enquete_de(nova.mensagem)
    assert e["quiz"] and e["correta"] == 1 and e["anonima"]
    assert e["permite_adicionar"] and e["encerra_em"] == fim
    assert nova.mensagem.texto == "quiz: Capital?"
    # e o que o Aurora Social gravou e o que ele mesmo le de volta
    from aurora_social.provedores import whatsapp as w
    lido = w.enquete_do_whatsapp(enviada)
    assert lido["quiz"] and lido["correta"] == 1 and lido["anonima"]


def test_criar_enquete_sem_avancada_continua_no_formato_antigo(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    amb.p.criar_enquete("5551988887777@s.whatsapp.net", "Q?", ["A", "B"],
                        False)
    esperar(amb.fila, ev.MensagemNova)
    assert amb.c.enviadas[-1][1].HasField("pollCreationMessage")


def _aviso_wmi(tipo, parametros, ts, autor="", de_mim=False):
    from neonize.proto.waCommon import WACommon_pb2 as C
    from neonize.proto.waWeb import WAWebProtobufsWeb_pb2 as W
    return W.WebMessageInfo(
        key=C.MessageKey(remoteJID="123@g.us", fromMe=de_mim,
                         ID="S%d" % ts, participant=autor),
        messageStubType=tipo, messageStubParameters=parametros,
        messageTimestamp=ts)


def test_historico_do_celular_traz_os_avisos_de_entrada_e_saida(amb):
    import time as t
    agora = int(t.time())
    ana, bia = "5551911110000@s.whatsapp.net", "5551922220000@s.whatsapp.net"
    h = H.HistorySync(syncType=3, conversations=[H.Conversation(
        ID="123@g.us", name="Família", conversationTimestamp=agora,
        messages=[H.HistorySyncMsg(message=_aviso_wmi(*a)) for a in (
            (27, [bia], agora - 5000, ana),                 # Ana adicionou Bia
            (32, [bia], agora - 4000, bia),                 # Bia saiu
            (28, [ana], agora - 3000, bia),                 # Bia removeu Ana
            (31, [bia], agora - 2000, bia),                 # entrou por convite
            (140, ['{"pn":"%s"}' % ana], agora - 1000),     # pedido aprovado
            (1, [], agora - 900),                           # outro aviso: fora
        )])])
    amb.p.historico = "365"
    amb.p.guardar_historico(h)
    avisos = [x for x in amb.banco.mensagens("w1", "123@g.us")
              if x.tipo == m.AVISO_MEMBROS]
    assert [x.texto for x in avisos] == [
        "+5551911110000 adicionou +5551922220000 ao grupo.",
        "+5551922220000 saiu do grupo.",
        "+5551922220000 removeu +5551911110000 do grupo.",
        "+5551922220000 entrou no grupo por um convite.",
        "+5551911110000 entrou no grupo com o pedido aprovado."]
    # o mesmo pacote de novo nao duplica
    amb.p.guardar_historico(h)
    assert len([x for x in amb.banco.mensagens("w1", "123@g.us")
                if x.tipo == m.AVISO_MEMBROS]) == 5


def test_aviso_do_historico_tem_o_mesmo_id_do_aviso_ao_vivo(amb):
    import time as t
    agora = int(t.time())
    bia = "5551922220000@s.whatsapp.net"
    x = amb.p._aviso_do_historico(
        _aviso_wmi(32, [bia], agora, bia), "123@g.us", set())
    assert x.id == "aviso-%d-s-5551922220000" % agora       # como o ao vivo


def test_contagem_dos_avisos_de_sistema_do_pacote_para_o_log():
    h = H.HistorySync(conversations=[H.Conversation(
        ID="123@g.us", messages=[
            H.HistorySyncMsg(message=_aviso_wmi(27, ["1@lid"], 5)),
            H.HistorySyncMsg(message=_aviso_wmi(27, ["2@lid"], 6)),
            H.HistorySyncMsg(message=_aviso_wmi(32, ["2@lid"], 7))])])
    assert wa.stubs_do_historico(h) == {27: 2, 32: 1}


def test_motivos_de_parar_da_busca_da_movimentacao():
    corte = 1000.0
    v = dict(corte=corte, ancora_anterior="X", rodadas=1)

    def resumo(ancora="Y", total=50, mais_antiga=5000.0):
        return dict(ancora=(ancora, False, "", mais_antiga) if ancora
                    else None, total=total, mais_antiga=mais_antiga)
    parar = wa.ProvedorWhatsApp._motivo_de_parar
    assert parar(v, resumo(), 0) == ""                    # segue voltando
    assert parar(v, resumo(mais_antiga=900.0), 0) == "chegou ao prazo"
    assert parar(v, resumo(ancora=None, total=0), 0) == "fim do histórico"
    assert parar(v, resumo(ancora="X"), 0) == "sem avanço"
    assert parar(dict(v, rodadas=wa.RODADAS_MOVIMENTACAO), resumo(),
                 0) == "limite"


def test_busca_da_movimentacao_pede_a_partir_da_mensagem_mais_nova(amb):
    import time as t
    amb.p._conectada = True
    pedidos = []
    amb.c.request_history_sync = lambda *a: pedidos.append(a)
    agora = int(t.time())
    amb.banco.salvar_conversas([m.Conversa("w1", "123@g.us", "Família",
                                           "whatsapp", "grupo")])
    amb.banco.salvar_mensagens([
        m.Mensagem("w1", "123@g.us", "M1", texto="oi", data=agora - 100),
        m.Mensagem("w1", "123@g.us", "aviso-1-s-55", tipo=m.AVISO_MEMBROS,
                   texto="Bia saiu do grupo.", data=agora - 10)])
    assert amb.p.buscar_movimentacao("5551@s.whatsapp.net") == \
        "Só os grupos têm movimentação de membros."
    assert amb.p.buscar_movimentacao("123@g.us") == ""
    v = amb.p._varreduras["123@g.us"]
    assert abs((time_agora() - v["corte"]) - 60 * 86400) < 10
    assert v["ancora_anterior"] == "M1"      # o aviso nao serve de ancora
    assert amb.p.buscar_movimentacao("123@g.us") == \
        "Já estou buscando as mensagens deste grupo."
    amb.p._terminar_varredura("123@g.us")


def time_agora():
    import time as t
    return t.time()


def test_busca_da_movimentacao_conta_os_avisos_novos_e_usa_aviso_como_ancora(
        amb):
    import time as t
    agora = int(t.time())
    ana, bia = "5551911110000@s.whatsapp.net", "5551922220000@s.whatsapp.net"
    amb.p._varreduras["123@g.us"] = dict(
        rodadas=0, novas=0, consultadas=0, ancora_anterior="", auto=False,
        antigas=False, corte=agora - 60 * 86400, avisos=0,
        mais_antiga_local=0)
    h = H.HistorySync(syncType=6, conversations=[H.Conversation(
        ID="123@g.us", messages=[
            H.HistorySyncMsg(message=_aviso_wmi(27, [bia], agora - 5000,
                                                ana)),
            H.HistorySyncMsg(message=_aviso_wmi(32, [bia], agora - 4000,
                                                bia))])])
    novas, resumo = amb.p._guardar_sob_demanda(h)
    assert novas == 0 and resumo["avisos"] == 2        # nao contam como novas
    assert resumo["ancora"][0] == "S%d" % (agora - 5000)   # o aviso mais velho
    assert resumo["mais_antiga"] == agora - 5000
    assert len([x for x in amb.banco.mensagens("w1", "123@g.us")
                if x.tipo == m.AVISO_MEMBROS]) == 2
    # de novo: ja existem, nao contam
    assert amb.p._guardar_sob_demanda(h)[1]["avisos"] == 0
    amb.p._varreduras.pop("123@g.us")


def test_movimentacao_salta_para_uma_mensagem_guardada_mais_antiga(amb):
    import time as t
    agora = int(t.time())
    amb.banco.salvar_conversas([m.Conversa("w1", "123@g.us", "Família",
                                           "whatsapp", "grupo")])
    amb.banco.salvar_mensagens([
        m.Mensagem("w1", "123@g.us", "M1", texto="a", data=agora - 20 * 86400),
        m.Mensagem("w1", "123@g.us", "M2", texto="b", data=agora - 9 * 86400),
        m.Mensagem("w1", "123@g.us", "aviso-1-s-5", tipo=m.AVISO_MEMBROS,
                   texto="x", data=agora - 12 * 86400)])
    assert amb.banco.mensagem_anterior_a(
        "w1", "123@g.us", agora - 9 * 86400).id == "M1"
    assert amb.banco.mensagem_anterior_a(
        "w1", "123@g.us", agora - 25 * 86400) is None
    pedidos = []
    amb.p._pedir_rodada = lambda cid, ancora: pedidos.append((cid, ancora[0]))
    amb.p._fila.put = lambda f: f()
    v = dict(corte=agora - 60 * 86400, alcance=agora - 9 * 86400,
             ancora_anterior="X", saltos=0)
    esperado = []
    amb.p._varreduras["123@g.us"] = v
    wa.ESPERA_ENTRE_RODADAS, antes = 0, wa.ESPERA_ENTRE_RODADAS
    try:
        assert amb.p._saltar_na_movimentacao("123@g.us", v)
    finally:
        wa.ESPERA_ENTRE_RODADAS = antes
    import time as tt
    tt.sleep(0.5)
    assert pedidos == [("123@g.us", "M1")] and v["saltos"] == 1
    # sem mensagem mais antiga que o alcance, ou sem saltos: desiste
    v["alcance"] = agora - 25 * 86400
    assert not amb.p._saltar_na_movimentacao("123@g.us", v)
    v.update(alcance=agora - 9 * 86400, saltos=wa.SALTOS_DA_MOVIMENTACAO)
    assert not amb.p._saltar_na_movimentacao("123@g.us", v)
    amb.p._varreduras.pop("123@g.us")


def test_listas_do_whatsapp_vem_das_etiquetas_do_estado(tmp_path):
    import types
    from aurora_social.provedores import whatsapp as wa
    prov = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    prov.pasta_sessoes = str(tmp_path)
    prov.conta = types.SimpleNamespace(id="w1")
    prov._conectada = False
    prov.cliente = None

    def evento(indice, remove=False, completo=False, **acao):
        edicao = types.SimpleNamespace(
            name=acao.get("name", ""), type=acao.get("type", 5),
            orderIndex=acao.get("ordem", 0), deleted=acao.get("deleted", False))
        assoc = types.SimpleNamespace(labeled=acao.get("labeled", True))
        return types.SimpleNamespace(
            Index=indice, Remove=remove, FromFullSync=completo,
            Name="regular", Action=types.SimpleNamespace(
                labelEditAction=edicao, labelAssociationAction=assoc))

    prov.ativar_listas(True)
    assert prov.pastas() == []
    for e in (evento(["label_edit", "3"], name="Clientes", ordem=2),
              evento(["label_edit", "4"], name="Familia", ordem=1),
              evento(["label_edit", "9"], name="Favoritos", type=3),
              evento(["label_jid", "3", "55@s.whatsapp.net"]),
              evento(["label_jid", "3", "66@g.us"]),
              evento(["label_jid", "3", "66@g.us"], labeled=False)):
        prov._ao_mutacao_de_estado(None, e)
    assert prov.pastas() == [("4", "Familia", set()),
                             ("3", "Clientes", {"55@s.whatsapp.net"})]
    prov._ao_mutacao_de_estado(None, evento(["label_edit", "4"], remove=True))
    assert [p[1] for p in prov.pastas()] == ["Clientes"]
    # sobrevive a reabrir: o arquivo guarda
    outro = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    outro.pasta_sessoes, outro.conta = prov.pasta_sessoes, prov.conta
    outro._conectada, outro.cliente = False, None
    outro.ativar_listas(True)
    assert outro.pastas() == [("3", "Clientes", {"55@s.whatsapp.net"})]


def _prov_de_contatos(conversas, agenda=None):
    import threading
    import types
    from aurora_social.provedores import whatsapp as wa
    prov = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    prov.conta = types.SimpleNamespace(id="w1")
    prov._trava = threading.RLock()
    prov._conversas = {c.id: c for c in conversas}
    prov._apelidos = {}
    prov._lid_para_numero = {}
    prov._conectada = False
    prov.cliente = None
    salvas, publicadas = [], []
    prov.banco = types.SimpleNamespace(
        nome_de_contato=lambda conta, *ids: next(
            ((agenda or {})[i] for i in ids if i in (agenda or {})), ""),
        salvar_conversas=lambda lista: salvas.extend(lista))
    prov._publicar_conversas = lambda: publicadas.append(1)
    prov._contatos = lambda: types.SimpleNamespace(
        get_contact=lambda jid: types.SimpleNamespace(
            FullName="", FirstName="", PushName="", BusinessName=""))
    return prov, salvas, publicadas


def _evento_de_contato(jid, nome="", remover=False, completo=False):
    import types
    return types.SimpleNamespace(
        Index=["contact", jid], Remove=remover, FromFullSync=completo,
        Name="critical_unblock_low", Action=types.SimpleNamespace(
            contactAction=types.SimpleNamespace(
                fullName=nome, firstName="", lidJID="", pnJID="")))


def test_contato_renomeado_no_celular_muda_o_nome_da_conversa():
    from aurora_social.nucleo import modelos as m
    conv = m.Conversa("w1", "5551@s.whatsapp.net", "+5551", "whatsapp",
                      "privada")
    prov, salvas, publicadas = _prov_de_contatos([conv])
    prov._ao_mutacao_de_estado(None, _evento_de_contato(
        "5551@s.whatsapp.net", "Maria Silva"))
    assert conv.nome == "Maria Silva" and salvas == [conv] and publicadas


def test_nome_dado_no_aurora_social_vale_mais_que_o_do_celular():
    from aurora_social.nucleo import modelos as m
    conv = m.Conversa("w1", "5551@s.whatsapp.net", "Mari", "whatsapp",
                      "privada")
    prov, salvas, publicadas = _prov_de_contatos(
        [conv], agenda={"5551@s.whatsapp.net": "Mari"})
    prov._ao_mutacao_de_estado(None, _evento_de_contato(
        "5551@s.whatsapp.net", "Maria Silva"))
    assert conv.nome == "Mari" and not publicadas


def test_contato_apagado_volta_ao_telefone_e_download_completo_nao_mexe():
    from aurora_social.nucleo import modelos as m
    conv = m.Conversa("w1", "5551@s.whatsapp.net", "Maria", "whatsapp",
                      "privada")
    prov, salvas, publicadas = _prov_de_contatos([conv])
    prov._ao_mutacao_de_estado(None, _evento_de_contato(
        "5551@s.whatsapp.net", "Outra", completo=True))
    assert conv.nome == "Maria" and not publicadas
    prov._ao_mutacao_de_estado(None, _evento_de_contato(
        "5551@s.whatsapp.net", remover=True))
    assert conv.nome == "+5551" and publicadas


def test_codigo_sem_conexao_pede_para_refazer_a_conexao_sem_esperar_5_vezes(
        amb, monkeypatch):
    def sem_conexao(telefone, push, nome, tipo):
        amb.c.pareamentos.append(telefone)
        raise RuntimeError("websocket not connected")
    amb.c.PairPhone = sem_conexao
    monkeypatch.setattr(wa.time, "sleep", lambda s: None)
    amb.p.pedir_codigo_pareamento("+351 91 727 1530")
    falha = esperar(amb.fila, ev.PareamentoFalhou)
    assert falha.metodo == "sem_conexao"
    assert amb.c.pareamentos == ["351917271530"] * 2   # nao insiste 5 vezes


def test_motivo_do_codigo_traz_o_texto_do_erro():
    assert wa.sem_conexao(RuntimeError("websocket not connected"))
    assert not wa.sem_conexao(RuntimeError("rate limited"))
    t = wa.motivo_do_codigo(RuntimeError("rate limited"))
    assert "RuntimeError: rate limited" in t and "QR Code" in t
    assert "()" not in wa.motivo_do_codigo(RuntimeError())


class _RelogioFalso:
    feitos = []

    def __init__(self, espera, funcao):
        self.espera, self.funcao = espera, funcao
        self.cancelado = False
        self.daemon = False
        _RelogioFalso.feitos.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelado = True


def test_qr_que_vence_sem_outro_pede_para_refazer_a_conexao(amb, monkeypatch):
    """O WhatsApp manda 6 QR Codes (60 s o primeiro, 20 s os outros) e fecha a
    conexao sem avisar: o prazo do QR avisa a janela para pedir outro."""
    _RelogioFalso.feitos = []
    monkeypatch.setattr(wa.threading, "Timer", _RelogioFalso)
    amb.c.event.funcao_qr(amb.c, b"2@um")
    esperar(amb.fila, ev.QrPareamento)
    primeiro = _RelogioFalso.feitos[-1]
    assert primeiro.espera == wa.PRAZO_DO_PRIMEIRO_QR + wa.MARGEM_DO_QR
    amb.c.event.funcao_qr(amb.c, b"2@dois")
    esperar(amb.fila, ev.QrPareamento)
    segundo = _RelogioFalso.feitos[-1]
    assert primeiro.cancelado and not segundo.cancelado
    assert segundo.espera == wa.PRAZO_DO_QR + wa.MARGEM_DO_QR
    segundo.funcao()                    # o QR seguinte nao veio
    assert esperar(amb.fila, ev.PareamentoFalhou).metodo == "qr_expirou"


def test_conectar_cancela_o_prazo_do_qr_e_o_prazo_vencido_depois_nao_avisa(
        amb, monkeypatch):
    _RelogioFalso.feitos = []
    monkeypatch.setattr(wa.threading, "Timer", _RelogioFalso)
    amb.c.event.funcao_qr(amb.c, b"2@um")
    esperar(amb.fila, ev.QrPareamento)
    relogio = _RelogioFalso.feitos[-1]
    amb.f["Connected"](amb.c, N.Connected())
    assert relogio.cancelado
    relogio.funcao()                    # tarde demais: ja conectou
    assert amb.fila.empty() or not any(
        isinstance(x, ev.PareamentoFalhou) for x in list(amb.fila.queue))


def test_confirmar_telefone_nao_usa_o_lid_como_se_fosse_telefone():
    """23/11: a resposta trouxe o endereco interno (LID, 15 digitos) e o
    Aurora Social abriu a conversa como "+<LID>". Vale o telefone consultado."""
    p = object.__new__(wa.ProvedorWhatsApp)
    p._conectada = True

    def is_on_whatsapp(*numeros):
        lid = types.SimpleNamespace(User="123931415584828", Server="lid")
        return [types.SimpleNamespace(Query=numeros[0], IsIn=True, JID=lid)]
    p.cliente = types.SimpleNamespace(is_on_whatsapp=is_on_whatsapp)
    assert p.confirmar_telefone("+5517988221151") == (
        "5517988221151@s.whatsapp.net", "")


def test_status_vencido_apaga_tambem_o_arquivo_baixado(amb, tmp_path):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    from aurora_social.midia import armazem
    sid = "status:5551988887777@s.whatsapp.net"
    pasta = armazem.pasta_da_conversa("w1", sid)
    arq = os.path.join(pasta, "S0.jpg")
    with open(arq, "wb") as f:
        f.write(b"x" * 10)
    amb.banco.registrar_midia("w1", sid, "S0", "foto", arq, 10, 1.0)
    # vencido ja ao chegar: a limpeza que a chegada enfileira o tira
    _status(amb, "S0", "ontem", ts=TS - 3 * 86400)
    for _ in range(200):
        if not os.path.exists(arq):
            break
        threading.Event().wait(0.02)
    assert not os.path.exists(arq)
    assert not os.path.exists(pasta)


def test_texto_encaminhado_leva_o_rotulo_de_encaminhada(amb):
    cid = "5551999990000@s.whatsapp.net"
    simples = amb.p._como_encaminhada(amb.p._mensagem_de_texto(cid, "oi", ""))
    ctx = simples.extendedTextMessage.contextInfo
    assert simples.extendedTextMessage.text == "oi"
    assert ctx.isForwarded and ctx.forwardingScore == 1
    assert not simples.conversation
    com_ctx = amb.p._como_encaminhada(
        amb.p._mensagem_de_texto("120363@g.us", "@all oi", ""))
    ctx = com_ctx.extendedTextMessage.contextInfo
    assert ctx.isForwarded and ctx.nonJIDMentions == 1


def test_figurinha_com_som_sai_como_stickermessage_com_audio(tmp_path):
    import types as _t
    from aurora_social.midia import envio
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    figura = tmp_path / "f.webp"
    figura.write_bytes(b"RIFF....WEBP")
    audio = tmp_path / "f-audio.ogg"
    audio.write_bytes(b"OggS")

    def up(nome):
        return _t.SimpleNamespace(
            url="https://x/" + nome, DirectPath="/d/" + nome, FileLength=9,
            FileSHA256=b"s" + nome.encode(), FileEncSHA256=b"e" + nome.encode(),
            MediaKey=b"k" + nome.encode(), Handle="")

    class Cliente:
        def upload(self, dados, tipo=None):
            return up("audio" if dados == b"OggS" else "imagem")
    p = object.__new__(wa.ProvedorWhatsApp)
    p.cliente = Cliente()
    anexo = envio.Anexo(str(figura), m.FIGURINHA, "f.webp", "image/webp", 12,
                        largura=300, altura=200, animada=True,
                        audio_caminho=str(audio), audio_mime="audio/ogg; "
                        "codecs=opus", audio_segundos=4)
    msg = p._mensagem_de_midia(anexo, "")
    assert msg.HasField("stickerMessage")
    s = msg.stickerMessage
    assert (s.mimetype, s.width, s.height, s.isAnimated) == (
        "image/webp", 300, 200, True)
    assert s.mediaKey == b"kimagem"
    assert s.audioMessage.seconds == 4 and s.audioMessage.mediaKey == b"kaudio"
    assert s.audioMessage.URL == "https://x/audio"
    # sem audio: so a figurinha
    sem = p._mensagem_de_midia(__import__("dataclasses").replace(
        anexo, audio_caminho=""), "")
    assert not sem.stickerMessage.HasField("audioMessage")
    # com contexto (resposta, temporaria), o contexto entra na figurinha
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import ContextInfo
    com = p._com_contexto(msg, ContextInfo(isForwarded=True))
    assert Message.FromString(com.SerializeToString()).stickerMessage \
        .contextInfo.isForwarded


def test_mensagem_agendada_cifrada_diz_que_nao_abre():
    x = E.Message()
    c = x.conditionalRevealMessage
    c.encPayload = b"\x01\x02\x03"
    c.encIV = b"\x04" * 12
    c.revealKeyID = "abc"
    c.conditionalRevealMessageType = \
        E.ConditionalRevealMessage.SCHEDULED_MESSAGE
    tipo, texto, *_ = wa.conteudo_de(x)
    assert tipo == m.OUTRO
    assert texto.startswith("mensagem agendada do WhatsApp")
    assert not texto.startswith("tipo do WhatsApp")


def test_mensagem_oculta_dos_aparelhos_conectados_diz_para_ver_no_celular():
    x = E.Message()
    x.placeholderMessage.type = E.PlaceholderMessage.MASK_LINKED_DEVICES
    tipo, texto, *_ = wa.conteudo_de(x)
    assert tipo == m.OUTRO
    assert "Veja no celular" in texto
    assert not texto.startswith("tipo do WhatsApp")


def test_mensagem_agendada_fica_guardada_e_abre_com_a_chave(tmp_path):
    import base64
    import types as tipos
    import pytest
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    nev = wa.eventos_do_neonize()
    if getattr(nev, "ScheduledMessageRevealEv", None) is None:
        pytest.skip("neonize sem ScheduledMessageRevealEv (0.10.0): o "
                    "código usa o caminho antigo")
    chave, vetor = b"k" * 32, b"v" * 12
    aberta = E.Message(conversation="Teste as 1629")
    x = E.Message()
    c = x.conditionalRevealMessage
    c.encPayload = AESGCM(chave).encrypt(vetor, aberta.SerializeToString(),
                                         None)
    c.encIV = vetor
    c.revealKeyID = "CHAVE1"
    evento = nev.MessageEv()
    evento.Info.ID = "3A70"
    evento.Info.Timestamp = 1796326190
    evento.Message.CopyFrom(x)

    p = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    p.conta = tipos.SimpleNamespace(id="conta1")
    p.pasta_sessoes = str(tmp_path)
    recebidas = []
    p._ao_receber = lambda cliente, ev: recebidas.append(ev)
    # o pacote cifrado fica guardado, sem virar mensagem
    assert p._guardar_agendada(evento) is True
    assert recebidas == []
    # a chave de outra mensagem nao abre nada
    p._ao_agendada_revelada(None, tipos.SimpleNamespace(
        RevealKeyID="OUTRA", RevealKey=base64.b64encode(chave).decode()))
    assert recebidas == []
    # a chave certa traz o texto real, como mensagem nova
    p._ao_agendada_revelada(None, tipos.SimpleNamespace(
        RevealKeyID="CHAVE1", RevealKey=base64.b64encode(chave).decode()))
    assert len(recebidas) == 1
    assert recebidas[0].Message.conversation == "Teste as 1629"
    assert recebidas[0].Info.ID == "3A70"
    # e o pacote nao fica guardado para sempre
    assert p._agendadas_lidas() == {}
    # mensagem comum nao e tratada como agendada
    comum = nev.MessageEv()
    comum.Message.conversation = "oi"
    assert p._guardar_agendada(comum) is False


def test_agendar_texto_usa_o_agendamento_do_whatsapp(tmp_path):
    import types as tipos
    from datetime import datetime, timedelta
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    enviados, cancelados = [], []

    class Cliente:
        def send_scheduled_message(self, para, msg, chave_id, chave, quando):
            enviados.append((msg, chave_id, chave, quando))
            return tipos.SimpleNamespace(ID="3AAGEND")

        def send_message(self, para, msg):
            cancelados.append(msg)

    p = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    p.conta = tipos.SimpleNamespace(id="conta1")
    p.pasta_sessoes = str(tmp_path)
    p.cliente = Cliente()
    p.banco = tipos.SimpleNamespace(agendadas=lambda conta, cid: [])
    p._conectada = True
    p._jid = lambda cid: cid
    p._mensagem_de_texto = lambda cid, texto, resp, mencoes=None: E.Message(
        conversation=texto)
    registradas = []
    p._registrar_enviada = lambda resp, cid, texto, resp_a="": \
        registradas.append((resp.ID, cid, texto))

    perto = datetime.now() + timedelta(minutes=3)
    longe = datetime.now() + timedelta(days=15)
    ok = datetime.now() + timedelta(hours=1)
    assert not p.agenda_nativa(perto) and not p.agenda_nativa(longe)
    assert p.agenda_nativa(ok)
    assert p.agendamento_local(perto) and not p.agendamento_local(ok)
    assert not p.agendamento_local(ok, com_arquivo=True)

    assert p.agendar_texto("5511@s.whatsapp.net", "ate logo", ok) == (True, "")
    msg, chave_id, chave, quando = enviados[0]
    c = msg.conditionalRevealMessage
    assert c.revealKeyID == chave_id and len(chave) == 32
    aberta = E.Message.FromString(
        AESGCM(chave).decrypt(bytes(c.encIV), bytes(c.encPayload), None))
    assert aberta.conversation == "ate logo"
    assert quando % 60 == 0

    itens = p.agendadas("5511@s.whatsapp.net")
    assert [i["id"] for i in itens] == ["n:3AAGEND"]
    assert itens[0]["texto"] == "ate logo"

    # cancelar manda o MESSAGE_UNSCHEDULE com o id da mensagem
    assert p.cancelar_agendadas("5511@s.whatsapp.net", ["n:3AAGEND"]) == \
        (True, "")
    pm = cancelados[0].protocolMessage
    assert pm.type == pm.MESSAGE_UNSCHEDULE and pm.key.ID == "3AAGEND"
    assert p.agendadas("5511@s.whatsapp.net") == []

    # na hora marcada a mensagem entra na conversa como enviada
    p.agendar_texto("5511@s.whatsapp.net", "agora", ok)
    p._fechar_nativas(time.time() + 7200)
    assert registradas == [("3AAGEND", "5511@s.whatsapp.net", "agora")]
    assert p._minhas_lidas() == {}


def test_agendar_arquivo_usa_o_agendamento_do_whatsapp(tmp_path, monkeypatch):
    import types as tipos
    from datetime import datetime, timedelta
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from aurora_social import config
    from aurora_social.midia import envio
    monkeypatch.setattr(config, "pasta",
                        lambda *partes: str(tmp_path))
    enviados, cancelados = [], []

    class Cliente:
        def send_scheduled_message(self, para, msg, chave_id, chave, quando):
            enviados.append((msg, chave_id, chave, quando))
            return tipos.SimpleNamespace(ID="3AFOTO%d" % len(enviados))

        def send_message(self, para, msg):
            cancelados.append(msg)

    p = wa.ProvedorWhatsApp.__new__(wa.ProvedorWhatsApp)
    p.conta = tipos.SimpleNamespace(id="conta1")
    p.pasta_sessoes = str(tmp_path)
    p.cliente = Cliente()
    p.banco = tipos.SimpleNamespace(agendadas=lambda conta, cid: [])
    p._conectada = True
    p._jid = lambda cid: cid
    p._anexo_que_o_whatsapp_toca = lambda a: a
    p._contexto_da_midia = lambda cid, leg, resp, men: (leg, None)
    p._tem_transferencias = lambda: False
    p._prazo_da_conversa = lambda cid: 0
    p._mensagem_de_midia = lambda a, leg: E.Message(
        documentMessage=E.DocumentMessage(caption=leg, fileName=a.nome))
    registradas = []
    p._registrar_enviada = lambda resp, cid, texto, resp_a="", **kw: \
        registradas.append((resp.ID, cid, texto, kw))

    arquivo = tmp_path / "relatorio.pdf"
    arquivo.write_bytes(b"conteudo")
    anexo = envio.Anexo(str(arquivo), m.DOCUMENTO, "relatorio.pdf",
                        "application/pdf", 8)
    cid = "5511@s.whatsapp.net"
    ok = datetime.now() + timedelta(hours=1)
    assert p.agendar_arquivo(cid, anexo, "veja", ok) == (True, "")
    msg, chave_id, chave, _ = enviados[0]
    c = msg.conditionalRevealMessage
    aberta = E.Message.FromString(
        AESGCM(chave).decrypt(bytes(c.encIV), bytes(c.encPayload), None))
    assert aberta.documentMessage.caption == "veja"
    itens = p.agendadas(cid)
    assert [i["id"] for i in itens] == ["n:3AFOTO1"]
    assert "relatorio.pdf" in itens[0]["texto"] and "veja" in itens[0]["texto"]
    copia = p._minhas_lidas()["3AFOTO1"]["anexo"]["copia"]
    assert os.path.isfile(copia)

    # mudar o horario reagenda a mesma mensagem e fica com a copia
    assert p.mudar_horario_agendada(cid, "n:3AFOTO1",
                                    ok + timedelta(hours=2)) == (True, "")
    assert os.path.isfile(copia)
    assert p.cancelar_agendadas(cid, ["n:3AFOTO2"]) == (True, "")
    assert not os.path.isfile(copia)

    # na hora marcada a midia entra na conversa como enviada
    p.agendar_arquivo(cid, anexo, "", ok)
    p._fechar_nativas(time.time() + 7200)
    assert registradas[0][1:3] == (cid, "")
    assert registradas[0][3]["tipo"] == m.DOCUMENTO
    assert registradas[0][3]["nome_arquivo"] == "relatorio.pdf"
    assert registradas[0][3]["arquivo"][1] is True


def test_presenca_respondida_pelo_endereco_lid_chega_a_conversa(amb):
    """Assinada pelo telefone, a pessoa responde com o endereco LID: a
    resposta tem de chegar a conversa aberta (status no titulo) e a
    verificacao de contatos online."""
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    p = amb.p
    ana = "5551955550001@s.whatsapp.net"
    p.observar_presenca(ana)
    for _ in range(100):
        if getattr(amb.c, "assinadas", None):
            break
        threading.Event().wait(0.02)
    p._ao_presenca(amb.c, types.SimpleNamespace(
        From=jid("lidana", "lid"), Unavailable=False, LastSeen=0))
    e = esperar(amb.fila, ev.Presenca)
    assert (e.conversa_id, e.estado) == (ana, "online")
    assert p._presencas_sem_par == 0


def test_contato_com_a_caixa_da_agenda_pede_ao_celular_que_grave(amb):
    amb.f["Connected"](amb.c, N.Connected())
    assert amb.p.salvar_contato("5551988887777@s.whatsapp.net", "Ana Maria",
                                na_agenda=True)
    acao = amb.c.patches[-1].Mutations[0].Value.contactAction
    assert acao.saveOnPrimaryAddressbook is True


def test_parte_desconhecida_da_meta_ai_mostra_os_textos():
    """Cartao de acao de conector do Muse: le title/body em vez de ficar sem
    suporte."""
    import json as _json
    from aurora_social.provedores import whatsapp as w
    dados = _json.dumps({"sections": [{"view_model": {"primitive": {
        "__typename": "GenAIMuseConnectorActionCardPrimitive",
        "card": {"title": "Conectar o Gmail", "id": "x",
                 "actions": [{"label": "Permitir"}]}}}}]}).encode()
    assert w._texto_da_resposta_unificada(dados) == \
        "Conectar o Gmail\nPermitir"


def test_cartao_de_conectar_da_meta_ai_vira_texto_e_botao():
    """Cartao CONNECT do Muse: texto com o servico e botao com o link."""
    import json as _json
    from aurora_social.provedores import whatsapp as w
    prim = {"__typename": "GenAIMuseConnectorActionCardPrimitive",
            "action": "CONNECT", "title": "GitHub", "subtitle": "Repositórios",
            "action_url": "https://exemplo.test/conectar?x=1"}
    assert w._texto_de_primitivo(prim) == (chr(10).join(["A Meta AI oferece conectar GitHub.", "Repositórios"]))
    dados = _json.dumps({"sections": [{"view_model": {"primitive": prim}}]})
    from neonize.proto.waE2E.WAWebProtobufsE2E_pb2 import Message
    msg = Message()
    msg.richResponseMessage.unifiedResponse.data = dados.encode()
    assert w.botoes_do_whatsapp(msg) == [("Conectar GitHub", "https://exemplo.test/conectar?x=1")]
    # link que nao e http: sem botao
    prim["action_url"] = "meta://x"
    msg.richResponseMessage.unifiedResponse.data = _json.dumps(
        {"sections": [{"view_model": {"primitive": prim}}]}).encode()
    assert w.botoes_do_whatsapp(msg) == []


def test_conversa_pelo_lid_passa_para_o_telefone_e_ganha_o_nome(amb):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    lid, pn = "lid1@lid", "5551977776666@s.whatsapp.net"
    amb.p._conversas.clear()
    for c in (m.Conversa("w1", lid, wa.SEM_NOME, "whatsapp", data=9),
              m.Conversa("w1", pn, "+5551977776666", "whatsapp", data=3)):
        amb.p._conversas[c.id] = c
    amb.banco.salvar_conversas(list(amb.p._conversas.values()))
    amb.banco.salvar_mensagens([m.Mensagem("w1", lid, "X1", data=9,
                                           texto="oi")])
    amb.p._apelidos[pn] = "Luiz Perfil"
    amb.p._unir_conversas_lid()
    assert list(amb.p._conversas) == [pn]
    conv = amb.p._conversas[pn]
    assert conv.nome == "Luiz Perfil" and conv.data == 9
    assert [x.id for x in amb.banco.mensagens("w1", pn, 50)] == ["X1"]
    assert [c.id for c in amb.banco.conversas("w1")] == [pn]
    # o historico tambem pergunta ao WhatsApp quando o pacote nao traz o par
    amb.p._lid_para_numero.clear()
    assert amb.p._normalizar_id("lid1@lid") == pn
    assert amb.p._normalizar_id("outro@lid") == "outro@lid"


def test_opcoes_da_meta_ai_ignoram_o_aviso_de_midia_no_fim():
    rica = E.Message(richResponseMessage=E.Message().richResponseMessage
                     .__class__())
    texto = ("Preparo o XLSX?\n\n1. Prepara o XLSX\n2. Por enquanto não\n"
             "A mídia nessa mensagem pode ser visualizada no WhatsApp em um "
             "dispositivo compatível.")
    acoes = wa.opcoes_da_meta_ai(rica, texto)
    assert [a["texto"] for a in acoes] == ["Prepara o XLSX",
                                           "Por enquanto não"]
    assert wa.opcoes_da_meta_ai(rica, "Oi\nA mídia nessa mensagem") == []


def _resposta_do_muse_com_arquivo():
    import base64
    import json as _j
    envelope = {"file_metadata": {
        "sandbox://workspace/auditoria.md": {
            "encrypted_media": {
                "direct_path": "/v/t62.7119-24/abc_n.enc?ccb=11-4",
                "file_enc_sha256_b64": base64.b64encode(b"e" * 32).decode(),
                "file_length": 15686,
                "file_sha256_b64": base64.b64encode(b"s" * 32).decode(),
                "media_key_b64": base64.b64encode(b"k" * 32).decode(),
                "media_key_timestamp_ms": 1797621710000,
                "media_type": "document", "mime_type": "text/markdown"},
            "filename": "auditoria-2026-12-18.md",
            "mime_type": "text/markdown", "size_bytes": 15686}},
        "inline_widgets": []}
    dados = {"sections": [
        {"view_model": {"primitive": {
            "__typename": "GenAIMarkdownTextUXPrimitive",
            "text": "Veja o arquivo."}}},
        {"view_model": {"primitive": {
            "__typename": "GenAIMarkdownTextUXPrimitive",
            "text": "Documento: ⁨Auditoria⁩"}}},
        {"view_model": {"primitive": {
            "__typename": "GenAIMarkdownTextUXPrimitive",
            "text": "Preparo?\n\n1. Sim\n2. Não"}}},
        {"view_model": {"primitive": {
            "__typename": "GenAIMarkdownTextUXPrimitive",
            "text": "A mídia nessa mensagem pode ser visualizada no WhatsApp "
                    "em um dispositivo compatível."}}}],
        "passthrough_payload": {"jarvis_envelope": _j.dumps(envelope)}}
    campos = {"messageType": 1}
    x = E.Message().richResponseMessage.__class__(**campos)
    x.unifiedResponse.data = _j.dumps(dados).encode()
    return E.Message(richResponseMessage=x)


def test_resposta_do_muse_com_arquivo_vira_documento_baixavel():
    interna = _resposta_do_muse_com_arquivo()
    tipo, texto, _s, nome, tamanho = wa.conteudo_de(interna)
    assert tipo == m.DOCUMENTO and nome == "auditoria-2026-12-18.md"
    assert tamanho == 15686
    assert "Documento:" not in texto and "A mídia nessa" not in texto
    assert "Veja o arquivo." in texto
    ficha = E.Message.FromString(wa.ficha_de(interna))
    d = ficha.documentMessage
    assert d.directPath.startswith("/v/t62.7119-24/") and d.mediaKey == b"k" * 32
    assert d.mimetype == "text/markdown"
    assert [a["texto"] for a in wa.opcoes_da_meta_ai(interna, texto)] \
        == ["Sim", "Não"]


def _muse_com_dois_arquivos():
    import base64
    import json as _j

    def arq(nome, k):
        return {"encrypted_media": {
            "direct_path": "/v/t62.7119-24/%s_n.enc" % nome,
            "file_enc_sha256_b64": base64.b64encode(b"e" * 32).decode(),
            "file_length": 1000 + k,
            "file_sha256_b64": base64.b64encode(b"s" * 32).decode(),
            "media_key_b64": base64.b64encode(bytes([k]) * 32).decode(),
            "media_key_timestamp_ms": 1797621710000},
            "filename": nome + ".md", "mime_type": "text/markdown",
            "size_bytes": 1000 + k}
    envelope = {"file_metadata": {"a/Mapeamento": arq("Mapeamento", 1),
                                  "a/Plano": arq("Plano", 2)}}
    texto = ("Mandei dois.\nDocument: ⁨Mapeamento inicial⁩\n"
             "Document: ⁨Plano inicial⁩\nMedia in this message can be "
             "viewed in ⁨WhatsApp⁩ on a device that supports it.")
    dados = {"sections": [{"view_model": {"primitive": {
        "__typename": "GenAIMarkdownTextUXPrimitive", "text": texto}}}],
        "passthrough_payload": {"jarvis_envelope": _j.dumps(envelope)}}
    x = E.Message().richResponseMessage.__class__(messageType=1)
    x.unifiedResponse.data = _j.dumps(dados).encode()
    return E.Message(richResponseMessage=x)


def test_muse_com_dois_arquivos_tem_botao_e_uma_ficha_por_arquivo():
    interna = _muse_com_dois_arquivos()
    tipo, texto, _s, nome, _t = wa.conteudo_de(interna)
    assert tipo == m.TEXTO and nome == ""
    assert texto == "Mandei dois."
    acoes = wa.anexos_da_meta_ai(interna, "ABC")
    assert len(acoes) == 1 and acoes[0]["tipo"] == "anexos"
    assert acoes[0]["rotulo"] == "Ver arquivos anexados (2)"
    assert [(a["id"], a["nome"], a["tamanho"])
            for a in acoes[0]["arquivos"]] == [
        ("ABC#1", "Mapeamento.md", 1001), ("ABC#2", "Plano.md", 1002)]
    fichas = dict(wa.fichas_dos_anexos(interna, "ABC"))
    assert set(fichas) == {"ABC#1", "ABC#2"}
    d = E.Message.FromString(fichas["ABC#2"]).documentMessage
    assert d.fileName == "Plano.md" and d.mediaKey == bytes([2]) * 32


def test_muse_com_um_arquivo_nao_tem_botao_de_anexos():
    interna = _resposta_do_muse_com_arquivo()
    assert wa.anexos_da_meta_ai(interna, "X") == []
    assert wa.fichas_dos_anexos(interna, "X") == []


def test_opcoes_ignoram_o_aviso_de_midia_em_ingles():
    texto = ("Quer?\n\n1. Sim\n2. Não\nMedia in this message can be viewed "
             "in ⁨WhatsApp⁩ on a device that supports it.")
    rica = E.Message(richResponseMessage=E.Message().richResponseMessage
                     .__class__())
    assert [a["texto"] for a in wa.opcoes_da_meta_ai(rica, texto)]         == ["Sim", "Não"]


def test_opcao_numerada_unica_do_muse_vira_botao():
    rica = E.Message(richResponseMessage=E.Message().richResponseMessage.__class__())
    texto = ("Queres que eu crie essas conversas?\n\n"
             "1. Cria as conversas por assunto no app do Muse pra mim")
    acoes = wa.opcoes_da_meta_ai(rica, texto)
    assert [a["texto"] for a in acoes] == [
        "Cria as conversas por assunto no app do Muse pra mim"]
    assert wa.opcoes_da_meta_ai(E.Message(), texto) == []


def _muse_com_n_arquivos(n):
    import base64
    import json as _j
    meta = {}
    for k in range(1, n + 1):
        meta["a/f%d" % k] = {"encrypted_media": {
            "direct_path": "/v/t62.7119-24/f%d_n.enc" % k,
            "file_enc_sha256_b64": base64.b64encode(b"e" * 32).decode(),
            "file_length": 1000 + k,
            "file_sha256_b64": base64.b64encode(b"s" * 32).decode(),
            "media_key_b64": base64.b64encode(bytes([k]) * 32).decode(),
            "media_key_timestamp_ms": 1797621710000},
            "filename": "f%d.md" % k, "mime_type": "text/markdown",
            "size_bytes": 1000 + k}
    texto = "Segue.\n" + "".join("Documento: ⁨f%d⁩\n" % k
                                 for k in range(1, n + 1))
    texto += "A mídia nessa mensagem pode ser visualizada no WhatsApp."
    dados = {"sections": [{"view_model": {"primitive": {
        "__typename": "GenAIMarkdownTextUXPrimitive", "text": texto}}}],
        "passthrough_payload": {"jarvis_envelope": _j.dumps(
            {"file_metadata": meta})}}
    x = E.Message().richResponseMessage.__class__(messageType=1)
    x.unifiedResponse.data = _j.dumps(dados).encode()
    return E.Message(richResponseMessage=x)


@pytest.mark.parametrize("n", [1, 2, 3, 7, 10, 50])
def test_muse_com_qualquer_numero_de_arquivos(n):
    interna = _muse_com_n_arquivos(n)
    tipo, texto, _s, nome, _t = wa.conteudo_de(interna)
    acoes = wa.anexos_da_meta_ai(interna, "ID")
    fichas = wa.fichas_dos_anexos(interna, "ID")
    if n == 1:
        assert tipo == m.DOCUMENTO and nome == "f1.md"
        assert acoes == [] and fichas == []
        assert wa.ficha_de(interna)
    else:
        assert tipo == m.TEXTO and texto == "Segue."
        assert acoes[0]["rotulo"] == "Ver arquivos anexados (%d)" % n
        assert [a["id"] for a in acoes[0]["arquivos"]] == [
            "ID#%d" % k for k in range(1, n + 1)]
        assert [i for i, _ in fichas] == [a["id"] for a in acoes[0]["arquivos"]]


@pytest.mark.parametrize("n", [1, 2, 3, 7, 10, 12, 50])
def test_muse_com_qualquer_numero_de_opcoes(n):
    rica = E.Message(richResponseMessage=E.Message().richResponseMessage.__class__())
    texto = "Escolhe:\n\n" + "\n".join("%d. Opção %d" % (k, k)
                                       for k in range(1, n + 1))
    acoes = wa.opcoes_da_meta_ai(rica, texto)
    assert [a["texto"] for a in acoes] == ["Opção %d" % k
                                           for k in range(1, n + 1)]


@pytest.mark.parametrize("n", [1, 3])
def test_edicao_do_muse_traz_os_arquivos(amb, n):
    amb.f["Connected"](amb.c, N.Connected())
    esperar(amb.fila, ev.ContaPronta)
    kw = dict(chat="1807055946647697", servidor="bot", pushname="Meta AI")
    amb.f["Message"](amb.c, evento("B1", E.Message(conversation="Claro —"),
                                   **kw))
    esperar(amb.fila, ev.MensagemNova)
    edicao = E.Message(protocolMessage=E.ProtocolMessage(
        key=_chave("B1"), type=E.ProtocolMessage.MESSAGE_EDIT,
        editedMessage=_muse_com_n_arquivos(n)))
    amb.f["Message"](amb.c, evento("B2", edicao, **kw))
    a = esperar(amb.fila, ev.MensagemAtualizada)
    cid = a.conversa_id
    if n == 1:
        assert a.mensagem.tipo == m.DOCUMENTO
        assert a.mensagem.nome_arquivo == "f1.md"
        assert amb.banco.ficha("w1", cid, "B1")
    else:
        acoes = m.extras_de(a.mensagem)["acoes"]
        assert acoes[0]["rotulo"] == "Ver arquivos anexados (3)"
        assert amb.banco.ficha("w1", cid, "B1#3")


def test_variantes_de_documento_do_muse():
    doc = E.Message(documentMessage=E.DocumentMessage(
        mimetype="video/mp4", directPath="/v/x", mediaKey=b"k" * 32,
        fileEncSHA256=b"e", fileSHA256=b"s", fileLength=10))
    v = wa.variantes_de_documento(doc)
    assert [[f.name for f, _ in m.ListFields()][0] for m in v] == \
        ["videoMessage", "audioMessage", "imageMessage"]
    assert v[0].videoMessage.mediaKey == b"k" * 32
    assert wa.variantes_de_documento(E.Message(conversation="x")) == []


def test_extensao_pelo_conteudo(tmp_path):
    from aurora_social.midia import armazem
    casos = {b"\x89PNG\r\n\x1a\n" + b"0" * 8: ".png",
             b"\xff\xd8\xff\xe0" + b"0" * 12: ".jpg",
             b"RIFF\0\0\0\0WEBPVP8 ": ".webp",
             b"\0\0\0\x18ftypmp42" + b"0" * 4: ".mp4",
             b"%PDF-1.7\n": ".pdf", b"texto qualquer": ""}
    for n, (dados, ext) in enumerate(casos.items()):
        p = tmp_path / ("a%d" % n)
        p.write_bytes(dados)
        assert armazem.extensao_pelo_conteudo(str(p)) == ext
    assert armazem.extensao_pelo_conteudo(str(tmp_path / "nao")) == ""
