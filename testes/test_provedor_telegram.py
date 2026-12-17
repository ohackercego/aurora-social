# SPDX-License-Identifier: GPL-3.0-or-later
"""Provedor do Telegram com um cliente simulado (sem rede).

Roda o provedor de verdade, na thread dele, e confere os eventos que chegam
a 'interface' e o que fica gravado no banco.
"""
import asyncio
import datetime
import os
import queue
import struct
import threading
import time
import types

import pytest
from telethon import errors

from aurora_social.armazenamento.banco import Banco
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import modelos as m
from aurora_social.provedores import base
from aurora_social.provedores import telegram as tg

DATA = datetime.datetime(2026, 10, 13, 18, 0, tzinfo=datetime.timezone.utc)


def mensagem(id, texto="", out=False, sender=None, **extra):
    campos = dict(id=id, message=texto, out=out, sender=sender, date=DATA,
                  action=None, reply_to=None, post_author=None, media=None,
                  web_preview=None, file=None)
    for k in ("voice", "video_note", "gif", "video", "sticker", "photo",
              "audio", "document", "poll", "geo", "contact"):
        campos[k] = None
    campos.update(extra)
    return types.SimpleNamespace(**campos)


ANA = types.SimpleNamespace(first_name="Ana", last_name="Silva",
                            username="ana", title=None)


# ------------------------------------------------------------ conversao
def test_converter_texto_recebido():
    x = tg.converter(mensagem(7, "Oi", sender=ANA), "t1", 10)
    assert (x.id, x.conversa_id, x.autor, x.minha, x.tipo, x.texto) == (
        "7", "10", "Ana Silva", False, m.TEXTO, "Oi")
    assert x.data == DATA.timestamp()


def test_converter_minha_lida_e_resposta():
    resp = types.SimpleNamespace(reply_to_msg_id=5)
    x = tg.converter(mensagem(8, "ok", out=True, reply_to=resp), "t1", 10,
                     lidas_ate=8)
    assert x.minha and x.estado == m.LIDA and x.resposta_a == "5"
    y = tg.converter(mensagem(9, "e?", out=True), "t1", 10, lidas_ate=8)
    assert y.estado == m.ENVIADA


def test_converter_midias():
    arq = types.SimpleNamespace(duration=12.4, name="", size=3000)
    voz = tg.converter(mensagem(1, voice=object(), document=object(),
                                media=object(), file=arq), "t1", 1)
    assert voz.tipo == m.VOZ and voz.segundos == 12
    doc_arq = types.SimpleNamespace(duration=None, name="a.pdf", size=2048)
    doc = tg.converter(mensagem(2, "veja", document=object(), media=object(),
                                file=doc_arq), "t1", 1)
    assert (doc.tipo, doc.nome_arquivo, doc.tamanho, doc.texto) == (
        m.DOCUMENTO, "a.pdf", 2048, "veja")
    link = tg.converter(mensagem(3, "https://x", media=object(),
                                 web_preview=object()), "t1", 1)
    assert link.tipo == m.TEXTO


def test_converter_enquete_e_servico():
    poll = types.SimpleNamespace(poll=types.SimpleNamespace(
        question=types.SimpleNamespace(text="Pizza?")))
    x = tg.converter(mensagem(4, media=object(), poll=poll), "t1", 1)
    assert x.tipo == m.OUTRO and x.texto == "enquete: Pizza?"
    assert tg.converter(mensagem(5, action=object()), "t1", 1) is None


def test_canal_usa_assinatura_ou_nome_da_conversa():
    x = tg.converter(mensagem(6, "post", post_author="Redação"), "t1", 1,
                     nome_padrao="Canal")
    assert x.autor == "Redação"
    y = tg.converter(mensagem(7, "post"), "t1", 1, nome_padrao="Canal")
    assert y.autor == "Canal"


# ------------------------------------------------- provedor de verdade
class ClienteFalso:
    def __init__(self, autorizado=True, codigo_certo="12345", senha=None):
        self.autorizado = autorizado
        self.codigo_certo = codigo_certo
        self.senha = senha
        self.enviadas = []
        self.lidas = []
        self.requisicoes = []
        self.apagadas = []
        self.pedidos_codigo = []
        self.handlers = []
        self.desconectou = False

    async def connect(self):
        pass

    async def disconnect(self):
        self.desconectou = True

    async def is_user_authorized(self):
        return self.autorizado

    async def send_code_request(self, telefone):
        if telefone == "+5500000000000":
            raise errors.PhoneNumberInvalidError(None)
        self.pedidos_codigo.append(telefone)

    async def sign_in(self, telefone=None, codigo=None, password=None):
        if password is not None:
            if password != self.senha:
                raise errors.PasswordHashInvalidError(None)
            self.autorizado = True
            return
        if codigo != self.codigo_certo:
            raise errors.PhoneCodeInvalidError(None)
        if self.senha:
            raise errors.SessionPasswordNeededError(None)
        self.autorizado = True

    async def get_me(self):
        return types.SimpleNamespace(first_name="Juan", last_name="",
                                     username="", title=None,
                                     phone="5551999998888")

    def add_event_handler(self, f, evento):
        self.handlers.append(f)

    async def iter_dialogs(self, limit=None, folder=None, archived=None):
        if folder == 1:
            yield types.SimpleNamespace(
                id=77, name="Velha", unread_count=0, date=DATA, folder_id=1,
                input_entity="peer77", is_group=False, is_channel=False,
                dialog=types.SimpleNamespace(read_outbox_max_id=0))
            return
        for d in (
            types.SimpleNamespace(
                id=10, name="Ana", unread_count=2, date=DATA,
                input_entity="peer10", is_group=False, is_channel=False,
                dialog=types.SimpleNamespace(read_outbox_max_id=3)),
            types.SimpleNamespace(
                id=-100, name="Família", unread_count=0, date=None,
                input_entity="peer-100", is_group=True, is_channel=True,
                dialog=types.SimpleNamespace(read_outbox_max_id=0))):
            yield d

    async def iter_messages(self, ent, limit=None):
        for i in (4, 3, 2):
            yield mensagem(i, "m%d" % i, out=(i == 3), sender=ANA)
        yield mensagem(1, action=object())

    async def get_input_entity(self, id):
        return "peer%d" % id

    async def get_entity(self, usuario):
        self.buscas = getattr(self, "buscas", [])
        self.buscas.append(usuario)
        if usuario == "naoexiste":
            raise ValueError("sem usuario")
        return types.SimpleNamespace(id=777, first_name="Bia", last_name="",
                                     username=usuario, title=None)

    async def send_message(self, ent, texto="", reply_to=None,
                           link_preview=True, file=None):
        if texto == "falhar":
            raise errors.ChatWriteForbiddenError(None)
        if file is not None:
            self.enquetes = getattr(self, "enquetes", []) + [file]
            poll = file.poll
            return types.SimpleNamespace(
                id=98, message="", out=True, date=DATA, action=None,
                poll=types.SimpleNamespace(poll=types.SimpleNamespace(
                    id=555, question=poll.question, answers=poll.answers,
                    multiple_choice=poll.multiple_choice, closed=False,
                    public_voters=poll.public_voters), results=None),
                media=object(), sender=None, post_author="")
        self.enviadas.append((ent, texto, reply_to))
        return mensagem(99, texto, out=True)

    async def send_file(self, ent, caminho, caption=None,
                        force_document=False, voice_note=False,
                        attributes=None, **kw):
        if caption == "falhar":
            raise errors.ChatWriteForbiddenError(None)
        self.arquivos = getattr(self, "arquivos", [])
        self.arquivos.append(dict(ent=ent, caminho=caminho, caption=caption,
                                  documento=force_document,
                                  voz=voice_note, atributos=attributes))
        extra = dict(voice=object()) if voice_note else dict(
            document=object())
        return mensagem(100, caption or "", out=True, media=object(),
                        file=types.SimpleNamespace(
                            duration=3, name="", size=os.path.getsize(
                                caminho)), **extra)

    async def get_messages(self, ent, ids=None, limit=None):
        if limit is not None:
            return [mensagem(77)]
        if ids == 404:
            return None
        grande = ids == 500
        return mensagem(ids, media=object(), photo=object(),
                        file=types.SimpleNamespace(
                            mime_type="video/mp4" if grande else "image/png",
                            size=len(self.conteudo_grande) if grande else 0))

    async def download_media(self, msg, file=None, progress_callback=None):
        if self.falha_download:
            raise OSError("rede")
        progress_callback(50, 100)
        progress_callback(100, 100)
        with open(file, "wb") as f:
            f.write(b"png")

    sem_foto = False

    async def download_profile_photo(self, ent, file=None):
        self.fotos = getattr(self, "fotos", []) + [(ent.id, file)]
        return None if self.sem_foto else b"\xff\xd8\xff"

    falha_download = False
    conteudo_grande = bytes((i * 7) % 251 for i in range(
        5 * 512 * 1024 + 1000))        # 5 partes e meia

    async def iter_download(self, media, offset=0, stride=None,
                            chunk_size=None, request_size=None, limit=None,
                            file_size=None):
        self.pedidos_partes = getattr(self, "pedidos_partes", [])
        for k in range(limit):
            ini = offset + k * stride
            self.pedidos_partes.append(ini)
            yield self.conteudo_grande[ini:ini + chunk_size]

    async def send_read_acknowledge(self, ent, clear_mentions=False,
                                    clear_reactions=False, **k):
        self.lidas.append(ent)
        self.limpou = (clear_mentions, clear_reactions)
        self.lida_ate = k.get("max_id")

    async def delete_messages(self, ent, ids, revoke=True):
        self.apagadas.append((ent, list(ids), revoke))

    async def __call__(self, requisicao):
        self.requisicoes.append(requisicao)


class Provedor(tg.ProvedorTelegram):
    def __init__(self, cliente, *a, **k):
        super().__init__(*a, **k)
        self._falso = cliente

    def _novo_cliente(self):
        return self._falso


@pytest.fixture
def ambiente(tmp_path):
    fila = queue.Queue()
    barramento = ev.Barramento()
    barramento.ouvir(fila.put)
    banco = Banco(str(tmp_path / "t.db"))
    respostas = {}

    def pedir(etapa, erro):
        lista = respostas.get(etapa, [])
        return lista.pop(0) if lista else None

    def criar(cliente, telefone="", nova=False):
        conta = m.Conta("t1", "telegram", telefone)
        p = Provedor(cliente, conta, barramento, banco, pedir, (1, "x" * 32),
                     str(tmp_path), perguntar_telefone=nova)
        return p
    yield types.SimpleNamespace(fila=fila, banco=banco, criar=criar,
                                respostas=respostas)
    banco.fechar()


def esperar(fila, tipo, segundos=5):
    while True:
        e = fila.get(timeout=segundos)
        if isinstance(e, tipo):
            return e


class ClienteQueFalhaAoConectar(ClienteFalso):
    erro = struct.error("'i' format requires ...")
    desconexoes = 0

    async def connect(self):
        raise self.erro

    async def disconnect(self):
        self.desconexoes += 1


def test_falha_ao_conectar_desliga_o_cliente_e_avisa(ambiente):
    cliente = ClienteQueFalhaAoConectar()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        aviso = esperar(ambiente.fila, ev.Aviso)
        assert aviso.grave and "Não consegui conectar" in aviso.texto
        assert cliente.desconexoes == 1
    finally:
        p.parar()


def test_falha_de_rede_ao_conectar_tambem_desliga_e_diz_que_sem_conexao(
        ambiente):
    cliente = ClienteQueFalhaAoConectar()
    cliente.erro = ConnectionError("rede")
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        assert "Sem conexão" in esperar(ambiente.fila, ev.Aviso).texto
        assert cliente.desconexoes == 1
    finally:
        p.parar()


def test_sessao_salva_conecta_e_lista_conversas(ambiente):
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        pronta = esperar(ambiente.fila, ev.ContaPronta)
        assert pronta.telefone == "+5551999998888" and pronta.nome == "Juan"
        convs = esperar(ambiente.fila, ev.ConversasAtualizadas).conversas
        assert [(c.nome, c.tipo, c.nao_lidas, c.arquivada) for c in convs] == [
            ("Ana", "privada", 2, False), ("Família", "grupo", 0, False),
            ("Velha", "privada", 0, True)]       # a da pasta de arquivadas
        assert len(ambiente.banco.conversas("t1")) == 3
        assert [c.arquivada for c in ambiente.banco.conversas("t1")
                if c.nome == "Velha"] == [True]
        assert len(cliente.handlers) == 11

        p.carregar_mensagens("10")
        msgs = esperar(ambiente.fila, ev.MensagensCarregadas).mensagens
        assert [x.id for x in msgs] == ["2", "3", "4"]   # sem a de servico
        assert msgs[1].minha and msgs[1].estado == m.LIDA  # 3 <= lidas_ate
        assert len(ambiente.banco.mensagens("t1", "10")) == 3

        p.enviar_texto("10", "olá", resposta_a="4")
        nova = esperar(ambiente.fila, ev.MensagemNova)
        assert nova.enviada_daqui and nova.mensagem.id == "99"
        assert cliente.enviadas == [("peer10", "olá", 4)]

        p.enviar_texto("10", "falhar")
        falha = esperar(ambiente.fila, ev.EnvioFalhou)
        assert "permissão" in falha.motivo and falha.texto == "falhar"

        p.marcar_como_lida("10")
        p.carregar_mensagens("-100")   # garante que a anterior terminou
        esperar(ambiente.fila, ev.MensagensCarregadas)
        assert cliente.lidas == ["peer10"]
        assert ambiente.banco.conversas("t1")[0].nao_lidas == 0
    finally:
        p.parar()
    assert cliente.desconectou


def test_login_com_erros_e_senha(ambiente):
    cliente = ClienteFalso(autorizado=False, senha="segredo")
    ambiente.respostas.update({
        base.PEDIR_TELEFONE: ["12", "+5500000000000", "51 99999 8888"],
        base.PEDIR_CODIGO: ["111", "1 2 3 4 5"],
        base.PEDIR_SENHA: ["errada", "segredo"],
    })
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        assert cliente.pedidos_codigo == ["+5551999998888"]
        assert ambiente.respostas[base.PEDIR_SENHA] == []
    finally:
        p.parar()


def test_conta_nova_pergunta_o_numero_mesmo_com_sugestao(ambiente):
    cliente = ClienteFalso(autorizado=False)
    ambiente.respostas.update({base.PEDIR_TELEFONE: ["51 98888 7777"],
                               base.PEDIR_CODIGO: ["12345"]})
    p = ambiente.criar(cliente, telefone="+5551999998888", nova=True)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        assert cliente.pedidos_codigo == ["+5551988887777"]
    finally:
        p.parar()


def test_login_cancelado(ambiente):
    cliente = ClienteFalso(autorizado=False)
    p = ambiente.criar(cliente, telefone="+5551999998888")
    p.iniciar()   # nao ha resposta para o codigo: pedir devolve None
    try:
        e = esperar(ambiente.fila, ev.EstadoConta)
        while e.estado != ev.PRECISA_LOGIN:
            e = esperar(ambiente.fila, ev.EstadoConta)
        assert e.detalhe == "login cancelado"
    finally:
        p.parar()


def test_mensagem_recebida_e_leitura(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        receber, ler, *_ = cliente.handlers

        async def chegar():
            async def get_chat():
                return ANA

            async def get_input_chat():
                return "peer88"
            evento = types.SimpleNamespace(
                message=mensagem(50, "nova", sender=ANA), chat_id=88,
                is_group=False, is_channel=False, get_chat=get_chat,
                get_input_chat=get_input_chat)
            await receber(evento)
            await ler(types.SimpleNamespace(chat_id=10, max_id=4))
        asyncio.run_coroutine_threadsafe(chegar(), p._loop).result(5)
        nova = esperar(ambiente.fila, ev.MensagemNova)
        assert not nova.enviada_daqui and nova.conversa.nome == "Ana Silva"
        assert nova.conversa.nao_lidas == 1
        leitura = esperar(ambiente.fila, ev.LeituraConfirmada)
        assert (leitura.conversa_id, leitura.ate_id) == ("10", 4)
    finally:
        p.parar()


def test_voz_ouvida_aqui_avisa_o_telegram_e_ouvida_la_marca_aqui(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        voz = m.Mensagem("t1", "10", "60", tipo=m.VOZ, segundos=5,
                         data=time.time())
        ambiente.banco.salvar_mensagens([voz])
        # tocada aqui: o Telegram recebe a leitura do conteudo
        p.marcar_ouvida(voz)
        def leituras():
            return [r for r in cliente.requisicoes if hasattr(r, "id")]
        for _ in range(100):
            if leituras():
                break
            time.sleep(0.05)
        assert leituras()[0].id == [60]
        # tocada no celular: a mensagem passa a constar ouvida
        conteudo_lido = cliente.handlers[4]
        asyncio.run_coroutine_threadsafe(
            conteudo_lido(types.SimpleNamespace(messages=[60])),
            p._loop).result(5)
        e = esperar(ambiente.fila, ev.MensagemAtualizada)
        assert e.motivo == "ouvida" and m.extras_de(e.mensagem)["ouvida"]
        assert m.extras_de(
            ambiente.banco.mensagem("t1", "10", "60"))["ouvida"]
    finally:
        p.parar()


def test_manter_apagadas_no_telegram_marca_em_vez_de_remover(
        ambiente, monkeypatch):
    import asyncio
    monkeypatch.setitem(m.MANTER, "apagadas", True)
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        ambiente.banco.salvar_mensagens([
            m.Mensagem("t1", "10", "61", texto="oi", data=time.time()),
            m.Mensagem("t1", "10", "62", texto="meu", minha=True,
                       data=time.time())])
        apagadas = cliente.handlers[3]
        asyncio.run_coroutine_threadsafe(
            apagadas(types.SimpleNamespace(deleted_ids=[61, 62],
                                           chat_id=None)),
            p._loop).result(5)
        a = esperar(ambiente.fila, ev.MensagemAtualizada)
        assert (a.mensagem.id, a.motivo) == ("61", "apagada")
        assert a.mensagem.texto == "oi"
        assert m.extras_de(a.mensagem)["apagada_pelo_autor"]
        # a minha, apagada em outro aparelho, continua sendo removida
        e = esperar(ambiente.fila, ev.MensagemApagadaNoCelular)
        assert e.mensagem_id == "62"
    finally:
        p.parar()


def test_manter_do_celular_no_telegram_mantem_a_minha_apagada_em_outro(
        ambiente, monkeypatch):
    import asyncio
    monkeypatch.setitem(m.MANTER, "do_celular", True)
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        ambiente.banco.salvar_mensagens([
            m.Mensagem("t1", "10", "61", texto="oi", data=time.time()),
            m.Mensagem("t1", "10", "62", texto="meu", minha=True,
                       data=time.time())])
        apagadas = cliente.handlers[3]
        asyncio.run_coroutine_threadsafe(
            apagadas(types.SimpleNamespace(deleted_ids=[61, 62],
                                           chat_id=None)),
            p._loop).result(5)
        # a de outra pessoa continua sendo removida (opcao "apagadas" desligada)
        e = esperar(ambiente.fila, ev.MensagemApagadaNoCelular)
        assert e.mensagem_id == "61"
        # a minha, apagada em outro aparelho: mantida (opcao do_celular)
        a = esperar(ambiente.fila, ev.MensagemAtualizada)
        assert (a.mensagem.id, a.motivo) == ("62", "apagada")
        assert m.extras_de(a.mensagem)["apagada_pelo_autor"]
    finally:
        p.parar()


def test_mensagem_apagada_no_celular_e_apagada_daqui(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        ambiente.banco.salvar_mensagens([
            m.Mensagem("t1", "10", "61", texto="oi", data=time.time())])
        apagadas = cliente.handlers[3]
        asyncio.run_coroutine_threadsafe(
            apagadas(types.SimpleNamespace(deleted_ids=[61], chat_id=None)),
            p._loop).result(5)
        e = esperar(ambiente.fila, ev.MensagemApagadaNoCelular)
        assert (e.conversa_id, e.mensagem_id) == ("10", "61")
        # apagada aqui: o Telegram recebe o pedido, para todos ou so para mim
        x = m.Mensagem("t1", "10", "61")
        assert p.apagar_mensagem(x, para_todos=True)
        for _ in range(100):
            if cliente.apagadas:
                break
            time.sleep(0.05)
        assert cliente.apagadas == [("peer10", [61], True)]
    finally:
        p.parar()


def test_foto_de_perfil_do_contato_e_do_grupo(ambiente):
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    assert p.FOTO_DO_CONTATO and p.FOTO_DO_GRUPO
    assert p.foto_do_contato("10") == (False, "Sem conexão com o Telegram.")
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        assert p.foto_do_contato("10") == (True, b"\xff\xd8\xff")
        assert p.foto_do_grupo("-100") == (True, b"\xff\xd8\xff")
        assert cliente.fotos == [(777, bytes), (777, bytes)]
        cliente.sem_foto = True
        ok, texto = p.foto_do_contato("10")
        assert not ok and texto.startswith("Este contato não tem foto")
        ok, texto = p.foto_do_grupo("-100")
        assert not ok and texto.startswith("Este grupo não tem foto")
    finally:
        p.parar()


def test_baixar_arquivo(ambiente, tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    from aurora_social.midia import armazem
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        x = m.Mensagem("t1", "10", "7", tipo=m.FOTO)
        feitos = []
        caminho = p.baixar_arquivo(x, armazem.caminho_base(x), feitos.append,
                                   lambda: False)
        assert caminho.endswith(".png") and open(caminho, "rb").read() == \
            b"png"
        assert feitos == [0, 50, 100, 100]
        assert not os.path.exists(caminho + ".parte")

        with pytest.raises(base.DownloadCancelado):
            p.baixar_arquivo(x, armazem.caminho_base(x), lambda v: None,
                             lambda: True)
        with pytest.raises(base.ErroMidia, match="não tem mais"):
            p.baixar_arquivo(m.Mensagem("t1", "10", "404", tipo=m.FOTO),
                             armazem.caminho_base(x), lambda v: None,
                             lambda: False)
        cliente.falha_download = True
        with pytest.raises(base.ErroMidia, match="não entregou"):
            p.baixar_arquivo(x, armazem.caminho_base(x) + "2",
                             lambda v: None, lambda: False)
    finally:
        p.parar()


def test_baixar_arquivo_grande_em_partes_paralelas(ambiente, tmp_path,
                                                   monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    from aurora_social.midia import armazem
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        x = m.Mensagem("t1", "10", "500", tipo=m.VIDEO)
        feitos = []
        caminho = p.baixar_arquivo(x, armazem.caminho_base(x), feitos.append,
                                   lambda: False)
        assert caminho.endswith(".mp4")
        assert open(caminho, "rb").read() == ClienteFalso.conteudo_grande
        assert sorted(cliente.pedidos_partes) == [
            k * tg.PARTE_DOWNLOAD for k in range(6)]
        assert feitos[0] == 0 and feitos[-1] == 100
        assert feitos == sorted(feitos)
        with pytest.raises(base.DownloadCancelado):
            p.baixar_arquivo(x, armazem.caminho_base(x) + "b",
                             lambda v: None, lambda: True)
        assert not [n for _, _, ns in os.walk(str(tmp_path / "dados"))
                    for n in ns if n.endswith(".parte")]
    finally:
        p.parar()


def test_converter_links_escondidos_botoes_e_mencoes():
    from telethon.tl import types as T
    # a figurinha de emoji conta 2 posicoes UTF-16: confere o deslocamento
    texto = "😀 veja aqui, fale com @bia e Carla, ou t.me/canal"
    off_aqui = len("😀 veja ".encode("utf-16-le")) // 2
    off_bia = len("😀 veja aqui, fale com ".encode("utf-16-le")) // 2
    off_carla = len("😀 veja aqui, fale com @bia e ".encode("utf-16-le")) // 2
    off_url = len("😀 veja aqui, fale com @bia e Carla, ou ".encode(
        "utf-16-le")) // 2
    ents = [
        T.MessageEntityTextUrl(offset=off_aqui, length=4,
                               url="https://exemplo.com/x"),
        T.MessageEntityMention(offset=off_bia, length=4),
        T.MessageEntityMentionName(offset=off_carla, length=5, user_id=42),
        T.MessageEntityUrl(offset=off_url, length=10)]
    marcador = T.ReplyInlineMarkup(rows=[T.KeyboardInlineButtonRow(buttons=[
        T.KeyboardInlineButton(text="Site",
                               type=T.InlineButtonTypeUrl(url="https://s.com")),
        T.KeyboardInlineButton(text="Votar",
                               type=T.InlineButtonTypeCallback(data=b"x"))])])
    x = tg.converter(mensagem(7, texto, sender=ANA, entities=ents,
                              reply_markup=marcador), "t1", 10)
    extras = m.extras_de(x)
    assert extras["links"] == [["https://exemplo.com/x", "aqui"],
                               ["https://t.me/canal", "t.me/canal"]]
    assert extras["botoes"] == [["Site", "https://s.com"]]   # sem callback
    assert extras["mencoes"] == [{"usuario": "bia"},
                                 {"id": "42", "nome": "Carla"}]


def test_mencao_por_usuario_ganha_id_e_nome(ambiente):
    from telethon.tl import types as T
    cliente = ClienteFalso()

    async def iter_messages(ent, limit=None):
        t = "oi @bia e @carla e @naoexiste"
        yield mensagem(5, t, sender=ANA, entities=[
            T.MessageEntityMention(offset=t.index("@bia"), length=4),
            T.MessageEntityMention(offset=t.index("@carla"), length=6),
            T.MessageEntityMention(offset=t.index("@naoexiste"), length=10)])
    cliente.iter_messages = iter_messages
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        p.carregar_mensagens("10")
        x = esperar(ambiente.fila, ev.MensagensCarregadas).mensagens[0]
        men = m.extras_de(x)["mencoes"]
        assert men[0] == {"usuario": "bia", "id": "777", "nome": "Bia"}
        assert men[1]["usuario"] == "carla" and men[1]["id"] == "777"
        assert "id" not in men[2]               # nao achou: fica sem id
        assert cliente.buscas == ["bia", "carla", "naoexiste"]
        guardada = ambiente.banco.mensagem("t1", "10", "5")
        assert m.extras_de(guardada)["mencoes"][0]["nome"] == "Bia"
    finally:
        p.parar()


def test_botao_de_link_no_formato_antigo_do_telethon():
    class KeyboardButtonUrl:           # nome da classe nas versoes antigas
        def __init__(self, text, url):
            self.text, self.url = text, url

    class KeyboardButtonCallback:
        def __init__(self, text):
            self.text = text
    linha = types.SimpleNamespace(buttons=[
        KeyboardButtonUrl("Site", "https://s.com"),
        KeyboardButtonCallback("Votar")])
    x = tg.converter(mensagem(7, "oi", sender=ANA,
                              reply_markup=types.SimpleNamespace(
                                  rows=[linha])), "t1", 10)
    assert m.extras_de(x)["botoes"] == [["Site", "https://s.com"]]


def test_enviar_nota_de_voz_e_documento(ambiente, tmp_path, monkeypatch):
    from aurora_social.midia import envio
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    ogg = tmp_path / "voz-1.ogg"
    with open(os.path.join(os.path.dirname(__file__), "amostras",
                           "voz.ogg"), "rb") as f:
        ogg.write_bytes(f.read())
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        voz = envio.preparar(str(ogg), voz=True, temporario=True)
        p.enviar_arquivo("10", voz)
        nova = esperar(ambiente.fila, ev.MensagemNova)
        assert nova.enviada_daqui and nova.mensagem.tipo == m.VOZ
        enviado = cliente.arquivos[0]
        assert enviado["voz"] and not enviado["documento"]
        assert enviado["atributos"][0].voice
        # a gravacao temporaria foi movida para o armazem do app
        assert not ogg.exists()
        guardada = ambiente.banco.midia("t1", "10", "100")
        assert guardada and os.path.isfile(guardada[0])

        p.enviar_arquivo("10", envio.preparar(str(pdf)), "o relatório")
        nova = esperar(ambiente.fila, ev.MensagemNova)
        assert nova.mensagem.id == "100"
        enviado = cliente.arquivos[1]
        assert enviado["documento"] and enviado["caption"] == "o relatório"
        assert pdf.exists()            # arquivo do usuario so e copiado

        p.enviar_arquivo("10", envio.preparar(str(pdf)), "falhar")
        falha = esperar(ambiente.fila, ev.EnvioFalhou)
        assert falha.tipo == m.DOCUMENTO and not falha.devolver_texto
        assert "permissão" in falha.motivo
    finally:
        p.parar()


def test_grupo_renomeado_no_telegram_atualiza_a_conversa(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        acao = cliente.handlers[2]
        asyncio.run(acao(types.SimpleNamespace(new_title="Família 2",
                                               chat_id=10)))
        convs = esperar(ambiente.fila, ev.ConversasAtualizadas).conversas
        assert "Família 2" in [c.nome for c in convs]
        assert "Família 2" in [c.nome for c in ambiente.banco.conversas("t1")]
        # sem mudanca de nome, ou de uma conversa desconhecida: nada
        asyncio.run(acao(types.SimpleNamespace(new_title=None, chat_id=10)))
        asyncio.run(acao(types.SimpleNamespace(new_title="X", chat_id=999)))
        assert ambiente.fila.empty()
    finally:
        p.parar()


def test_voz_ja_tocada_em_outro_aparelho_chega_como_ouvida():
    ja_ouvida = tg.converter(mensagem(1, voice=object(), media=object(),
                                      sender=ANA, media_unread=False),
                             "t1", 10)
    nova = tg.converter(mensagem(2, voice=object(), media=object(),
                                 sender=ANA, media_unread=True), "t1", 10)
    assert m.extras_de(ja_ouvida)["ouvida"] is True
    assert m.extras_de(nova)["ouvida"] is False
    minha = tg.converter(mensagem(3, voice=object(), media=object(),
                                  out=True, media_unread=False), "t1", 10)
    assert m.extras_de(minha)["ouvida"] is False


def test_contato_do_telegram_mostra_o_telefone_e_vira_pessoa():
    contato = types.SimpleNamespace(first_name="Ana", last_name="Lima",
                                    phone_number="5551999998888", user_id=77)
    x = tg.converter(mensagem(3, contact=contato, media=object()), "t1", 1)
    assert x.tipo == m.OUTRO
    assert x.texto == "contato: Ana Lima, +5551999998888"
    assert m.extras_de(x)["mencoes"] == [{
        "nome": "Ana Lima", "telefone": "+5551999998888", "id": "77"}]


def test_telegram_diz_quando_a_conta_nao_pode_escrever():
    def ent(nome, **k):
        cls = type(nome, (), {})
        o = cls()
        for a, v in dict(broadcast=False, left=False, creator=False,
                         admin_rights=None, banned_rights=None,
                         default_banned_rights=None, deactivated=False).items():
            setattr(o, a, k.get(a, v))
        return o
    sem_envio = types.SimpleNamespace(send_messages=True)
    assert not tg.somente_leitura_do_telegram(None)
    assert not tg.somente_leitura_do_telegram(ent("User"))
    assert tg.somente_leitura_do_telegram(ent("Channel", broadcast=True))
    assert not tg.somente_leitura_do_telegram(
        ent("Channel", broadcast=True, creator=True))
    assert not tg.somente_leitura_do_telegram(ent(
        "Channel", broadcast=True,
        admin_rights=types.SimpleNamespace(post_messages=True)))
    assert tg.somente_leitura_do_telegram(ent("Channel", left=True))
    assert tg.somente_leitura_do_telegram(ent(
        "Channel", default_banned_rights=sem_envio))
    assert not tg.somente_leitura_do_telegram(ent(
        "Channel", default_banned_rights=sem_envio,
        admin_rights=types.SimpleNamespace(post_messages=False)))
    assert tg.somente_leitura_do_telegram(ent("Chat", deactivated=True))
    assert tg.somente_leitura_do_telegram(ent("ChannelForbidden"))


def test_administrar_grupo_do_telegram_monta_os_pedidos_certos():
    import asyncio
    from telethon.tl import functions, types as T
    ent = T.Channel(id=1, title="G", photo=T.ChatPhotoEmpty(), date=DATA,
                    megagroup=True, access_hash=5,
                    default_banned_rights=T.ChatBannedRights(
                        until_date=None, send_media=True))
    usuario = T.User(id=9, first_name="Bia")
    pedidos, chamadas = [], []

    class Cliente:
        async def __call__(self, req):
            pedidos.append(req)
            return types.SimpleNamespace(link="https://t.me/+abc")

        async def get_entity(self, quem):
            return ent if quem == 1 else usuario

        async def get_input_entity(self, e):
            return T.InputPeerChannel(1, 5)

        async def kick_participant(self, e, u):
            chamadas.append(("kick", u.id))

        async def edit_admin(self, e, u, is_admin=True, **k):
            chamadas.append(("admin", u.id, is_admin))

        async def delete_dialog(self, e):
            chamadas.append(("sair",))
    p = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    p.cliente = Cliente()

    def rodar(acao, valor=None):
        return asyncio.run(p._administrar("1", acao, valor))
    assert rodar("nome", "Novo") == (True, "Nome do grupo mudado.")
    assert isinstance(pedidos[-1], functions.channels.EditTitleRequest)
    assert rodar("descricao", "Sobre")[0]
    assert isinstance(pedidos[-1], functions.messages.EditChatAboutRequest)
    ok, texto = rodar("anuncio", True)
    direitos = pedidos[-1].banned_rights
    assert ok and direitos.send_messages and direitos.send_media   # manteve
    assert rodar("trancado", True)[0]
    assert pedidos[-1].banned_rights.change_info
    assert rodar("adicionar", "@bia")[0]
    assert isinstance(pedidos[-1], functions.channels.InviteToChannelRequest)
    assert rodar("adicionar", "")[0] is False
    assert rodar("remover", "9")[0] and chamadas[-1] == ("kick", 9)
    assert rodar("promover", "9")[0] and chamadas[-1] == ("admin", 9, True)
    assert rodar("rebaixar", "9")[0] and chamadas[-1] == ("admin", 9, False)
    assert rodar("link") == (True, "https://t.me/+abc")
    assert rodar("revogar_link")[0]
    assert pedidos[-1].legacy_revoke_permanent
    assert rodar("sair")[0] and chamadas[-1] == ("sair",)
    assert rodar("xyz") == (False, "Ação desconhecida.")


def test_links_do_telegram_viram_botao_de_entrar():
    links = [("https://t.me/+AbCdEfGhIjKlMn", "convite"),
             ("https://t.me/joinchat/XyZ1234567890", "antigo"),
             ("https://t.me/turma_do_bairro", "publico"),
             ("https://t.me/turma_do_bairro?start=1", "repetido"),
             ("https://t.me/addstickers/Pacote", "figurinhas"),
             ("https://t.me/c/123/45", "mensagem"),
             ("https://t.me/canal/123", "mensagem de canal"),
             ("https://exemplo.com/t.me/x", "outro site")]
    entradas = tg.entradas_do_telegram(links)
    assert [(e["modo"], e.get("codigo") or e.get("usuario"))
            for e in entradas] == [
        ("convite", "AbCdEfGhIjKlMn"), ("convite", "XyZ1234567890"),
        ("publico", "turma_do_bairro")]
    assert entradas[2]["rotulo"] == "Abrir ou entrar em @turma_do_bairro"
    class MessageEntityUrl:
        offset, length = 5, 29
    texto = "olha https://t.me/+AbCdEfGhIjKlMn"
    x = tg.converter(mensagem(5, texto, sender=ANA,
                              entities=[MessageEntityUrl()]), "t1", 1)
    acoes = m.extras_de(x)["acoes"]
    assert [a["tipo"] for a in acoes] == ["entrar"]
    assert acoes[0]["codigo"] == "AbCdEfGhIjKlMn"


def test_presenca_do_telegram_online_visto_e_digitando(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._observada = "10"
    def ev_usuario(**campos):
        base = dict(user_id=10, chat_id=None, typing=False, recording=False,
                    uploading=False, cancel=False, online=False,
                    last_seen=None, recently=False, within_weeks=False,
                    within_months=False)
        base.update(campos)
        return types.SimpleNamespace(**base)
    def rodar(e):
        asyncio.run(p._ao_usuario(e))
        return esperar(ambiente.fila, ev.Presenca)
    assert rodar(ev_usuario(online=True)).estado == "online"
    visto = rodar(ev_usuario(last_seen=DATA))
    assert (visto.estado, visto.quando) == ("offline", DATA.timestamp())
    assert rodar(ev_usuario(recently=True)).aprox == "recentemente"
    assert rodar(ev_usuario(within_weeks=True)).aprox == "na última semana"
    assert rodar(ev_usuario(typing=True)).estado == "digitando"
    assert rodar(ev_usuario(recording=True)).estado == "gravando"
    assert rodar(ev_usuario(cancel=True)).estado == "parou"
    # outra conversa nao e a observada
    asyncio.run(p._ao_usuario(ev_usuario(user_id=99, typing=True)))
    assert ambiente.fila.empty()
    # grupo: digitando de alguem, com o nome
    p._observada = "-100"
    e = rodar(ev_usuario(chat_id=-100, user_id=777, typing=True))
    assert (e.conversa_id, e.estado, e.quem) == ("-100", "digitando", "Bia")
    p.parar_presenca("-100")
    assert p._observada is None


def test_contatos_online_do_telegram_em_lotes_e_ao_vivo(ambiente):
    import asyncio
    from telethon.tl import types as tipos
    pedidos = []

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            pedidos.append(requisicao)
            return [
                tipos.User(id=1, first_name="Ana", access_hash=1,
                           status=tipos.UserStatusOnline(DATA)),
                tipos.User(id=2, first_name="Bia", access_hash=2,
                           status=tipos.UserStatusOffline(DATA)),
                tipos.User(id=3, first_name="Cid", access_hash=3,
                           status=tipos.UserStatusRecently()),
                tipos.User(id=4, first_name="Descreve", bot=True,
                           access_hash=4, status=tipos.UserStatusOnline(DATA)),
                tipos.User(id=5, first_name="Eu", is_self=True,
                           access_hash=5, status=tipos.UserStatusOnline(DATA)),
                tipos.User(id=6, first_name="Fim", access_hash=6)]
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p.PAUSA_ENTRE_LOTES_S = 0
    assert p.PRESENCA_DE_CONTATOS
    asyncio.run(p._verificar_presenca(
        ["1", "2", "3", "4", "5", "6"], threading.Event()))
    assert len(pedidos) == 1 and len(pedidos[0].id) == 6
    estados = {}
    while not ambiente.fila.empty():
        e = ambiente.fila.get_nowait()
        if isinstance(e, ev.Presenca):
            estados[e.conversa_id] = e.estado
        elif isinstance(e, ev.ProgressoPresenca) and e.concluida:
            estados["fim"] = (e.feitas, e.total)
    # bot, a propria conta e quem esconde o status ficam de fora
    assert estados == {"1": "online", "2": "offline", "3": "offline",
                       "fim": (6, 6)}

    # ao vivo: so de quem esta na verificacao, mesmo sem a conversa aberta
    def ev_usuario(**campos):
        base = dict(user_id=1, chat_id=None, typing=False, recording=False,
                    uploading=False, cancel=False, online=False,
                    last_seen=None, recently=False, within_weeks=False,
                    within_months=False)
        base.update(campos)
        return types.SimpleNamespace(**base)
    p._varridas = {"1"}
    p._observada = None
    asyncio.run(p._ao_usuario(ev_usuario(online=True)))
    assert esperar(ambiente.fila, ev.Presenca).estado == "online"
    asyncio.run(p._ao_usuario(ev_usuario(last_seen=DATA)))
    assert esperar(ambiente.fila, ev.Presenca).estado == "offline"
    asyncio.run(p._ao_usuario(ev_usuario(user_id=99, online=True)))
    asyncio.run(p._ao_usuario(ev_usuario(typing=True)))     # digitando: nao
    assert ambiente.fila.empty()


def test_reagir_no_telegram_e_ver_a_reacao_dos_outros(ambiente):
    import asyncio
    from telethon.tl import types as tipos
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    x = m.Mensagem("t1", "10", "5", texto="oi", data=DATA.timestamp())
    ambiente.banco.salvar_mensagens([x])
    asyncio.run(p._reagir(x, "👍"))
    a = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert (a.motivo, a.emoji, a.quem) == ("reacao", "👍", "Você")
    req = cliente.requisicoes[-1]
    assert req.msg_id == 5 and req.reaction[0].emoticon == "👍"
    assert m.minha_reacao(a.mensagem) == "👍"
    # tirar: lista vazia
    asyncio.run(p._reagir(a.mensagem, ""))
    b = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert cliente.requisicoes[-1].reaction == []
    assert m.extras_de(b.mensagem)["reacoes"] == []
    # alguem reage
    nova = types.SimpleNamespace(
        peer=tipos.PeerUser(10), msg_id=5,
        reactions=types.SimpleNamespace(recent_reactions=[
            types.SimpleNamespace(reaction=tipos.ReactionEmoji("❤"), my=False,
                                  peer_id=tipos.PeerUser(10))], results=[]))
    asyncio.run(p._ao_reacoes(nova))
    c = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert (c.motivo, c.emoji) == ("reacao", "❤") and c.quem == "Bia"
    assert m.resumo_reacoes(c.mensagem) == "❤ de Bia"
    # a mesma reacao de novo nao avisa; so a contagem (grupo grande) entra
    asyncio.run(p._ao_reacoes(nova))
    assert ambiente.fila.empty()
    contagem = types.SimpleNamespace(
        peer=tipos.PeerUser(10), msg_id=5,
        reactions=types.SimpleNamespace(recent_reactions=None, results=[
            types.SimpleNamespace(reaction=tipos.ReactionEmoji("👍"),
                                  count=3)]))
    asyncio.run(p._ao_reacoes(contagem))
    d = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert m.resumo_reacoes(d.mensagem) == "👍 de 3 pessoas"


def test_previa_de_link_do_telegram():
    pagina = types.SimpleNamespace(url="https://exemplo.com/a",
                                   title="Exemplo", description="Descrição",
                                   site_name="Exemplo.com")
    msg = mensagem(5, "olha https://exemplo.com/a",
                   web_preview=pagina, media=object())
    x = tg.converter(msg, "t1", 10)
    previa = m.extras_de(x)["previa"]
    assert (previa["titulo"], previa["descricao"], previa["site"]) == (
        "Exemplo", "Descrição", "Exemplo.com")
    # pagina ainda sem titulo nem descricao: nada
    vazia = types.SimpleNamespace(url="https://a.com")
    assert m.extras_de(tg.converter(mensagem(6, "x", web_preview=vazia),
                                    "t1", 10))["previa"] == {}
    assert m.extras_de(tg.converter(mensagem(7, "sem link"),
                                    "t1", 10))["previa"] == {}


def _item(id_, legenda="", out=False, video=False):
    from telethon.tl import types as tipos
    media = tipos.MessageMediaDocument(document=types.SimpleNamespace(
        attributes=[tipos.DocumentAttributeVideo(
            duration=7, w=1, h=1)], size=900, mime_type="video/mp4")) \
        if video else tipos.MessageMediaPhoto()
    return tipos.StoryItem(id=id_, date=DATA, expire_date=DATA, media=media,
                           caption=legenda or None, out=out or None)


class ClienteDeHistorias(ClienteFalso):
    def __init__(self, resposta):
        super().__init__()
        self.resposta = resposta

    async def __call__(self, requisicao):
        self.requisicoes.append(requisicao)
        if type(requisicao).__name__ == "GetAllStoriesRequest":
            return self.resposta
        if type(requisicao).__name__ == "GetStoriesByIDRequest":
            return types.SimpleNamespace(stories=[_item(2, video=True)])
        return None


def _todas(*pares):
    from telethon.tl import types as tipos
    return types.SimpleNamespace(
        peer_stories=[tipos.PeerStories(peer=tipos.PeerUser(i), stories=its,
                                        max_read_id=lido)
                      for i, its, lido, _ in pares],
        users=[types.SimpleNamespace(id=i, first_name=nome, last_name="",
                                     username="", is_self=eu)
               for i, _, _, (nome, eu) in pares],
        chats=[], has_more=False)


def test_historias_do_telegram_viram_conversas_de_status(ambiente):
    import asyncio
    cliente = ClienteDeHistorias(_todas(
        (10, [_item(1, "praia"), _item(2, video=True)], 1, ("Bia", False)),
        (99, [_item(5)], 0, ("Eu", True))))
    p = ambiente.criar(cliente)
    p.cliente = cliente
    asyncio.run(p._buscar_historias())
    atual = esperar(ambiente.fila, ev.ConversasAtualizadas)
    por_id = {c.id: c for c in atual.conversas}
    bia, eu = por_id["status:10"], por_id["status:99"]
    assert (bia.nome, bia.tipo, bia.nao_lidas) == ("Histórias de Bia",
                                                   "status", 1)   # so a 2
    assert (eu.nome, eu.nao_lidas) == ("Meu status", 0)
    msgs = ambiente.banco.mensagens("t1", "status:10", 10)
    assert [(x.id, x.tipo, x.texto, x.segundos) for x in msgs] == [
        ("1", m.FOTO, "praia", 0), ("2", m.VIDEO, "", 7)]
    assert msgs[0].autor == "Bia" and msgs[0].remetente == "10"
    assert ambiente.banco.mensagens("t1", "status:99", 10)[0].minha
    # abrir a conversa carrega do banco
    asyncio.run(p._carregar("status:10", 50))
    assert [x.id for x in esperar(ambiente.fila, ev.MensagensCarregadas)
            .mensagens] == ["1", "2"]
    # a historia 1 expirou e a da Bia segue; a minha sumiu
    cliente.resposta = _todas((10, [_item(2, video=True)], 1, ("Bia", False)))
    asyncio.run(p._buscar_historias())
    esperar(ambiente.fila, ev.ConversasAtualizadas)
    assert [x.id for x in ambiente.banco.mensagens(
        "t1", "status:10", 10)] == ["2"]
    assert "status:99" not in [c.id for c in ambiente.banco.conversas("t1")]
    # nada novo do servidor: nada muda
    cliente.resposta = types.SimpleNamespace()
    asyncio.run(p._buscar_historias())
    assert [x.id for x in ambiente.banco.mensagens(
        "t1", "status:10", 10)] == ["2"]


def test_ver_curtir_responder_e_baixar_historia(ambiente):
    import asyncio
    cliente = ClienteDeHistorias(_todas(
        (10, [_item(1), _item(2, video=True)], 0, ("Bia", False))))
    p = ambiente.criar(cliente)
    p.cliente = cliente
    asyncio.run(p._buscar_historias())
    esperar(ambiente.fila, ev.ConversasAtualizadas)
    x = ambiente.banco.mensagens("t1", "status:10", 10)[1]
    # ver: marca como vistas ate a mais nova
    asyncio.run(p._marcar_lida("status:10"))
    lida = cliente.requisicoes[-1]
    assert type(lida).__name__ == "ReadStoriesRequest" and lida.max_id == 2
    assert ambiente.banco.conversas("t1")[0].nao_lidas == 0 or all(
        c.nao_lidas == 0 for c in ambiente.banco.conversas("t1")
        if c.tipo == "status")
    # curtir
    asyncio.run(p._reagir(x, "❤"))
    curtida = [r for r in cliente.requisicoes
               if type(r).__name__ == "SendReactionRequest"][-1]
    assert curtida.story_id == 2 and curtida.reaction.emoticon == "❤"
    a = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert a.motivo == "reacao" and a.mensagem.conversa_id == "status:10"
    asyncio.run(p._reagir(x, ""))
    assert type([r for r in cliente.requisicoes
                 if type(r).__name__ == "SendReactionRequest"][-1]
                .reaction).__name__ == "ReactionEmpty"
    # responder em particular, citando a historia
    asyncio.run(p._responder_historia(x, "que lindo"))
    envio = [r for r in cliente.requisicoes
             if type(r).__name__ == "SendMessageRequest"][-1]
    assert envio.message == "que lindo"
    assert envio.reply_to.story_id == 2 and type(
        envio.reply_to).__name__ == "InputReplyToStory"
    # baixar: a midia vem da historia, com mime e tamanho
    original = asyncio.run(p._midia_da_historia(x))
    assert original.file.mime_type == "video/mp4" and original.file.size == 900
    # presenca nao se aplica a historias
    p.observar_presenca("status:10")
    assert p._observada is None


def test_publicar_historia_no_telegram(ambiente, tmp_path):
    import asyncio
    from aurora_social.midia import envio

    class Cliente(ClienteDeHistorias):
        async def upload_file(self, caminho):
            self.enviado = caminho
            return "arquivo-enviado"
    cliente = Cliente(types.SimpleNamespace())
    p = ambiente.criar(cliente)
    p.cliente = cliente
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    anexo = envio.preparar(str(foto))
    assert tg.ProvedorTelegram.PODE_PUBLICAR_STATUS
    asyncio.run(p._publicar_historia("legenda", anexo, "todos"))
    pedido = [r for r in cliente.requisicoes
              if type(r).__name__ == "SendStoryRequest"][-1]
    assert cliente.enviado == str(foto)
    assert pedido.caption == "legenda"
    assert type(pedido.privacy_rules[0]).__name__ == \
        "InputPrivacyValueAllowAll"
    assert type(pedido.peer).__name__ == "InputPeerSelf"
    assert esperar(ambiente.fila, ev.Aviso).texto == "História publicada."
    asyncio.run(p._publicar_historia("", anexo, "contatos"))
    esperar(ambiente.fila, ev.Aviso)
    ultimo = [r for r in cliente.requisicoes
              if type(r).__name__ == "SendStoryRequest"][-1]
    assert type(ultimo.privacy_rules[0]).__name__ == \
        "InputPrivacyValueAllowContacts" and ultimo.caption is None
    # sem foto nem video, nem tenta
    p.publicar_status("so texto", None)
    assert "precisa de foto ou vídeo" in esperar(ambiente.fila,
                                                 ev.Aviso).texto


def test_envio_de_arquivo_no_telegram_publica_o_avanco(ambiente, tmp_path):
    import asyncio
    from aurora_social.midia import envio

    class Cliente(ClienteFalso):
        async def send_file(self, ent, caminho, caption=None,
                            force_document=False, voice_note=False,
                            attributes=None, progress_callback=None, **kw):
            for feito in (10, 50, 50, 100):
                progress_callback(feito, 100)
            return await super().send_file(
                ent, caminho, caption=caption, force_document=force_document,
                voice_note=voice_note, attributes=attributes, **kw)
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    asyncio.run(p._enviar_arquivo("10", envio.preparar(str(foto)), "oi"))
    avancos = []
    while not ambiente.fila.empty():
        x = ambiente.fila.get()
        if isinstance(x, ev.ProgressoEnvio):
            avancos.append(x.percentual)
    assert avancos == [10, 50, 100]                  # sem repetir


def test_mensagem_do_telegram_que_cita_esta_conta_fica_marcada():
    citou = tg.converter(mensagem(5, "oi @eu", mentioned=True), "t1", 10)
    assert m.extras_de(citou)["citou_voce"]
    assert not m.extras_de(tg.converter(mensagem(6, "oi"), "t1", 10))[
        "citou_voce"]
    # as minhas nunca contam
    minha = tg.converter(mensagem(7, "oi", out=True, mentioned=True), "t1", 10)
    assert not m.extras_de(minha)["citou_voce"]


# ------------------------------------------------ mensagens temporarias
def test_converter_guarda_o_prazo_das_mensagens_temporarias():
    x = tg.converter(mensagem(7, "Oi", sender=ANA, ttl_period=86400), "t1", 10)
    assert x.expira == DATA.timestamp() + 86400
    assert tg.converter(mensagem(8, "Oi", sender=ANA), "t1", 10).expira == 0


def test_prazo_ao_vivo_aviso_de_servico_e_definir(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        receber = cliente.handlers[0]

        async def chat():
            return ANA

        async def entrada():
            return "peer88"

        def evento(msg):
            return types.SimpleNamespace(
                message=msg, chat_id=88, is_group=False, is_channel=False,
                get_chat=chat, get_input_chat=entrada)

        async def rodar(msg):
            await receber(evento(msg))
        # uma mensagem com prazo: a conversa passa a ser temporaria
        asyncio.run_coroutine_threadsafe(
            rodar(mensagem(50, "nova", sender=ANA, ttl_period=604800)),
            p._loop).result(5)
        esperar(ambiente.fila, ev.MensagemNova)
        assert ambiente.banco.conversas("t1")[0].temporaria_s == 604800 or \
            [c.temporaria_s for c in ambiente.banco.conversas("t1")
             if c.id == "88"] == [604800]
        # o aviso de servico do Telegram muda o prazo e avisa
        acao = type("MessageActionSetMessagesTTL", (), {})()
        acao.period = 86400
        asyncio.run_coroutine_threadsafe(
            rodar(mensagem(51, "", sender=ANA, action=acao)),
            p._loop).result(5)
        aviso = esperar(ambiente.fila, ev.Aviso)
        assert "1 dia" in aviso.texto and aviso.texto.startswith("Mudaram")
        assert p._conversas["88"].temporaria_s == 86400
        # definir daqui: pede o setHistoryTTL e atualiza
        assert p.PODE_TEMPORARIAS
        p.definir_temporaria("88", 2678400)
        aviso = esperar(ambiente.fila, ev.Aviso)
        assert aviso.texto.startswith("Você mudou") and "1 mês" in aviso.texto
        pedido = [r for r in cliente.requisicoes
                  if type(r).__name__ == "SetHistoryTTLRequest"][0]
        assert pedido.period == 2678400
        assert p._conversas["88"].temporaria_s == 2678400
    finally:
        p.parar()


def _enquete_falsa(votos=None, fechada=False, multipla=False, publica=False):
    from telethon.tl import types as tipos
    respostas = [types.SimpleNamespace(text=types.SimpleNamespace(text=t),
                                       option=bytes([i]))
                 for i, t in enumerate(("Sexta", "Sábado", "Domingo"))]
    poll = types.SimpleNamespace(
        id=777, question=types.SimpleNamespace(text="Qual dia?"),
        answers=respostas, multiple_choice=multipla, closed=fechada,
        public_voters=publica)
    resultados = None
    if votos is not None:
        resultados = types.SimpleNamespace(
            results=[types.SimpleNamespace(option=bytes([i]), voters=n,
                                           chosen=i in votos.get("meus", ()))
                     for i, n in enumerate(votos["contagem"])],
            total_voters=sum(votos["contagem"]))
    return types.SimpleNamespace(
        id=5, message="", out=False, date=DATA, action=None,
        poll=types.SimpleNamespace(poll=poll, results=resultados),
        media=object(), sender=None, post_author="Ana")


def test_enquete_do_telegram_vira_dados_da_mensagem():
    from aurora_social.provedores import telegram as tg
    nova = tg.converter(_enquete_falsa({"contagem": [2, 0, 1],
                                         "meus": [2]}), "t1", "10")
    e = m.enquete_de(nova)
    assert e["pergunta"] == "Qual dia?"
    assert e["opcoes"] == ["Sexta", "Sábado", "Domingo"]
    assert e["maximo"] == 1 and e["anonima"] and not e["encerrada"]
    assert m.contagens_da_enquete(e) == [2, 0, 1] and e["meus"] == [2]
    assert m.votantes_da_enquete(e) == 3
    assert e["poll_id"] == "777" and e["ids"] == ["00", "01", "02"]
    assert nova.texto == "enquete: Qual dia?"
    # sem resultados (ainda nao votei) nem multipla escolha
    sem = m.enquete_de(tg.converter(_enquete_falsa(None, multipla=True),
                                    "t1", "10"))
    assert sem["contagem"] is None and sem["maximo"] == 3


def test_votar_no_telegram_manda_a_opcao_e_atualiza(ambiente):
    import asyncio
    cliente = ClienteFalso()
    from aurora_social.provedores import telegram as tg
    p = ambiente.criar(cliente)
    p.cliente = cliente
    nova = tg.converter(_enquete_falsa(), "t1", "10")
    ambiente.banco.salvar_mensagens([nova])

    async def get_messages(entidade, ids=None):
        return _enquete_falsa({"contagem": [0, 1, 0], "meus": [1]})
    cliente.get_messages = get_messages
    asyncio.run(p._votar_enquete(nova, [1]))
    pedido = [r for r in cliente.requisicoes
              if type(r).__name__ == "SendVoteRequest"][-1]
    assert pedido.msg_id == 5 and pedido.options == [b"\x01"]
    a = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert a.motivo == "enquete"
    assert m.enquete_de(a.mensagem)["meus"] == [1]
    assert m.contagens_da_enquete(m.enquete_de(a.mensagem)) == [0, 1, 0]


def test_voto_de_outra_pessoa_chega_pela_atualizacao_da_enquete(ambiente):
    import asyncio
    cliente = ClienteFalso()
    from aurora_social.provedores import telegram as tg
    p = ambiente.criar(cliente)
    p.cliente = cliente
    nova = tg.converter(_enquete_falsa({"contagem": [0, 0, 0]}), "t1", "10")
    ambiente.banco.salvar_mensagens([nova])
    atual = _enquete_falsa({"contagem": [3, 1, 0]})
    evento = types.SimpleNamespace(poll_id=777, poll=None,
                                   results=atual.poll.results)
    asyncio.run(p._ao_enquete(evento))
    a = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert a.motivo == "enquete" and a.quem == "alguém"   # os votos subiram
    assert m.contagens_da_enquete(m.enquete_de(a.mensagem)) == [3, 1, 0]
    # enquete encerrada
    fechada = types.SimpleNamespace(
        poll_id=777, poll=types.SimpleNamespace(closed=True),
        results=atual.poll.results)
    asyncio.run(p._ao_enquete(fechada))
    b = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert m.enquete_de(b.mensagem)["encerrada"] is True
    assert b.quem == ""                              # nenhum voto novo
    # enquete que nao conhecemos: nada acontece
    asyncio.run(p._ao_enquete(types.SimpleNamespace(
        poll_id=1, poll=None, results=None)))
    assert ambiente.fila.empty()


def test_criar_enquete_no_telegram_manda_a_pergunta_e_as_opcoes(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    asyncio.run(p._criar_enquete("10", "Qual dia?", ["Sexta", "Sábado"],
                                 True, False))
    media = cliente.enquetes[-1]
    poll = media.poll
    assert poll.question.text == "Qual dia?"
    assert [a.text.text for a in poll.answers] == ["Sexta", "Sábado"]
    assert [a.option for a in poll.answers] == [b"\x00", b"\x01"]
    assert poll.multiple_choice is True and poll.public_voters is True
    nova = esperar(ambiente.fila, ev.MensagemNova)
    e = m.enquete_de(nova.mensagem)
    assert nova.enviada_daqui and e["opcoes"] == ["Sexta", "Sábado"]
    assert e["maximo"] == 2 and e["poll_id"] == "555"


# ------------------------------------------------ grupos com topicos
def test_ids_e_topicos_de_um_grupo_com_topicos():
    assert tg.id_do_topico("-100", 7) == "-100#7"
    assert tg.separar_topico("-100#7") == ("-100", 7)
    assert tg.separar_topico("-100") == ("-100", 0)
    assert tg.separar_topico("status:5") == ("status:5", 0)
    assert tg.nome_do_topico("Equipe", "Avisos") == "Equipe › Avisos"
    assert tg.topico_da_mensagem(mensagem(1)) == tg.TOPICO_GERAL
    direta = mensagem(2, reply_to=types.SimpleNamespace(
        forum_topic=True, reply_to_msg_id=9, reply_to_top_id=None))
    assert tg.topico_da_mensagem(direta) == 9
    resposta = mensagem(3, reply_to=types.SimpleNamespace(
        forum_topic=True, reply_to_msg_id=20, reply_to_top_id=9))
    assert tg.topico_da_mensagem(resposta) == 9
    resp_geral = mensagem(4, reply_to=types.SimpleNamespace(
        forum_topic=False, reply_to_msg_id=2, reply_to_top_id=None))
    assert tg.topico_da_mensagem(resp_geral) == tg.TOPICO_GERAL


class ClienteComForum(ClienteFalso):
    """Um grupo com topicos (Geral e Avisos) e uma conversa comum."""

    async def iter_dialogs(self, limit=None, folder=None, archived=None):
        if folder == 1:
            return
        yield types.SimpleNamespace(
            id=10, name="Ana", unread_count=0, date=DATA,
            input_entity="peer10", is_group=False, is_channel=False,
            dialog=types.SimpleNamespace(read_outbox_max_id=0))
        yield types.SimpleNamespace(
            id=-100, name="Equipe", unread_count=5, date=DATA,
            input_entity="peer-100", is_group=True, is_channel=True,
            entity=types.SimpleNamespace(forum=True),
            dialog=types.SimpleNamespace(read_outbox_max_id=0))

    async def iter_messages(self, ent, limit=None, reply_to=None):
        self.filtros = getattr(self, "filtros", []) + [reply_to]
        topico = types.SimpleNamespace(forum_topic=True, reply_to_msg_id=9,
                                       reply_to_top_id=None)
        if reply_to == 9:
            yield mensagem(21, "no topico", reply_to=topico, sender=ANA)
            return
        yield mensagem(30, "no geral", sender=ANA)
        yield mensagem(21, "no topico", reply_to=topico, sender=ANA)
        yield mensagem(10, "antiga do geral", sender=ANA)

    async def __call__(self, requisicao):
        await super().__call__(requisicao)
        nome = type(requisicao).__name__
        if nome == "GetForumTopicsRequest":
            def topico(id, titulo, nao_lidas, mensagem_id, fechado=False):
                return types.SimpleNamespace(
                    id=id, title=titulo, unread_count=nao_lidas,
                    top_message=mensagem_id, pinned=False, closed=fechado)
            return types.SimpleNamespace(
                topics=[topico(1, "Geral", 2, 30),
                        topico(9, "Avisos", 3, 21, fechado=True),
                        types.SimpleNamespace(id=4)],     # apagado
                messages=[mensagem(30), mensagem(21)])
        return types.SimpleNamespace(chats=[types.SimpleNamespace(id=555)])


def test_grupo_com_topicos_vira_uma_conversa_por_topico(ambiente):
    cliente = ClienteComForum()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        convs = esperar(ambiente.fila, ev.ConversasAtualizadas).conversas
        por_id = {c.id: c for c in convs}
        assert sorted(por_id) == ["-100", "-100#1", "-100#9", "10"]
        assert por_id["-100"].nome == "Equipe"
        assert por_id["-100"].nao_lidas == 5           # soma dos topicos
        assert por_id["-100#9"].nome == "Equipe › Avisos"
        assert por_id["-100#9"].nao_lidas == 3
        assert por_id["-100#9"].somente_leitura        # topico fechado
        assert not por_id["-100#1"].somente_leitura
        assert por_id["-100#1"].tipo == "grupo"

        p.carregar_mensagens("-100#9")
        msgs = esperar(ambiente.fila, ev.MensagensCarregadas).mensagens
        assert [x.id for x in msgs] == ["21"]
        assert cliente.filtros[-1] == 9
        assert msgs[0].conversa_id == "-100#9"
        p.carregar_mensagens("-100#1")                  # o Geral
        msgs = esperar(ambiente.fila, ev.MensagensCarregadas).mensagens
        assert [x.id for x in msgs] == ["10", "30"]     # sem a do topico

        p.enviar_texto("-100#9", "oi")
        esperar(ambiente.fila, ev.MensagemNova)
        p.enviar_texto("-100#1", "geral")
        esperar(ambiente.fila, ev.MensagemNova)
        p.enviar_texto("-100#9", "resp", resposta_a="21")
        esperar(ambiente.fila, ev.MensagemNova)
        # no topico responde ao topico; no Geral e na resposta, como antes
        assert [(e[0], e[2]) for e in cliente.enviadas] == [
            ("peer-100", 9), ("peer-100", None), ("peer-100", 21)]
    finally:
        p.parar()


def test_marcar_topico_como_lido_le_so_aquele_topico(ambiente):
    cliente = ClienteComForum()
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        p.carregar_mensagens("-100#9")
        esperar(ambiente.fila, ev.MensagensCarregadas)
        p.marcar_como_lida("-100#9")
        p.carregar_mensagens("10")       # garante que a anterior terminou
        esperar(ambiente.fila, ev.MensagensCarregadas)
        leitura = [r for r in cliente.requisicoes
                   if type(r).__name__ == "ReadDiscussionRequest"]
        assert leitura and leitura[0].msg_id == 9 and \
            leitura[0].read_max_id == 21
        assert cliente.lidas == []        # nao leu o grupo inteiro
    finally:
        p.parar()


def test_criar_grupo_e_canal_no_telegram_monta_os_pedidos(ambiente,
                                                          monkeypatch):
    from telethon import utils
    cliente = ClienteComForum()
    p = ambiente.criar(cliente)
    monkeypatch.setattr(utils, "get_peer_id", lambda c: -1000000000555)
    monkeypatch.setattr(utils, "get_input_peer", lambda c: "peerNovo")
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        assert p.CRIA == ("grupo", "canal")
        ok, aviso, cid = p.criar_conversa("grupo", "Equipe", "Sobre", [],
                                          topicos=True)
        pedido = next(r for r in cliente.requisicoes
                      if type(r).__name__ == "CreateChannelRequest")
        assert ok and cid == "-1000000000555#1"
        assert pedido.megagroup and pedido.forum and not pedido.broadcast
        assert (pedido.title, pedido.about) == ("Equipe", "Sobre")
        ok, aviso, cid = p.criar_conversa("canal", "Notícias", "")
        pedido = [r for r in cliente.requisicoes
                  if type(r).__name__ == "CreateChannelRequest"][-1]
        assert ok and cid == "-1000000000555"
        assert pedido.broadcast and not pedido.megagroup and not pedido.forum
    finally:
        p.parar()


def test_deixar_de_seguir_e_silenciar_canal_do_telegram():
    import asyncio
    from telethon.tl import functions, types as T
    canal = T.Channel(id=1, title="C", photo=T.ChatPhotoEmpty(), date=DATA,
                      broadcast=True, access_hash=5)
    pedidos = []

    class Cliente:
        async def __call__(self, req):
            pedidos.append(req)

        async def get_entity(self, quem):
            return canal

        async def get_input_entity(self, e):
            return T.InputPeerChannel(1, 5)

        async def delete_dialog(self, e):
            # o que o Telethon faz num canal: sair dele
            await self(functions.channels.LeaveChannelRequest(
                T.InputChannel(1, 5)))
    p = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    p.cliente = Cliente()
    p._agendar = lambda corotina: corotina.close()   # a atualizacao da lista

    def rodar(acao, valor=None):
        return asyncio.run(p._administrar_canal("1", acao, valor))
    assert rodar("deixar_de_seguir") == (
        True, "Você deixou de seguir o canal.")
    assert isinstance(pedidos[-1], functions.channels.LeaveChannelRequest)
    assert rodar("silenciar", True)[0]
    assert pedidos[-1].settings.mute_until > 0
    assert rodar("silenciar", False)[0]
    assert pedidos[-1].settings.mute_until == 0
    assert rodar("xyz") == (False, "Ação desconhecida.")


def test_video_do_telegram_sem_chamadas_nao_declara_suporte(ambiente):
    p = ambiente.criar(object())
    assert p.suporta_video is False and p.cameras() == []
    vistos = []
    p.definir_destino_video(lambda *a: vistos.append(a))
    assert p._destino_video is not None            # guardado para quando abrir


def test_video_do_telegram_repassa_camera_e_destino_as_chamadas(ambiente):
    p = ambiente.criar(object())
    chamadas = []

    class Falsa:
        pronta = True
        suporta_video = True
        destino_video = None

        def cameras(self):
            return ["Câmera A"]

        async def ligar(self, chat, *args):
            chamadas.append(("ligar", chat) + args)

        async def atender(self, chat, *args):
            chamadas.append(("atender", chat) + args)

        async def ligar_camera(self, chat, nome=""):
            chamadas.append(("ligar_camera", chat, nome))
    p._chamadas = Falsa()
    p._agendar = lambda coro: __import__("asyncio").run(coro)
    assert p.suporta_video and p.cameras() == ["Câmera A"]
    p.ligar("10", "Mic", "Saída")                       # voz: igual a antes
    p.ligar("10", "Mic", "Saída", video=True, camera="")
    p.atender_chamada("10", "Mic", "Saída", camera="Câmera A")
    p.ligar_camera("10", "Câmera A")
    assert chamadas == [("ligar", 10, "Mic", "Saída"),
                        ("ligar", 10, "Mic", "Saída", True, ""),
                        ("atender", 10, "Mic", "Saída", "Câmera A"),
                        ("ligar_camera", 10, "Câmera A")]
    p.definir_destino_video(print)
    assert p._chamadas.destino_video is print


def test_localizacao_do_telegram_traz_lugar_coordenadas_e_mapa():
    geo = types.SimpleNamespace(lat=-23.5505, long=-46.6333)
    simples = tg.converter(mensagem(1, "", geo=geo, media=object(),
                                    sender=ANA), "t1", 10)
    assert simples.texto.split("\n") == [
        "localização", "coordenadas -23.55050, -46.63330",
        "https://www.google.com/maps?q=-23.550500,-46.633300"]
    lugar = types.SimpleNamespace(title="Café", address="Rua A, 10")
    x = tg.converter(mensagem(2, "", geo=geo, venue=lugar, media=object(),
                              sender=ANA), "t1", 10)
    assert x.texto.startswith("localização: Café, Rua A, 10\n")

    class MessageMediaGeoLive:
        pass
    viva = tg.converter(mensagem(3, "", geo=geo, media=MessageMediaGeoLive(),
                                 sender=ANA), "t1", 10)
    assert viva.texto == "localização em tempo real"
    acao = m.extras_de(viva)["acoes"][-1]
    assert acao["rotulo"] == "Ver localização em tempo real"
    assert (acao["lat"], acao["lon"]) == (geo.lat, geo.long)


def test_movimento_da_localizacao_muda_o_botao_sem_marcar_edicao(ambiente):
    class MessageMediaGeoLive:
        period = 3600
    ns = types.SimpleNamespace
    data = datetime.datetime(2026, 11, 2, 12, tzinfo=datetime.timezone.utc)
    p = ambiente.criar(ClienteFalso())

    def viva(lat):
        return mensagem(3, "", geo=ns(lat=lat, long=2.0), date=data,
                        media=MessageMediaGeoLive(), sender=ANA)
    x = tg.converter(viva(1.0), "t1", "10")
    assert m.extras_de(x)["acoes"][-1]["ate"] == data.timestamp() + 3600
    ambiente.banco.salvar_mensagens([x])
    asyncio.run(p._ao_editada(ns(message=viva(1.5), chat_id=10)))
    e = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert e.motivo == "localizacao"
    assert m.extras_de(e.mensagem)["acoes"][-1]["lat"] == 1.5
    assert not m.extras_de(e.mensagem)["editada"]
    # a pessoa parou: o Telegram tira o ponto
    asyncio.run(p._ao_editada(ns(message=mensagem(
        3, "", geo=ns(), date=data, media=MessageMediaGeoLive(), sender=ANA),
        chat_id=10)))
    e = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert m.extras_de(e.mensagem)["acoes"][-1]["encerrada"] is True


def test_comandos_de_bot_info():
    ns = types.SimpleNamespace
    info = ns(user_id=5, commands=[ns(command="start", description="Iniciar"),
                                   ns(command="ajuda", description="")])
    assert tg.comandos_de_bot_info([info]) == [("/start", "Iniciar"),
                                               ("/ajuda", "")]
    assert tg.comandos_de_bot_info([info, None], {5: "amelie"}) == [
        ("/start@amelie", "Iniciar"), ("/ajuda@amelie", "")]
    assert tg.comandos_de_bot_info([ns(user_id=5, commands=None)]) == []
    assert tg.dados_do_robo(None) == {"comandos": [], "menu": None,
                                      "privacidade": ""}
    menu = ns(user_id=5, commands=[], privacy_policy_url="https://p",
              menu_button=ns(text="Abrir", url="https://m"))
    assert tg.dados_do_robo(menu) == {
        "comandos": [], "menu": {"texto": "Abrir", "url": "https://m"},
        "privacidade": "https://p"}


def _botao(classe, text, **campos):
    tipo = type(classe, (), campos)()
    return types.SimpleNamespace(text=text, type=tipo)


def test_acoes_do_robo_por_tipo_de_botao():
    ns = types.SimpleNamespace
    Inline = type("ReplyInlineMarkup", (), {})
    marca = Inline()
    marca.rows = [ns(buttons=[
        _botao("InlineButtonTypeCallback", "Sim", data=b"ok",
               requires_password=False),
        _botao("InlineButtonTypeUrl", "Site", url="https://x"),
        _botao("InlineButtonTypeCopy", "Código", copy_text="123"),
        _botao("InlineButtonTypeWebView", "App", url="https://a"),
        _botao("InlineButtonTypeBuy", "Comprar")])]
    acoes = tg.acoes_do_robo(ns(reply_markup=marca))
    assert [a["tipo"] for a in acoes] == [
        "robo_callback", "robo_copiar", "robo_web", "robo_compra"]
    assert acoes[0]["dados"] == "b2s="
    assert acoes[1]["texto"] == "123"
    teclado = type("ReplyKeyboardMarkup", (), {})()
    teclado.rows = [ns(buttons=[
        _botao("ButtonTypeDefault", "Ajuda"),
        _botao("ButtonTypeRequestPhone", "Telefone")])]
    assert [a["tipo"] for a in tg.acoes_do_robo(ns(reply_markup=teclado))] == [
        "robo_texto", "robo_telefone"]
    assert tg.acoes_do_robo(ns(
        reply_markup=type("ReplyKeyboardHide", (), {})())) == [
            {"tipo": "robo_ocultar_teclado"}]
    outros = type("ReplyInlineMarkup", (), {})()
    outros.rows = [ns(buttons=[
        _botao("InlineButtonTypeCallback", "Senha", data=b"x",
               requires_password=True),
        _botao("InlineButtonTypeGame", "Jogar"),
        _botao("InlineButtonTypeSwitchInline", "Buscar", query="q",
               same_peer=True),
        _botao("InlineButtonTypeUrlAuth", "Entrar", url="https://l",
               button_id=3),
        _botao("InlineButtonTypeUserProfile", "Perfil", user_id=9),
        _botao("InlineButtonTypeDisabled", "Parado")])]
    feitos = tg.acoes_do_robo(ns(reply_markup=outros, sender_id=77))
    assert [a["tipo"] for a in feitos] == [
        "robo_callback", "robo_jogo", "robo_inline", "robo_login",
        "robo_perfil", "robo_indisponivel"]
    assert feitos[0]["pede_senha"] is True
    assert feitos[2]["robo"] == "77" and feitos[2]["mesma"] is True
    assert feitos[3]["botao"] == 3
    assert feitos[4]["usuario_id"] == "9"
    assert tg.acoes_do_robo(ns(reply_markup=None)) == []


def test_robo_editar_a_mensagem_troca_texto_e_botoes(ambiente):
    p, banco = ambiente.criar(ClienteFalso()), ambiente.banco
    x = m.Mensagem(p.conta.id, "10", "5", texto="Menu 1", data=1000.0)
    banco.salvar_mensagens([x])
    ns = types.SimpleNamespace
    marca = type("ReplyInlineMarkup", (), {})()
    marca.rows = [ns(buttons=[_botao("InlineButtonTypeCallback", "Voltar",
                                     data=b"v", requires_password=False)])]
    editada = ns(id=5, message="Menu 2", out=False, reply_markup=marca,
                 action=None, media=None, sender=None, date=None)
    asyncio.run(p._ao_editada(ns(message=editada, chat_id=10)))
    y = banco.mensagem(p.conta.id, "10", "5")
    assert y.texto == "Menu 2"
    assert m.extras_de(y)["acoes"][0]["rotulo"] == "Voltar"
    assert m.extras_de(y)["editada"]
    # o mesmo conteudo de novo (so mudaram as reacoes): nada a atualizar
    salvar = banco.salvar_mensagens
    banco.salvar_mensagens = lambda _: pytest.fail("não devia salvar")
    asyncio.run(p._ao_editada(ns(message=editada, chat_id=10)))
    banco.salvar_mensagens = salvar


def test_enviar_localizacao_no_telegram(ambiente):
    class Cliente(ClienteFalso):
        async def send_message(self, ent, texto="", reply_to=None,
                               link_preview=True, file=None):
            self.ponto = file.geo_point
            return mensagem(97, "", out=True)

        async def get_input_entity(self, e):
            return e
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    asyncio.run(p._enviar_localizacao("10", -30.5, -51.25))
    assert (cliente.ponto.lat, cliente.ponto.long) == (-30.5, -51.25)
    assert esperar(ambiente.fila, ev.MensagemNova).enviada_daqui


def test_enviar_contatos_no_telegram_um_por_mensagem(ambiente):
    class Cliente(ClienteFalso):
        cartoes = []

        async def send_message(self, ent, texto="", reply_to=None,
                               link_preview=True, file=None):
            if file.first_name == "Bia":
                raise RuntimeError("falhou")
            self.cartoes.append((file.first_name, file.phone_number))
            return mensagem(98, "", out=True)

        async def get_input_entity(self, e):
            return e
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    asyncio.run(p._enviar_contatos("10", [
        ("Ana", "+5551999998888"), ("Bia", "+5551977776666"),
        ("Cid", "+5551955554444")]))
    assert cliente.cartoes == [("Ana", "+5551999998888"),
                               ("Cid", "+5551955554444")]
    assert "contato Bia" in esperar(ambiente.fila, ev.Aviso).texto


def test_fixar_e_ler_fixadas_no_telegram(ambiente):
    from telethon.tl import types as tipos

    class Cliente(ClienteFalso):
        pinos = []

        async def pin_message(self, ent, id_, notify=False):
            self.pinos.append(("fixa", id_, notify))

        async def unpin_message(self, ent, id_):
            self.pinos.append(("tira", id_))

        async def get_input_entity(self, e):
            return e

        async def get_messages(self, ent, limit=0, filter=None):
            assert filter is tipos.InputMessagesFilterPinned
            return [mensagem(6, "guardada"), mensagem(7, "antiga")]
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    def guardar(id_):
        p.banco.salvar_mensagens([m.Mensagem(p.conta.id, "10", id_, data=1.0,
                                             texto=id_)])
    for i in ("5", "6", "8"):
        guardar(i)
    x = p.banco.mensagem(p.conta.id, "10", "5")
    asyncio.run(p._fixar_mensagem(x, True))
    a = esperar(ambiente.fila, ev.MensagemAtualizada)
    assert (a.motivo, a.quem) == ("fixada", "Você")
    assert m.fixada_agora(a.mensagem) and cliente.pinos == [("fixa", 5, False)]
    # o aviso do proprio pedido nao fala de novo
    aviso = types.SimpleNamespace(peer=tipos.PeerUser(10), messages=[5],
                                  pinned=True)
    asyncio.run(p._ao_fixar(aviso))
    assert ambiente.fila.empty()
    aviso.messages, aviso.pinned = [8], True
    asyncio.run(p._ao_fixar(aviso))
    assert esperar(ambiente.fila, ev.MensagemAtualizada).quem == ""
    # o servico manda: 5 e 8 nao estao la, 6 esta, 7 nem esta guardada
    fora = asyncio.run(p._ler_fixadas("10"))
    assert [y.id for y in fora] == ["7"] and m.fixada_agora(fora[0])
    assert p.banco.mensagem(p.conta.id, "10", "7") is None
    assert {y.id for y in p.banco.mensagens_fixadas(p.conta.id, "10")} == {"6"}



def test_mais_antigas_pede_as_anteriores_a_mais_antiga_guardada(ambiente):
    cliente = ClienteFalso()
    pedidos = []

    async def iter_messages(ent, limit=None, offset_id=0):
        pedidos.append((limit, offset_id))
        if offset_id == 3:
            yield mensagem(2, "m2", sender=ANA)
            yield mensagem(1, "m1", sender=ANA)
    cliente.iter_messages = iter_messages
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        ambiente.banco.salvar_mensagens([
            m.Mensagem("t1", "10", "3", autor="Ana", data=10 ** 10, texto="m3")])
        assert p.buscar_mais_antigas("10", 100) == ""
        fim = esperar(ambiente.fila, ev.MaisAntigas)
        assert (fim.novas, fim.texto) == (2, "")
        assert pedidos == [(100, 3)]
        assert ambiente.banco.mensagem_mais_antiga("t1", "10").id == "1"
        # agora o servidor nao tem nada antes de 1
        assert p.buscar_mais_antigas("10", 100) == ""
        fim = esperar(ambiente.fila, ev.MaisAntigas)
        assert fim.novas == 0 and "não tem mensagens mais antigas" in fim.texto
    finally:
        p.parar()


def test_mais_antigas_com_falha_do_servidor_avisa(ambiente):
    cliente = ClienteFalso()

    def iter_messages(ent, limit=None, offset_id=0):
        raise RuntimeError("sem rede")
    cliente.iter_messages = iter_messages
    p = ambiente.criar(cliente)
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ConversasAtualizadas)
        assert p.buscar_mais_antigas("10", 100) == ""
        assert "Não consegui" in esperar(ambiente.fila, ev.MaisAntigas).texto
    finally:
        p.parar()



def _acao(nome, **campos):
    return type(nome, (), campos)()


def test_avisos_de_entrada_e_saida_viram_frases():
    bia = types.SimpleNamespace(id=2, first_name="Bia", last_name=None,
                                username=None, title=None)
    def aviso(acao, **extra):
        return tg.aviso_de_membros(mensagem(
            5, sender=ANA, sender_id=1, action=acao, **extra))
    assert aviso(_acao("MessageActionChatJoinedByLink", inviter_id=9)) == \
        "Ana Silva entrou no grupo por um convite."
    assert "pedido aprovado" in aviso(_acao("MessageActionChatJoinedByRequest"))
    assert aviso(_acao("MessageActionChatAddUser", users=[1])) == \
        "Ana Silva entrou no grupo."
    assert aviso(_acao("MessageActionChatAddUser", users=[2]),
                 action_entities=[bia]) == "Ana Silva adicionou Bia ao grupo."
    assert aviso(_acao("MessageActionChatDeleteUser", user_id=1)) == \
        "Ana Silva saiu do grupo."
    assert aviso(_acao("MessageActionChatDeleteUser", user_id=2),
                 action_entities=[bia]) == "Ana Silva removeu Bia do grupo."
    assert aviso(_acao("MessageActionChatDeleteUser", user_id=2)) == \
        "Ana Silva removeu um participante do grupo."
    assert aviso(_acao("MessageActionPinMessage")) == ""


def test_converter_guarda_o_aviso_de_entrada_e_descarta_os_outros():
    x = tg.converter(mensagem(5, sender=ANA, action=_acao(
        "MessageActionChatJoinedByLink")), "t1", -77)
    assert x.tipo == m.AVISO_MEMBROS and x.conversa_id == "-77"
    assert x.texto == "Ana Silva entrou no grupo por um convite."
    linha = m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)
    assert "Ana Silva entrou" in linha and "Desconhecido" not in linha
    assert tg.converter(mensagem(6, sender=ANA, action=_acao(
        "MessageActionPinMessage")), "t1", -77) is None


class ClienteComFixadaNaBuscaDeArquivadas(ClienteFalso):
    """A busca de arquivadas tambem traz conversas fixadas da lista principal,
    que nao tem pasta."""

    async def iter_dialogs(self, limit=None, folder=None, archived=None):
        fixada = types.SimpleNamespace(
            id=10, name="Mensagens salvas", unread_count=0, date=DATA,
            pinned=True, folder_id=None, input_entity="peer10",
            is_group=False, is_channel=False,
            dialog=types.SimpleNamespace(read_outbox_max_id=0))
        yield fixada
        if folder == 1:
            yield types.SimpleNamespace(
                id=77, name="Velha", unread_count=0, date=DATA, folder_id=1,
                input_entity="peer77", is_group=False, is_channel=False,
                dialog=types.SimpleNamespace(read_outbox_max_id=0))


def test_fixada_na_busca_de_arquivadas_nao_fica_arquivada(ambiente):
    p = ambiente.criar(ClienteComFixadaNaBuscaDeArquivadas())
    p.iniciar()
    try:
        esperar(ambiente.fila, ev.ContaPronta)
        convs = esperar(ambiente.fila, ev.ConversasAtualizadas).conversas
        assert [c.id for c in convs].count("10") == 1
        por_id = {c.id: c for c in convs}
        assert por_id["10"].fixada and not por_id["10"].arquivada
        assert por_id["77"].arquivada
    finally:
        p.parar()


def test_falha_do_servidor_do_telegram_tem_explicacao():
    # relato do Valmir (03/11/2026): voz que falhou por InterdcCallError
    # aparecia como "erro do Telegram (ValueError)"
    from telethon import errors
    from aurora_social.provedores import telegram as tg
    falha = errors.InterdcCallErrorError(request=None)
    assert "falha nos servidores" in tg._motivo(falha)
    generico = ValueError("Request was unsuccessful 6 time(s)")
    assert "falha nos servidores" in tg._motivo(generico)
    assert tg._motivo(ValueError("outra coisa")) == \
        "erro do Telegram (ValueError)"


def test_grupo_que_proibe_audio_e_modo_lento_tem_explicacao_clara():
    # relato do savio (17/12/2026): voz recusada com CHAT_SEND_AUDIOS_FORBIDDEN
    # aparecia como "voce nao tem permissao para escrever"
    from telethon import errors
    from aurora_social.provedores import telegram as tg
    proibido = errors.ForbiddenError(
        request=None, message="CHAT_SEND_AUDIOS_FORBIDDEN")
    texto = tg._motivo(proibido)
    assert "não permitem enviar áudios" in texto
    voz = errors.ForbiddenError(
        request=None, message="CHAT_SEND_VOICES_FORBIDDEN")
    assert "mensagens de voz" in tg._motivo(voz)
    lento = errors.SlowModeWaitError(request=None, capture=3572)
    assert "daqui a 59 minutos e 32 segundos" in tg._motivo(lento) or \
        "59 minutos" in tg._motivo(lento)
    assert tg._tempo_de_espera(3600) == "1 hora"
    assert tg._tempo_de_espera(90) == "1 minuto e 30 segundos"


def _provedor_de_topicos(resposta=None, erro=None):
    import asyncio
    from telethon.tl import types as T
    pedidos = []

    class Cliente:
        async def __call__(self, req):
            pedidos.append(req)
            if erro:
                raise erro
            return resposta

    p = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    p.cliente = Cliente()
    atualizou = []

    async def entidade(chat):
        return "peer-" + chat

    async def atualizar():
        atualizou.append(True)
    p._entidade = entidade
    p._atualizar_conversas = atualizar
    return p, pedidos, atualizou, asyncio, T


def test_criar_topico_manda_o_pedido_e_devolve_o_id_do_topico():
    from telethon.tl import types as T
    acao = T.MessageActionTopicCreate(title="Avisos", icon_color=0)
    resposta = types.SimpleNamespace(updates=[
        types.SimpleNamespace(message=types.SimpleNamespace(id=77,
                                                            action=acao))])
    p, pedidos, atualizou, asyncio, _ = _provedor_de_topicos(resposta)
    assert p.PODE_CRIAR_TOPICO
    ok, texto, cid = asyncio.run(p._criar_topico("-100555#1", "  Avisos  "))
    assert ok and cid == "-100555#77"
    assert type(pedidos[0]).__name__ == "CreateForumTopicRequest"
    assert pedidos[0].title == "Avisos" and pedidos[0].peer == "peer--100555"
    assert atualizou == [True]


def test_criar_topico_sem_permissao_explica_e_titulo_vazio_nao_pede():
    from telethon import errors
    p, pedidos, _, asyncio, _ = _provedor_de_topicos(
        erro=errors.ChatAdminRequiredError(None))
    ok, texto, cid = asyncio.run(p._criar_topico("-100555", "Avisos"))
    assert not ok and "permissão" in texto and cid == ""
    pedidos.clear()
    ok, texto, _ = asyncio.run(p._criar_topico("-100555", "   "))
    assert not ok and "nome" in texto and pedidos == []


def test_bot_de_descricao_so_vale_a_resposta_ao_pedido(monkeypatch):
    def msg(id_, texto, ref=None, out=False):
        return types.SimpleNamespace(
            id=id_, message=texto, out=out,
            reply_to=types.SimpleNamespace(reply_to_msg_id=ref)
            if ref else None)

    class Cliente:
        async def get_entity(self, nome):
            self.nome = nome
            return "ent"

        async def send_file(self, ent, caminho, voice_note=False):
            self.voz = voice_note
            return types.SimpleNamespace(id=100)

        async def get_messages(self, ent, min_id=0, limit=20):
            return [msg(101, "de um pedido velho", ref=90),
                    msg(102, "Um cachorro na grama.", ref=100),
                    msg(103, "", ref=100), msg(100, "meu pedido", out=True)]

    async def rapido(_):
        return None
    monkeypatch.setattr(tg.asyncio, "sleep", rapido)
    fake = types.SimpleNamespace(cliente=Cliente(), _conversas={},
                                 _rearquivando=set())
    fake._conversar_com_o_bot = types.MethodType(
        tg.ProvedorTelegram._conversar_com_o_bot, fake)
    texto = asyncio.run(tg.ProvedorTelegram._perguntar_bot(
        fake, "AmelieTelegramBot", "x.jpg", False, 5, 0.0))
    assert texto == "Um cachorro na grama."
    assert fake.cliente.nome == "@AmelieTelegramBot"


def _usuario_ana():
    from telethon.tl import types as T
    return T.User(id=11, first_name="Ana", access_hash=5)


def _mensagem_de_ana(id_, texto="receita de bolo"):
    from telethon.tl import types as T
    return T.Message(
        id=id_, peer_id=T.PeerUser(11), message=texto,
        date=datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc),
        out=False)


def test_busca_global_converte_os_resultados_e_cria_a_conversa_que_falta(
        ambiente):
    from telethon.tl import functions, types as T
    pedidos = []

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            pedidos.append(requisicao)
            assert isinstance(requisicao, functions.messages.SearchGlobalRequest)
            return T.messages.MessagesSlice(topics=[],
                messages=[_mensagem_de_ana(5)], chats=[],
                users=[_usuario_ana()], count=1, next_rate=3)
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    achados, proximo = asyncio.run(
        p._buscar_mensagens("bolo", "qualquer", 50))
    assert pedidos[0].q == "bolo" and pedidos[0].offset_rate == 0
    assert pedidos[0].offset_id == 0 and pedidos[0].limit == 50
    assert len(achados) == 1
    x, conv = achados[0]
    assert (x.id, x.conversa_id) == ("5", "11")
    assert "bolo" in x.texto
    assert conv.nome == "Ana" and conv.tipo == "privada"
    assert "11" not in p._conversas      # so passa a existir ao abrir
    assert proximo is None               # veio menos que o pedido: acabou
    p.adotar_conversa(conv)
    assert p._conversas["11"] is conv


def test_busca_global_pagina_seguinte_usa_taxa_conversa_e_id_da_ultima(
        ambiente):
    from telethon.tl import types as T
    pedidos = []

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            pedidos.append(requisicao)
            if len(pedidos) == 1:
                return T.messages.MessagesSlice(topics=[],
                    messages=[_mensagem_de_ana(9), _mensagem_de_ana(8)],
                    chats=[], users=[_usuario_ana()], count=5, next_rate=42)
            return T.messages.MessagesSlice(topics=[],
                messages=[_mensagem_de_ana(7)], chats=[],
                users=[_usuario_ana()], count=5, next_rate=None)
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    achados, proximo = asyncio.run(p._buscar_mensagens("bolo", "fotos", 2))
    assert [x.id for x, _ in achados] == ["9", "8"]
    assert proximo is not None and proximo[0] == 42 and proximo[2] == 8
    assert type(pedidos[0].filter).__name__ == "InputMessagesFilterPhotos"
    achados, depois = asyncio.run(
        p._buscar_mensagens("bolo", "fotos", 2, proximo))
    assert [x.id for x, _ in achados] == ["7"] and depois is None
    assert (pedidos[1].offset_rate, pedidos[1].offset_id) == (42, 8)
    assert pedidos[1].offset_peer == proximo[1]


def test_busca_global_mensagem_unica_nao_fatia_nao_tem_pagina_seguinte(
        ambiente):
    from telethon.tl import types as T

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            return T.messages.Messages(topics=[],
                messages=[_mensagem_de_ana(1), _mensagem_de_ana(2)],
                chats=[], users=[_usuario_ana()])
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    achados, proximo = asyncio.run(p._buscar_mensagens("bolo", "qualquer", 2))
    assert len(achados) == 2 and proximo is None


def test_buscar_global_continua_so_mensagens_e_posts_com_o_cursor(ambiente):
    from telethon.tl import functions, types as T
    visto = []

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            visto.append(type(requisicao).__name__)
            if isinstance(requisicao, functions.contacts.SearchRequest):
                return T.contacts.Found(my_results=[], results=[], chats=[],
                                        users=[])
            return T.messages.MessagesSlice(topics=[],
                messages=[_mensagem_de_ana(len(visto))], chats=[],
                users=[_usuario_ana()], count=9, next_rate=1)
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    primeira = asyncio.run(p._buscar_global("bolo", "tudo", "qualquer", 1))
    assert visto == ["SearchRequest", "SearchGlobalRequest",
                     "SearchPostsRequest"]
    assert set(primeira.proximo) == {"mensagens", "posts"}
    visto.clear()
    segunda = asyncio.run(p._buscar_global("bolo", "tudo", "qualquer", 1,
                                           primeira.proximo))
    assert visto == ["SearchGlobalRequest", "SearchPostsRequest"]  # sem chats
    assert segunda.chats == [] and len(segunda.mensagens) == 1
    visto.clear()
    so_posts = asyncio.run(p._buscar_global(
        "bolo", "tudo", "qualquer", 1, {"posts": primeira.proximo["posts"]}))
    assert visto == ["SearchPostsRequest"] and so_posts.mensagens == []


def test_busca_global_de_chats_diz_o_tipo_e_se_a_conta_participa(ambiente):
    from telethon.tl import types as T

    class Cliente(ClienteFalso):
        async def __call__(self, requisicao):
            assert requisicao.q == "noticias"
            canal = T.Channel(id=100, title="Notícias", photo=T.ChatPhotoEmpty(),
                              date=datetime.datetime(2026, 1, 1,
                                                     tzinfo=datetime.timezone.utc),
                              broadcast=True, username="noticias",
                              participants_count=1500, access_hash=1)
            grupo = T.Channel(id=200, title="Papo", photo=T.ChatPhotoEmpty(),
                              date=datetime.datetime(2026, 1, 1,
                                                     tzinfo=datetime.timezone.utc),
                              megagroup=True, access_hash=2)
            robo = T.User(id=300, first_name="Descreve", bot=True,
                          username="descreve_bot", access_hash=3)
            return T.contacts.Found(
                my_results=[T.PeerChannel(200)],
                results=[T.PeerChannel(100), T.PeerUser(300)],
                chats=[canal, grupo], users=[robo])
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    achados = asyncio.run(p._buscar_chats("noticias"))
    por_nome = {a.conversa.nome: a for a in achados}
    assert [a.conversa.tipo for a in achados] == ["grupo", "canal", "privada"]
    assert por_nome["Papo"].participa and not por_nome["Notícias"].participa
    assert por_nome["Notícias"].usuario == "noticias"
    assert por_nome["Notícias"].membros == 1500
    assert por_nome["Descreve"].bot and por_nome["Descreve"].tipo == "bot"
    assert por_nome["Notícias"].pode_entrar()
    assert not por_nome["Papo"].pode_entrar()
    texto = por_nome["Notícias"].texto_da_lista()
    assert texto.startswith("Canal: Notícias") and "1500 inscritos" in texto
    assert "você não participa" in texto


def test_previa_de_t_me_de_robo_nao_e_erro_e_pede_para_abrir(ambiente):
    from telethon.tl import types as T

    class Cliente(ClienteFalso):
        async def get_entity(self, usuario):
            if usuario == "LivrosBot":
                return T.User(id=7, first_name="Livros", bot=True,
                              access_hash=1)
            return T.Channel(id=100, title="Canal", photo=T.ChatPhotoEmpty(),
                             date=datetime.datetime(
                                 2026, 1, 1, tzinfo=datetime.timezone.utc),
                             broadcast=True, access_hash=2)
    p = ambiente.criar(Cliente())
    p.cliente = Cliente()
    robo = asyncio.run(p._previa({"modo": "publico", "usuario": "LivrosBot"}))
    assert robo == {"pessoa": True, "robo": True, "nome": "Livros"}
    canal = asyncio.run(p._previa({"modo": "publico", "usuario": "Noticias"}))
    assert "pessoa" not in canal and canal["nome"] == "Canal"


def test_motivo_do_convite_so_diz_expirou_quando_expirou():
    class InviteHashExpiredError(Exception):
        pass

    class InviteHashInvalidError(Exception):
        pass

    class ChannelPrivateError(Exception):
        pass

    class FloodWaitError(Exception):
        seconds = 30

    class Estranho(Exception):
        pass
    assert "expirou" in tg.motivo_do_convite(InviteHashExpiredError())
    assert "expirou" not in tg.motivo_do_convite(InviteHashInvalidError())
    assert "não é válido" in tg.motivo_do_convite(InviteHashInvalidError())
    assert "privado" in tg.motivo_do_convite(ChannelPrivateError())
    assert "30 segundos" in tg.motivo_do_convite(FloodWaitError())
    assert "não existe" in tg.motivo_do_convite(ValueError("x"))
    assert "não respondeu" in tg.motivo_do_convite(TimeoutError())
    assert "(Estranho)" in tg.motivo_do_convite(Estranho())
    assert "expirou" not in tg.motivo_do_convite(Estranho())


# ------------------------------------------------ mensagens agendadas
def _cliente_de_agendadas():
    
    class Cliente(ClienteFalso):
        def __init__(self):
            super().__init__()
            self.agendadas = []

        async def send_message(self, ent, texto="", reply_to=None,
                               link_preview=True, file=None, schedule=None,
                               **kw):
            if texto == "falhar":
                raise errors.ChatWriteForbiddenError(None)
            self.agendadas.append((ent, texto, reply_to, schedule))
            return mensagem(55, texto, out=True)

        async def __call__(self, req):
            self.requisicoes.append(req)
            if type(req).__name__ == "GetScheduledHistoryRequest":
                return types.SimpleNamespace(messages=[
                    mensagem(8, "depois", date=datetime.datetime(
                        2026, 11, 13, 12, 0, tzinfo=datetime.timezone.utc)),
                    mensagem(7, "", media=object(), date=datetime.datetime(
                        2026, 11, 12, 12, 0, tzinfo=datetime.timezone.utc))])
            return None
    return Cliente()


def test_agendar_texto_manda_a_data_ao_telegram(ambiente):
    cliente = _cliente_de_agendadas()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    quando = datetime.datetime(2026, 11, 12, 9, 0)
    import asyncio
    ok, motivo = asyncio.run(p._agendar_texto("10", "bom dia", quando, "", None))
    assert ok and motivo == ""
    ent, texto, resposta, agendada = cliente.agendadas[0]
    assert texto == "bom dia" and resposta is None
    assert agendada.replace(tzinfo=None) == quando and agendada.tzinfo
    ok, motivo = asyncio.run(p._agendar_texto("10", "falhar", quando, "", None))
    assert not ok and "permissão" in motivo


def test_agendadas_listam_em_ordem_e_cancelam_e_mudam_a_hora(ambiente):
    import asyncio
    cliente = _cliente_de_agendadas()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    itens = asyncio.run(p._agendadas("10"))
    assert [x["id"] for x in itens] == [7, 8]          # da mais proxima
    assert itens[0]["texto"] == "mídia" and itens[1]["texto"] == "depois"
    assert itens[0]["quando"].tzinfo is None
    assert asyncio.run(p._cancelar_agendadas("10", [7, 8])) == (True, "")
    cancelar = cliente.requisicoes[-1]
    assert type(cancelar).__name__ == "DeleteScheduledMessagesRequest"
    assert list(cancelar.id) == [7, 8]
    assert asyncio.run(p._mudar_horario_agendada(
        "10", 8, datetime.datetime(2026, 11, 20, 8, 30))) == (True, "")
    editar = cliente.requisicoes[-1]
    assert type(editar).__name__ == "EditMessageRequest"
    assert editar.id == 8 and editar.schedule_date.replace(
        tzinfo=None) == datetime.datetime(2026, 11, 20, 8, 30)
    assert tg.ProvedorTelegram.PODE_AGENDAR is True


def test_ler_a_conversa_limpa_mencoes_reacoes_e_o_ponto_de_nao_lida(ambiente):
    import asyncio
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["10"] = "peer10"
    p._pendencias["10"] = (2, 1, True)
    asyncio.run(p._marcar_lida("10"))
    assert cliente.lidas == ["peer10"] and cliente.limpou == (True, True)
    assert cliente.lida_ate == 77        # a ultima do servidor, nao "tudo"
    nomes = [type(r).__name__ for r in cliente.requisicoes]
    desmarcar = cliente.requisicoes[nomes.index("MarkDialogUnreadRequest")]
    assert nomes[-1] == "GetPeerDialogsRequest"   # confere como ficou
    assert desmarcar.unread is False
    assert "10" not in p._pendencias             # ja leu


def test_abrir_conversa_do_telegram_sempre_confirma_a_leitura(ambiente):
    cliente = ClienteFalso()
    p = ambiente.criar(cliente)
    # a contagem daqui pode estar defasada (canal, mensagem por outro
    # caminho): quem manda e o servidor
    assert p.precisa_de_leitura("10")
    assert p.precisa_de_leitura("-100123")
    assert not p.precisa_de_leitura(tg.PREFIXO_STATUS + "5")


class ClienteDeTopicos(ClienteFalso):
    """Grupo com topicos: 1 (Geral) lido, 5 com 3 nao lidas e uma mencao."""

    def __init__(self):
        super().__init__()
        self.lidos = set()

    def _topico(self, id, nao_lidas, mencoes=0):
        lido = id in self.lidos
        return types.SimpleNamespace(
            id=id, title="T%d" % id, top_message=id * 100,
            unread_count=0 if lido else nao_lidas,
            unread_mentions_count=0 if lido else mencoes,
            unread_reactions_count=0, read_inbox_max_id=0)

    async def __call__(self, requisicao):
        self.requisicoes.append(requisicao)
        nome = type(requisicao).__name__
        if nome == "ReadDiscussionRequest":
            self.lidos.add(requisicao.msg_id)
        if nome in ("GetForumTopicsRequest", "GetForumTopicsByIDRequest"):
            todos = [self._topico(1, 0), self._topico(5, 3, 1)]
            ids = getattr(requisicao, "topics", None)
            return types.SimpleNamespace(topics=[
                t for t in todos if ids is None or t.id in ids])


def test_abrir_topico_le_ate_a_ultima_do_servidor_sem_mensagem_guardada(
        ambiente):
    import asyncio
    cliente = ClienteDeTopicos()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["-1009"] = "grupo"
    asyncio.run(p._marcar_lida("-1009#5"))       # nada guardado aqui
    lidas = [r for r in cliente.requisicoes
             if type(r).__name__ == "ReadDiscussionRequest"]
    assert [(r.msg_id, r.read_max_id) for r in lidas] == [(5, 500)]
    mencoes = [r for r in cliente.requisicoes
               if type(r).__name__ == "ReadMentionsRequest"]
    assert [r.top_msg_id for r in mencoes] == [5]


def test_marcar_o_grupo_com_topicos_le_cada_topico_pendente(ambiente):
    import asyncio
    cliente = ClienteDeTopicos()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["-1009"] = "grupo"
    for cid in ("-1009", "-1009#1", "-1009#5"):
        p._conversas[cid] = m.Conversa("t1", cid, "G", "telegram", "grupo",
                                       nao_lidas=3)
    asyncio.run(p._marcar_lida("-1009"))
    lidas = [r.msg_id for r in cliente.requisicoes
             if type(r).__name__ == "ReadDiscussionRequest"]
    assert lidas == [5]                          # o Geral nao tinha nada
    assert p._conversas["-1009#5"].nao_lidas == 0
    assert cliente.lidas == []                   # nao le o grupo como canal


class ClienteDeGrupoComContagem(ClienteDeTopicos):
    """Topicos lidos, mas o dialogo do grupo ainda conta 4 nao lidas (como
    o celular que mostra o grupo como mensagens)."""

    def __init__(self):
        super().__init__()
        self.lidos = {1, 5}

    async def __call__(self, requisicao):
        if type(requisicao).__name__ == "GetPeerDialogsRequest":
            self.requisicoes.append(requisicao)
            lido = getattr(self, "lida_ate", None) == 900
            return types.SimpleNamespace(dialogs=[types.SimpleNamespace(
                unread_count=0 if lido else 4, read_inbox_max_id=800,
                top_message=900, unread_mark=False,
                view_forum_as_messages=True)])
        return await super().__call__(requisicao)


def test_grupo_com_topicos_lidos_mas_contando_nao_lidas_e_lido_inteiro(
        ambiente):
    import asyncio
    cliente = ClienteDeGrupoComContagem()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["-1009"] = "grupo"
    asyncio.run(p._marcar_lida("-1009#5"))
    assert cliente.lidas == ["grupo"] and cliente.lida_ate == 900


def test_grupo_com_topico_pendente_nao_e_lido_inteiro(ambiente):
    import asyncio
    cliente = ClienteDeGrupoComContagem()
    cliente.lidos = {1}                    # o 5 continua com 3 nao lidas
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["-1009"] = "grupo"
    asyncio.run(p._marcar_lida("-1009#1"))
    assert cliente.lidas == []


def test_grupo_com_topicos_lidos_e_lido_inteiro_mesmo_contando_zero(ambiente):
    import asyncio
    # o servidor ja conta zero, mas um aplicativo que mostra o grupo como
    # uma conversa so precisa do aviso de "grupo lido"
    cliente = ClienteDeGrupoComContagem()
    cliente.lida_ate = 900                 # dialogo ja com 0 nao lidas
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._entidades["-1009"] = "grupo"
    cliente.lidas = []
    asyncio.run(p._marcar_lida("-1009#5"))
    assert cliente.lidas == ["grupo"]


def test_agendar_arquivo_manda_o_arquivo_com_a_data_ao_telegram(ambiente,
                                                                tmp_path):
    import asyncio
    from aurora_social.midia.envio import Anexo
    cliente = _cliente_de_agendadas()
    enviados = []

    async def send_file(ent, caminho, caption=None, schedule=None,
                        reply_to=None, force_document=False, **kw):
        if caption == "falhar":
            raise errors.ChatWriteForbiddenError(None)
        enviados.append((caminho, caption, schedule, reply_to,
                         force_document, kw))
    cliente.send_file = send_file
    p = ambiente.criar(cliente)
    p.cliente = cliente
    arq = tmp_path / "a.jpg"
    arq.write_bytes(b"x")
    anexo = Anexo(str(arq), m.FOTO, "a.jpg", "image/jpeg", 1)
    quando = datetime.datetime(2026, 11, 12, 9, 0)
    assert asyncio.run(p._agendar_arquivo(
        "10", anexo, "olha isso", quando, "", None)) == (True, "")
    caminho, legenda, agendada, resposta, doc, extra = enviados[0]
    assert caminho == str(arq) and legenda == "olha isso" and not doc
    assert agendada.replace(tzinfo=None) == quando and agendada.tzinfo
    voz = Anexo(str(arq), m.VOZ, "v.ogg", "audio/ogg", 1, segundos=4)
    asyncio.run(p._agendar_arquivo("10", voz, "", quando, "", None))
    assert enviados[1][5]["voice_note"] is True
    doc = Anexo(str(arq), m.DOCUMENTO, "d.pdf", "application/pdf", 1)
    asyncio.run(p._agendar_arquivo("10", doc, "", quando, "", None))
    assert enviados[2][4] is True               # force_document
    ok, motivo = asyncio.run(p._agendar_arquivo(
        "10", anexo, "falhar", quando, "", None))
    assert not ok and "permissão" in motivo


def test_agendada_com_midia_aparece_com_o_tipo_na_lista(ambiente):
    import asyncio
    cliente = _cliente_de_agendadas()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    itens = asyncio.run(p._agendadas("10"))
    assert itens[0]["texto"] == "mídia"
    assert tg._rotulo_da_midia(types.SimpleNamespace(photo=object())) == "foto"
    assert tg._rotulo_da_midia(types.SimpleNamespace(
        voice=object())) == "mensagem de voz"


def test_perguntar_bot_texto_manda_o_texto_e_devolve_a_resposta(ambiente):
    import asyncio
    textos = []

    class Cliente(ClienteFalso):
        async def get_entity(self, quem):
            return quem

        async def send_message(self, ent, texto="", **kw):
            textos.append((ent, texto))
            return types.SimpleNamespace(id=100)

        async def get_messages(self, ent, min_id=0, limit=20):
            return [types.SimpleNamespace(
                id=101, out=False, message="Good morning",
                reply_to=types.SimpleNamespace(reply_to_msg_id=100))]
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    r = asyncio.run(p._perguntar_bot("tradutor", None, False, 5, 0.0,
                                     "Bom dia"))
    assert r == "Good morning" and textos == [("@tradutor", "Bom dia")]
    with pytest.raises(RuntimeError) as erro:
        p.perguntar_bot_texto("tradutor", "x" * (tg.LIMITE_DE_TEXTO_AO_BOT + 1))
    assert "grande demais" in str(erro.value)


class _Botao:
    def __init__(self, texto):
        self.text = texto


def _bot_que_pede_o_idioma(rotulos, apos_clique, edita=False):
    """Cliente falso de um bot tradutor: responde com o pedido de idioma
    (e botoes) e, depois do clique, com a traducao (nova mensagem ou o
    mesmo pedido editado)."""
    estado = {"cliques": []}

    class Pedido:
        id = 101
        out = False
        reply_to = types.SimpleNamespace(reply_to_msg_id=100)

        @property
        def message(self):
            return apos_clique if (edita and estado["cliques"]) else \
                "Seleccioná el idioma de destino"

        @property
        def buttons(self):
            return None if (edita and estado["cliques"]) else [
                [_Botao(t) for t in linha] for linha in rotulos]

        async def click(self, i, j):
            estado["cliques"].append((i, j))

    class Cliente(ClienteFalso):
        async def get_entity(self, quem):
            return quem

        async def send_message(self, ent, texto="", **kw):
            return types.SimpleNamespace(id=100)

        async def get_messages(self, ent, min_id=0, limit=20):
            achadas = [Pedido()]
            if estado["cliques"] and not edita:
                achadas.append(types.SimpleNamespace(
                    id=102, out=False, message=apos_clique, buttons=None,
                    reply_to=types.SimpleNamespace(reply_to_msg_id=101)))
            return achadas
    return Cliente(), estado


@pytest.mark.parametrize("edita", [False, True])
def test_bot_tradutor_aperta_o_botao_do_idioma_e_devolve_a_traducao(
        ambiente, edita):
    import asyncio
    rotulos = [["\U0001f1ea\U0001f1f8 Español", "\U0001f1fa\U0001f1f8 Inglés"],
               ["\U0001f1e7\U0001f1f7 Português"]]
    cliente, estado = _bot_que_pede_o_idioma(rotulos, "Good morning", edita)
    p = ambiente.criar(cliente)
    p.cliente = cliente
    r = asyncio.run(p._perguntar_bot("tradutor", None, False, 8, 0.0,
                                     "Bom dia", "English"))
    assert r == "Good morning"
    assert estado["cliques"] == [(0, 1)]          # o botao de Inglés


def test_bot_tradutor_sem_o_botao_do_idioma_avisa(ambiente):
    import asyncio
    cliente, estado = _bot_que_pede_o_idioma([["Klingon"]], "x")
    p = ambiente.criar(cliente)
    p.cliente = cliente
    with pytest.raises(RuntimeError) as erro:
        asyncio.run(p._perguntar_bot("tradutor", None, False, 8, 0.0,
                                     "Bom dia", "English"))
    assert "botão de English" in str(erro.value) and not estado["cliques"]


def test_achar_o_botao_do_idioma_por_nome_ou_bandeira():
    from aurora_social.nucleo.ia import catalogo as cat
    rotulos = [["Español", "English"], ["\U0001f1e7\U0001f1f7"],
               ["Français", "Deutsch", "Italiano"]]
    assert cat.botao_do_idioma(rotulos, "English") == (0, 1)
    assert cat.botao_do_idioma(rotulos, "Spanish") == (0, 0)
    assert cat.botao_do_idioma(rotulos, "Brazilian Portuguese") == (1, 0)
    assert cat.botao_do_idioma(rotulos, "French") == (2, 0)
    assert cat.botao_do_idioma(rotulos, "German") == (2, 1)
    assert cat.botao_do_idioma(rotulos, "Italian") == (2, 2)
    assert cat.botao_do_idioma([["Português (Portugal)",
                                 "Português (Brasil)"]],
                               "Brazilian Portuguese") == (0, 1)
    assert cat.botao_do_idioma([["Klingon"]], "English") is None


def _cliente_de_bot_com_conversa(respostas, resposta_final="ok"):
    from telethon.tl import types as tt
    chamadas = []

    class Cliente(ClienteFalso):
        async def get_entity(self, quem):
            return tt.User(id=77)

        async def send_message(self, ent, texto="", **kw):
            return types.SimpleNamespace(id=100)

        async def get_messages(self, ent, min_id=0, limit=20):
            if isinstance(respostas, Exception):
                raise respostas
            return [types.SimpleNamespace(
                id=101, out=False, message=resposta_final, buttons=None,
                reply_to=types.SimpleNamespace(reply_to_msg_id=100))]

        async def send_read_acknowledge(self, ent, *a, **k):
            chamadas.append(("lida", ent))

        async def edit_folder(self, ent, pasta):
            chamadas.append(("pasta", pasta))
    return Cliente(), chamadas


@pytest.mark.parametrize("arquivada,deve", [(True, True), (False, False)])
def test_conversa_arquivada_com_o_bot_volta_para_arquivadas(
        ambiente, arquivada, deve):
    import asyncio
    cliente, chamadas = _cliente_de_bot_com_conversa([])
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._conversas["77"] = m.Conversa("t1", "77", "Bot", "telegram", "privada",
                                    arquivada=arquivada, nao_lidas=2)
    r = asyncio.run(p._perguntar_bot("tradutor", None, False, 5, 0.0, "oi"))
    assert r == "ok"
    assert (("pasta", 1) in chamadas) is deve
    assert (("lida", None) in [(a, None) for a, _ in chamadas]) is deve
    assert not p._rearquivando
    if deve:
        assert p._conversas["77"].arquivada and p._conversas["77"].nao_lidas == 0


def test_conversa_arquivada_com_o_bot_volta_mesmo_se_o_pedido_falha(
        ambiente):
    import asyncio
    cliente, chamadas = _cliente_de_bot_com_conversa(
        ValueError("sem rede"))
    p = ambiente.criar(cliente)
    p.cliente = cliente
    p._conversas["77"] = m.Conversa("t1", "77", "Bot", "telegram", "privada",
                                    arquivada=True)
    with pytest.raises(ValueError):
        asyncio.run(p._perguntar_bot("tradutor", None, False, 5, 0.0, "oi"))
    assert ("pasta", 1) in chamadas and not p._rearquivando


def test_privacidade_manter_arquivadas_do_telegram_le_e_grava(ambiente):
    import asyncio
    from telethon.tl import types as tt

    class Cliente(ClienteFalso):
        def __init__(self):
            super().__init__()
            self.gravadas = []
            self.global_ = tt.GlobalPrivacySettings(
                keep_archived_unmuted=False, keep_archived_folders=False,
                hide_read_marks=False)

        async def __call__(self, req):
            nome = type(req).__name__
            if nome == "GetGlobalPrivacySettingsRequest":
                return self.global_
            if nome == "SetGlobalPrivacySettingsRequest":
                self.gravadas.append(req.settings)
                self.global_ = req.settings
                return req.settings
            return types.SimpleNamespace(rules=[])
    cliente = Cliente()
    p = ambiente.criar(cliente)
    p.cliente = cliente
    assert asyncio.run(p._ler_privacidade())["keeparchived"] == "unarchive"
    asyncio.run(p._gravar_privacidade("keeparchived", "keep"))
    gravada = cliente.gravadas[-1]
    assert gravada.keep_archived_unmuted and gravada.keep_archived_folders
    assert asyncio.run(p._ler_privacidade())["keeparchived"] == "keep"
    asyncio.run(p._gravar_privacidade("keeparchived", "unarchive"))
    assert not cliente.gravadas[-1].keep_archived_unmuted


def test_apagar_conversa_no_telegram_limpa_o_historico_sem_sair():
    from telethon.tl.functions.messages import DeleteHistoryRequest
    enviados = []

    async def cliente(req):
        enviados.append(req)
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._entidades = {"55": "entidade-55"}
    prov._agendar = lambda coro: asyncio.run(coro)
    assert tg.ProvedorTelegram.APAGA_NA_CONTA is True
    assert prov.apagar_conversa("55") is True
    pedido = enviados[-1]
    assert isinstance(pedido, DeleteHistoryRequest)
    assert pedido.peer == "entidade-55" and pedido.just_clear is False
    assert pedido.revoke is False                 # nunca apaga pros outros


def test_limpar_conversa_no_telegram_mantem_o_dialogo():
    from telethon.tl.functions.messages import DeleteHistoryRequest
    enviados = []

    async def cliente(req):
        enviados.append(req)
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._entidades = {"55": "entidade-55"}
    prov._agendar = lambda coro: asyncio.run(coro)
    assert prov.limpar_conversa("55") is True
    pedido = enviados[-1]
    assert isinstance(pedido, DeleteHistoryRequest) and pedido.just_clear


def test_apagar_historico_sem_derrubar_com_erro_do_telegram():
    async def cliente(req):
        raise RuntimeError("sem permissão")
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._entidades = {"55": "entidade-55"}
    asyncio.run(prov._apagar_historico("55", just_clear=False))  # nao estoura


def test_apagar_conversa_no_telegram_para_todos_manda_revoke():
    from telethon.tl.functions.messages import DeleteHistoryRequest
    enviados = []

    async def cliente(req):
        enviados.append(req)
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._entidades = {"55": "entidade-55"}
    prov._agendar = lambda coro: asyncio.run(coro)
    assert tg.ProvedorTelegram.APAGA_PARA_TODOS is True
    assert prov.apagar_conversa("55", para_todos=True) is True
    assert enviados[-1].revoke is True


def test_apagar_para_todos_sem_direitos_tenta_de_novo_so_na_conta():
    from telethon.tl.functions.messages import DeleteHistoryRequest
    enviados = []

    async def cliente(req):
        enviados.append(req)
        if req.revoke:
            raise RuntimeError("sem permissão de administrador")
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._entidades = {"55": "entidade-55"}
    asyncio.run(prov._apagar_historico("55", just_clear=False,
                                       para_todos=True))
    assert [e.revoke for e in enviados] == [True, False]  # repescagem


def test_pastas_do_telegram_viram_conversas_por_pasta():
    from telethon.tl import types as tipos
    pf = tipos.DialogFilter(
        id=4, title=tipos.TextWithEntities(text="Trabalho", entities=[]),
        pinned_peers=[], include_peers=[tipos.InputPeerUser(55, 1)],
        exclude_peers=[], groups=True)
    padrao = tipos.DialogFilterDefault()

    async def cliente(req):
        return types.SimpleNamespace(filters=[padrao, pf])
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    dialogos = [
        {"id": "55", "usuario": True, "contato": True, "bot": False,
         "grupo": False, "canal": False, "silenciada": False,
         "nao_lida": False, "arquivada": False},
        {"id": "-100", "usuario": False, "contato": False, "bot": False,
         "grupo": True, "canal": False, "silenciada": False,
         "nao_lida": False, "arquivada": False},
        {"id": "77", "usuario": True, "contato": True, "bot": False,
         "grupo": False, "canal": False, "silenciada": False,
         "nao_lida": False, "arquivada": False}]
    asyncio.run(prov._atualizar_pastas(dialogos))
    assert prov.pastas() == [("4", "Trabalho", {"55", "-100"})]


def test_mudar_pasta_do_telegram_inclui_e_tira_a_conversa():
    from telethon.tl import types as tipos
    pf = tipos.DialogFilter(
        id=4, title=tipos.TextWithEntities(text="Trabalho", entities=[]),
        pinned_peers=[], include_peers=[], exclude_peers=[], groups=True)
    enviados = []

    async def cliente(req):
        if type(req).__name__ == "GetDialogFiltersRequest":
            return types.SimpleNamespace(filters=[pf])
        enviados.append(req)
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    prov._pastas = [("4", "Trabalho", set())]
    peer = tipos.InputPeerUser(55, 1)
    ok, _t = asyncio.run(prov._definir_pasta(peer, "55", "4", True))
    assert ok and enviados[-1].filter.include_peers == [peer]
    assert prov.pastas()[0][2] == {"55"}
    ok, _t = asyncio.run(prov._definir_pasta(peer, "55", "4", False))
    assert ok and enviados[-1].filter.include_peers == []
    assert enviados[-1].filter.exclude_peers == [peer]   # pasta por regra
    assert prov.pastas()[0][2] == set()


def test_comentarios_do_post_abrem_conversa_no_grupo_de_discussao():
    from telethon.tl import types as tipos
    topo = types.SimpleNamespace(
        id=900, peer_id=tipos.PeerChannel(777),
        replies=types.SimpleNamespace(replies=3))
    pedidos = []

    class Cliente:
        async def __call__(self, req):
            pedidos.append(type(req).__name__)
            return types.SimpleNamespace(messages=[topo])

        async def get_input_entity(self, peer):
            return tipos.InputPeerChannel(777, 5)
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = Cliente()
    prov.conta = types.SimpleNamespace(id="t1")
    prov.servico = "telegram"
    prov._conversas, prov._entidades = {}, {"-100": "canal"}
    ok, texto, conv = asyncio.run(prov._comentarios_de("-100", 42, "Olá"))
    assert ok and conv.id == "-100#c42" and conv.nome == "Comentários de Olá"
    assert prov._topo_dos_comentarios == {"-100#c42": 900}
    assert prov._entidades["-100#c42"].channel_id == 777
    assert prov._resposta_em("-100#c42", "") == 900     # comentario novo
    assert prov._resposta_em("-100#c42", "950") == 950  # resposta a outro


def test_post_de_canal_com_comentarios_guarda_a_contagem():
    msg = mensagem(7, "Post", replies=types.SimpleNamespace(
        comments=True, replies=4))
    x = tg.converter(msg, "t1", "-100")
    extras = m.extras_de(x)
    assert extras["comentavel"] and extras["comentarios"] == 4
    assert "(4 comentários)" in m.formatar(x, 1)


# ------------------------------------- prévia do convite (CheckChatInvite)
def _previa_com(resposta):
    async def cliente(req):
        return resposta
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    return asyncio.run(prov._previa({"modo": "convite", "codigo": "ABCDEFGHIJ"}))


def test_previa_do_convite_de_canal_e_de_grupo():
    from telethon.tl import types as tipos
    r = _previa_com(tipos.ChatInvite(
        title="Canal X", photo=tipos.PhotoEmpty(id=0), participants_count=42,
        color=0, broadcast=True, about="sobre"))
    assert r == {"nome": "Canal X", "membros": 42, "descricao": "sobre",
                 "ja_participa": False, "tipo": "canal"}
    r = _previa_com(tipos.ChatInvite(
        title="Grupo Y", photo=tipos.PhotoEmpty(id=0), participants_count=None,
        color=0, megagroup=True))
    assert r["nome"] == "Grupo Y" and r["membros"] == 0 and not r["tipo"]


def test_previa_do_convite_de_canal_que_se_espia_sem_entrar():
    """ChatInvitePeek nao tem `title`: antes dava AttributeError e a janela
    dizia 'Não consegui consultar o convite (AttributeError)'."""
    from telethon.tl import types as tipos
    chat = tipos.Channel(id=1, title="Canal Z", photo=tipos.ChatPhotoEmpty(),
                         date=datetime.datetime.now(datetime.timezone.utc),
                         broadcast=True, participants_count=7)
    r = _previa_com(tipos.ChatInvitePeek(chat=chat, expires=0))
    assert r["nome"] == "Canal Z" and r["membros"] == 7
    assert r["tipo"] == "canal" and r["ja_participa"] is False


def test_previa_do_convite_ja_participa():
    from telethon.tl import types as tipos
    chat = types.SimpleNamespace(title="Turma")
    r = _previa_com(tipos.ChatInviteAlready(chat=chat))
    assert r["ja_participa"] is True and r["nome"] == "Turma"


def test_previa_com_erro_inesperado_registra_o_texto(caplog):
    async def cliente(req):
        raise AttributeError("'X' object has no attribute 'y'")
    prov = tg.ProvedorTelegram.__new__(tg.ProvedorTelegram)
    prov.cliente = cliente
    r = asyncio.run(prov._previa({"modo": "convite", "codigo": "ABCDEFGHIJ"}))
    assert "AttributeError" in r["erro"]
    assert "no attribute 'y'" in caplog.text
    assert "ABCDEFGHIJ" not in caplog.text


# ------------------------------------------- ultima mensagem do dialogo
def test_guardar_ultimas_grava_so_as_que_faltam(tmp_path):
    """A conversa mudou com o Aurora Social fechado: a ultima mensagem que o
    Telegram manda junto do dialogo entra no banco (o trecho da lista), sem
    regravar a que ja estava la."""
    banco = Banco(str(tmp_path / "t.db"))
    prov = object.__new__(tg.ProvedorTelegram)
    prov.banco = banco
    prov.conta = types.SimpleNamespace(id="t1")

    async def sem_mencoes(msgs):
        return None
    prov._resolver_mencoes = sem_mencoes
    conv = m.Conversa(conta_id="t1", id="10", nome="Canal", servico="telegram",
                      tipo="canal")
    antiga = tg.converter(mensagem(6, "antiga", sender=ANA), "t1", "10")
    banco.salvar_mensagens([antiga])
    asyncio.run(prov._guardar_ultimas([(conv, mensagem(7, "nova", sender=ANA))]))
    assert banco.mensagem("t1", "10", "7").texto == "nova"
    # a que ja existe nao e regravada
    asyncio.run(prov._guardar_ultimas([(conv, mensagem(6, "outra", sender=ANA))]))
    assert banco.mensagem("t1", "10", "6").texto == "antiga"
