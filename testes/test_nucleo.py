# SPDX-License-Identifier: GPL-3.0-or-later
"""Modelos, formatacao, eventos, banco e configuracao."""
import json
import sys
import threading
import time

import pytest

from aurora_social import config
from aurora_social.armazenamento.banco import Banco
from aurora_social.nucleo import eventos as ev
from aurora_social.nucleo import modelos as m

AGORA = time.mktime((2026, 10, 13, 15, 0, 0, 0, 0, -1))


def msg(**k):
    base = dict(conta_id="t1", conversa_id="10", id="1", autor="Ana",
                data=AGORA - 60)
    base.update(k)
    return m.Mensagem(**base)


# ----------------------------------------------------------- formatacao
def test_hora_legivel():
    assert m.hora_legivel(AGORA - 60, AGORA) == "14:59"
    assert m.hora_legivel(AGORA - 86400, AGORA).startswith("ontem ")
    assert m.hora_legivel(AGORA - 10 * 86400, AGORA) == "03/10 15:00"
    assert m.hora_legivel(AGORA - 400 * 86400, AGORA).count("/") == 2
    assert m.hora_legivel(0, AGORA) == ""
    # datas que o Windows recusa (zero do Go, milissegundos, infinito) nao
    # derrubam nada
    for ruim in (-62135596800, -1, 10 ** 12, 10 ** 18, float("inf")):
        assert m.hora_legivel(ruim, AGORA) == ""
        assert m.texto_presenca("offline", ruim, "recentemente") ==             "visto por último recentemente"
        assert m.texto_presenca("offline", ruim) == ""


def test_estilos():
    a = msg(texto="Bom dia!")
    b = msg(id="2", texto="Tudo bem?")
    assert m.formatar(a, m.ESTILO_AUTOR_PRIMEIRO, agora=AGORA) == \
        "Ana, 14:59: Bom dia!"
    assert m.formatar(a, m.ESTILO_CONTEUDO_PRIMEIRO, agora=AGORA) == \
        "Bom dia! Ana, 14:59"
    assert m.formatar(b, m.ESTILO_AUTOR_SO_QUANDO_MUDA, a, AGORA) == \
        "Tudo bem?"
    eu = msg(id="3", minha=True, texto="Tudo", estado=m.LIDA)
    assert m.formatar(eu, m.ESTILO_AUTOR_PRIMEIRO, agora=AGORA) == \
        "Você, 14:59: Tudo, lida"


def test_conteudo_de_midias():
    assert m.conteudo(msg(tipo=m.VOZ, segundos=75)) == \
        "mensagem de voz, 1 minuto e 15 segundos"
    assert m.conteudo(msg(tipo=m.DOCUMENTO, nome_arquivo="a.pdf",
                          tamanho=2048)) == "documento, a.pdf, 2 KB"
    assert m.conteudo(msg(tipo=m.FOTO, texto="praia")) == \
        "foto, legenda: praia"
    assert m.conteudo(msg(tipo=m.OUTRO)) == "mensagem sem suporte ainda"
    assert m.conteudo(msg(tipo=m.FIGURINHA)) == "figurinha"
    # figurinha com audio embutido (25/11): entra a duracao
    assert m.conteudo(msg(tipo=m.FIGURINHA, segundos=3)) == \
        "figurinha, 3 segundos"


def test_resposta():
    r = msg(id="5", texto="sim", resposta_a="1")
    assert m.formatar(r, 1, agora=AGORA, respondida="Bruno") == \
        "Ana, 14:59: sim, em resposta a Bruno"
    assert "sim, em resposta a uma mensagem mais antiga" in m.formatar(
        r, 1, agora=AGORA)
    original = msg(id="1", texto="você vai hoje?")
    assert m.formatar(r, 1, agora=AGORA, respondida=original) == \
        'Ana, 14:59: sim, em resposta a Ana: "você vai hoje?"'


def test_rotulo_conversa():
    c = m.Conversa("t1", "10", "Grupo", "telegram", nao_lidas=3)
    assert m.rotulo_conversa(c) == "Grupo, Telegram, 3 não lidas"
    c.nao_lidas = 1
    assert m.rotulo_conversa(c).endswith("1 não lida")


def test_normalizar_telefone():
    assert m.normalizar_telefone("(51) 99999-8888") == "+5551999998888"
    assert m.normalizar_telefone("+55 51 99999 8888") == "+5551999998888"
    assert m.normalizar_telefone("0044 7700 900123") == "+447700900123"
    assert m.normalizar_telefone("123") is None
    assert m.normalizar_telefone("") is None


# --------------------------------------------------------------- eventos
def test_barramento_isola_erros():
    recebidos = []
    b = ev.Barramento()
    b.ouvir(lambda e: 1 / 0)
    b.ouvir(recebidos.append)
    b.publicar(ev.Aviso("t1", "oi"))
    assert recebidos and recebidos[0].texto == "oi"


def test_barramento_usa_entregador():
    usados = []

    def entregar(f, *a):
        usados.append(threading.current_thread().name)
        f(*a)
    b = ev.Barramento(entregar)
    b.ouvir(lambda e: None)
    b.publicar(ev.Aviso("t1", "x"))
    assert usados


# ----------------------------------------------------------------- banco
def test_banco_conversas_e_mensagens(tmp_path):
    b = Banco(str(tmp_path / "t.db"))
    b.salvar_conversas([
        m.Conversa("t1", "10", "Ana", data=AGORA - 10, nao_lidas=2),
        m.Conversa("t1", "20", "Bruno", data=AGORA),
        m.Conversa("w1", "30", "Outra conta"),
    ])
    assert [c.nome for c in b.conversas("t1")] == ["Bruno", "Ana"]
    b.atualizar_conversa("t1", "10", nao_lidas=0)
    assert b.conversas("t1")[1].nao_lidas == 0

    lista = [msg(id=str(i), data=AGORA + i, texto="m%d" % i,
                 minha=(i % 2 == 0)) for i in range(1, 8)]
    b.salvar_mensagens(lista)
    ult = b.mensagens("t1", "10", limite=3)
    assert [x.id for x in ult] == ["5", "6", "7"]
    assert ult[1].minha is True and ult[0].minha is False

    b.salvar_mensagens([msg(id="7", data=AGORA + 7, texto="editada")])
    assert b.mensagens("t1", "10")[-1].texto == "editada"

    b.marcar_lidas_pelo_outro("t1", "10", 4, m.LIDA)
    estados = {x.id: x.estado for x in b.mensagens("t1", "10")}
    assert estados["2"] == m.LIDA and estados["4"] == m.LIDA
    assert estados["6"] == ""

    b.apagar_conta("t1")
    assert b.conversas("t1") == [] and b.mensagens("t1", "10") == []
    assert len(b.conversas("w1")) == 1
    b.fechar()


def test_banco_ids_numericos_ordenam_como_numero(tmp_path):
    b = Banco(str(tmp_path / "t.db"))
    b.salvar_mensagens([msg(id="9", data=AGORA), msg(id="10", data=AGORA)])
    assert [x.id for x in b.mensagens("t1", "10")] == ["9", "10"]


def test_banco_varias_threads(tmp_path):
    b = Banco(str(tmp_path / "t.db"))

    def gravar(k):
        b.salvar_mensagens([msg(id="%d-%d" % (k, i)) for i in range(50)])
    ts = [threading.Thread(target=gravar, args=(k,)) for k in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(b.mensagens("t1", "10", limite=1000)) == 200


# ---------------------------------------------------------------- config
def test_config_e_contas(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    c = config.Config()
    assert c.get("estilo") == 1 and c.contas() == []
    c.salvar_conta({"id": "t1", "servico": "telegram", "telefone": "+55"})
    c.set("estilo", 3)
    c2 = config.Config()
    assert c2.get("estilo") == 3 and c2.contas()[0]["id"] == "t1"
    c2.remover_conta("t1")
    assert config.Config().contas() == []


def test_config_corrompida_usa_padroes(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    (tmp_path / "config.json").write_text("{nao e json", encoding="utf-8")
    assert config.Config().get("falar_novas") is False
    assert config.Config().get("status_no_titulo") is True


def test_credenciais_do_arquivo_de_testes(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    arq = tmp_path / "configuracao-telegram.txt"
    arq.write_text("# comentario\nAPI_ID=12345\nAPI_HASH=0123456789abcdef0123456789abcdef\n"
                   "TELEFONE=+5551999998888\n", encoding="utf-8")
    c = config.Config()
    assert config.credenciais_telegram(c, str(tmp_path / "nao.txt")) is None
    assert config.credenciais_telegram(c, str(arq)) == (
        12345, "0123456789abcdef0123456789abcdef")
    # ficou gravado na configuracao
    salvo = json.loads((tmp_path / "config.json").read_text("utf-8"))
    assert salvo["telegram_api_id"] == 12345
    assert config.telefone_dos_testes(str(arq)) == "+5551999998888"


def test_mascarar_telefone():
    assert config.mascarar_telefone("+5551999998888") == "+55...8888"
    assert "9999" not in config.mascarar_telefone("+5551999998888")


def test_banco_antigo_ganha_a_coluna_remetente(tmp_path):
    import sqlite3
    caminho = str(tmp_path / "antigo.db")
    con = sqlite3.connect(caminho)
    con.executescript("""
        CREATE TABLE mensagens (conta_id TEXT NOT NULL, conversa_id TEXT NOT
        NULL, id TEXT NOT NULL, autor TEXT NOT NULL DEFAULT '', minha INTEGER
        NOT NULL DEFAULT 0, data REAL NOT NULL DEFAULT 0, tipo TEXT NOT NULL
        DEFAULT 'texto', texto TEXT NOT NULL DEFAULT '', segundos INTEGER NOT
        NULL DEFAULT 0, nome_arquivo TEXT NOT NULL DEFAULT '', tamanho INTEGER
        NOT NULL DEFAULT 0, estado TEXT NOT NULL DEFAULT '', resposta_a TEXT
        NOT NULL DEFAULT '', PRIMARY KEY (conta_id, conversa_id, id));
        INSERT INTO mensagens (conta_id, conversa_id, id, texto)
            VALUES ('w1', 'c', '1', 'velha');
    """)
    con.commit()
    con.close()
    b = Banco(caminho)
    velha = b.mensagens("w1", "c")[0]
    assert velha.texto == "velha" and velha.remetente == ""
    b.salvar_mensagens([msg(conta_id="w1", conversa_id="c", id="2",
                            remetente="555@s.whatsapp.net")])
    assert b.mensagens("w1", "c")[-1].remetente == "555@s.whatsapp.net"
    b.fechar()


def test_extrair_links():
    t = ("veja https://exemplo.com/a?b=1, e (www.site.org/x). "
         "De novo: https://exemplo.com/a?b=1! e HTTP://OUTRO.com.")
    assert m.extrair_links(t) == [
        ("https://exemplo.com/a?b=1", "https://exemplo.com/a?b=1"),
        ("https://www.site.org/x", "www.site.org/x"),
        ("HTTP://OUTRO.com", "HTTP://OUTRO.com")]
    assert m.extrair_links("sem link, só www. e texto") == []
    assert m.extrair_links("") == [] and m.extrair_links(None) == []


def test_abrir_link_so_http(monkeypatch):
    from aurora_social.interface import dialogos, navegador
    monkeypatch.setattr(navegador, "disponivel", lambda: False)
    abertos = []
    monkeypatch.setattr(dialogos.wx, "LaunchDefaultBrowser",
                        lambda u: abertos.append(u) or True, raising=False)
    assert dialogos.abrir_link("https://a.com") is True
    assert dialogos.abrir_link("file:///c:/windows/x.exe") is False
    assert dialogos.abrir_link("javascript:alert(1)") is False
    assert abertos == ["https://a.com"]


def test_abrir_link_usa_o_navegador_interno_quando_disponivel(monkeypatch):
    from aurora_social.interface import dialogos, navegador
    monkeypatch.setattr(navegador, "disponivel", lambda: True)
    abertos = []
    monkeypatch.setattr(navegador, "JanelaNavegador",
                        lambda pai, url: abertos.append(url))
    assert dialogos.abrir_link("https://a.com") == dialogos.PELO_AURORA_SOCIAL
    assert abertos == ["https://a.com"]


def test_midia_com_link_na_legenda_avisa_e_texto_nao_muda():
    foto = msg(texto="veja https://x.com/a", tipo=m.FOTO)
    assert m.tem_links(foto)
    assert "com 1 link (Tab)" in m.formatar(foto, m.ESTILO_CONTEUDO_PRIMEIRO)
    sem = msg(texto="oi", tipo=m.FOTO)
    assert not m.tem_links(sem)
    assert "com link" not in m.formatar(sem, m.ESTILO_CONTEUDO_PRIMEIRO)


def test_texto_com_links_e_botoes_de_endereco_avisam_com_tab():
    txt = msg(texto="veja https://x.com/a e https://y.com/b")
    assert [r for r, _ in m.itens_de_link(txt)] == [
        "Link: https://x.com/a", "Link: https://y.com/b"]
    assert "com 2 links (Tab)" in m.formatar(txt, m.ESTILO_CONTEUDO_PRIMEIRO)
    bot = m.guardar_extras(
        msg(texto="oferta https://x.com/a"),
        links=[("https://x.com/a", "aqui")],
        botoes=[("Site", "https://s.com"), ("Repetido", "https://x.com/a"),
                ("App", "tg://resolve?domain=x")])
    # o link escondido aparece com o texto visivel; o endereco repetido e o
    # que nao e http(s) ficam de fora
    assert m.itens_de_link(bot) == [("Link: aqui", "https://x.com/a"),
                                    ("Botão: Site", "https://s.com")]


def test_detalhes_mostram_nome_ou_telefone_nunca_o_codigo_do_recibo():
    x = msg(minha=True, texto="oi")
    recibos = [("5551988887777@s.whatsapp.net", "entregue", AGORA),
               ("99887766554433221@lid", "lida", AGORA),
               ("5551900000000@s.whatsapp.net", "lida", AGORA)]
    t = m.detalhes(x, "Grupo", recibos=recibos,
                   nomes={"5551988887777@s.whatsapp.net": "Ana Silva"})
    assert "Entregue a Ana Silva em" in t
    assert "Lida a Contato sem nome em" in t
    assert "Lida a +5551900000000 em" in t
    assert "@" not in t


def test_codigo_secreto_das_trancadas():
    from aurora_social.nucleo import codigo_secreto as cs
    dados = cs.criar("246813579024")
    assert "246813579024" not in str(dados)                  # so o resumo
    assert cs.confere("246813579024", dados)
    assert not cs.confere("2469", dados)
    assert not cs.confere("246", dados) and not cs.confere("abcd", dados)
    assert not cs.confere("246813579024", None) and not cs.confere("246813579024", {})
    assert cs.valido("1234") and cs.valido("123456789012")
    assert not cs.valido("123") and not cs.valido("1234567890123")
    assert not cs.valido("12a4") and not cs.valido("١٢٣٤")
    assert cs.criar("246813579024")["sal"] != dados["sal"]   # sal novo a cada vez
    import pytest
    with pytest.raises(ValueError):
        cs.criar("12")


def test_anuncio_de_sequencia_configuravel():
    from aurora_social.nucleo import modelos as m
    x = m.Mensagem("c", "1", "1", autor="Ana", tipo=m.VOZ, segundos=12)
    assert m.anuncio_sequencia(x, "1,5x") == (
        "Próximo áudio. Tocando mensagem de voz de Ana, 12 segundos, a 1,5x.")
    assert m.anuncio_sequencia(x, proximo=False, tipo=False, duracao=False,
                               mostrar_velocidade=False) == "De Ana."
    assert m.anuncio_sequencia(x, quem=False, duracao=False) == (
        "Próximo áudio. Tocando mensagem de voz.")
    assert m.anuncio_sequencia(x, tipo=False, quem=False, duracao=False,
                               mostrar_velocidade=False) == "Próximo áudio."
    assert m.anuncio_sequencia(x, proximo=False, tipo=False, quem=False,
                               duracao=False, mostrar_velocidade=False) == ""
    minha = m.Mensagem("c", "2", "2", minha=True, tipo=m.VOZ)
    assert m.anuncio_sequencia(minha, proximo=False) == \
        "Tocando sua mensagem de voz."


def test_privacidade_do_whatsapp_regras():
    from aurora_social.nucleo import privacidade_conta as pw
    lido = {"last": "contacts", "online": "all", "status": "none",
            "readreceipts": "all", "groupadd": "contact_blacklist"}
    assert not pw.ilegivel(lido) and pw.ilegivel(None) and pw.ilegivel({})
    assert [c.nome for c in pw.desconhecidos(lido)] == [
        "groupadd", "keeparchived"]
    last = pw.CAMPOS[0]
    assert pw.indice(last, "contacts") == 1 and pw.indice(last, "xyz") == -1
    # so entra o que mudou; posicao -1 ou ausente fica como esta
    escolhido = {"last": 2, "online": 0, "readreceipts": 1, "groupadd": -1}
    assert pw.mudancas(lido, escolhido) == [("last", "none"),
                                            ("readreceipts", "none")]
    pedidas = [("last", "none"), ("readreceipts", "none")]
    assert pw.nao_confirmadas(pedidas, dict(lido, last="none")) == \
        ["readreceipts"]
    assert pw.nao_confirmadas(pedidas, None) == ["last", "readreceipts"]
    assert pw.texto_status("contacts", 0) == "Meus contatos"
    assert pw.texto_status("blacklist", 3) == "Meus contatos, exceto 3 pessoas"
    assert pw.texto_status("whitelist", 1) == "Somente 1 pessoa"


def test_privacidade_do_telegram_regras():
    from aurora_social.nucleo import privacidade_conta as pw
    from aurora_social.provedores.telegram import valor_das_regras

    def regra(nome):
        return type(nome, (), {})()
    assert valor_das_regras([regra("PrivacyValueAllowAll")]) == "all"
    assert valor_das_regras([regra("PrivacyValueAllowContacts"),
                             regra("PrivacyValueDisallowAll")]) == "contacts"
    assert valor_das_regras([regra("PrivacyValueDisallowAll")]) == "none"
    # excecoes por pessoa: so no aplicativo, a caixa fica sem escolha
    assert valor_das_regras([regra("PrivacyValueAllowUsers"),
                             regra("PrivacyValueDisallowAll")]) is None
    assert valor_das_regras([]) is None and valor_das_regras(None) is None
    nomes = [c.nome for c in pw.campos_do("telegram")]
    assert nomes == ["last", "status", "readreceipts", "groupadd",
                     "keeparchived"]                                # sem online
    assert pw.campos_do("telegram")[0].rotulo.endswith("visto por último e online")
    # o "manter arquivadas" so existe no Telegram: no WhatsApp fica no celular
    assert [c.nome for c in pw.campos_do("whatsapp")] == [
        "last", "online", "status", "readreceipts", "groupadd"]
    assert pw.campos_do("telegram")[-1].rotulo.startswith(
        "Manter arquivadas, mesmo com mensagem nova")


def test_nova_mensagem_tipo_de_destino_e_candidatos():
    from aurora_social.nucleo import modelos as m
    from aurora_social.nucleo import nova_mensagem as nm
    assert nm.tipo_de_destino("@ana_99") == nm.USUARIO
    assert nm.tipo_de_destino("(51) 99999-8888") == nm.TELEFONE
    assert nm.tipo_de_destino("+55 51 99999 8888") == nm.TELEFONE
    assert nm.tipo_de_destino("Ana Souza") == nm.NOME
    assert nm.tipo_de_destino("@") == nm.NOME
    contatos = [("t1", "10", "Ana Souza", "+5551999998888")]
    conversas = [m.Conversa("t1", "10", "Ana Souza", tipo="privada"),
                 m.Conversa("t1", "20", "Ana Maria", tipo="privada"),
                 m.Conversa("t1", "30", "Anagrupo", tipo="grupo")]
    assert nm.candidatos("ana", contatos, conversas) == [
        ("10", "Ana Souza", "+5551999998888"),
        ("20", "Ana Maria", "")]                    # sem repetir, sem grupo
    assert nm.candidatos("maria", contatos, conversas) == [
        ("20", "Ana Maria", "")]
    assert nm.candidatos("+5551999998888", contatos, conversas) == [
        ("10", "Ana Souza", "+5551999998888")]
    assert nm.candidatos("99999 8888", contatos, conversas) == [
        ("10", "Ana Souza", "+5551999998888")]    # so os digitos contam
    assert len(nm.candidatos("", contatos, conversas)) == 2   # vazio: todos
    assert nm.rotulo("Ana", "+55") == "Ana, +55" and nm.rotulo("Ana") == "Ana"
    assert nm.candidatos("zzz", contatos, conversas) == []


# ------------------------------------------------- copiar por tipo de conteudo
def test_copiar_so_texto_tem_um_item():
    assert m.conteudos_copiaveis(msg(texto="oi")) == [
        ("texto", "Copiar texto", "oi")]


def test_copiar_foto_com_legenda_e_link_tem_um_item_por_tipo():
    foto = msg(tipo=m.FOTO, texto="veja https://x.com/a")
    assert m.conteudos_copiaveis(foto) == [
        ("texto", "Copiar legenda", "veja https://x.com/a"),
        ("midia", "Copiar foto", ""),
        ("link", "Copiar link", "https://x.com/a")]


def test_copiar_midia_sem_legenda_nem_link_so_a_midia():
    assert m.conteudos_copiaveis(msg(tipo=m.VOZ, texto="")) == [
        ("midia", "Copiar mensagem de voz", "")]
    assert [t for t, _, _ in m.conteudos_copiaveis(
        msg(tipo=m.DOCUMENTO))] == ["midia"]


def test_copiar_varios_links_diz_qual_e_qual():
    txt = msg(texto="https://a.com e https://b.com")
    itens = m.conteudos_copiaveis(txt)
    assert [t for t, _, _ in itens] == ["texto", "link", "link"]
    assert itens[1][2] == "https://a.com" and itens[2][2] == "https://b.com"
    assert itens[1][1] != itens[2][1]


def test_copiar_sem_nada_cai_no_texto_falado():
    apagada = m.atualizar_extras(msg(texto="x"), apagada=True)
    assert m.conteudos_copiaveis(apagada) == [
        ("texto", "Copiar texto", "mensagem apagada")]
    outro = msg(tipo=m.OUTRO, texto="")
    assert m.conteudos_copiaveis(outro)[0][0] == "texto"


# --------------------------------------------------- salvar a conversa (zip)
def test_salvar_conversa_grava_texto_e_midias(tmp_path):
    import zipfile
    from aurora_social.nucleo import exportar
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"JPG")
    conv = m.Conversa("t1", "10", "Ana/Silva", "whatsapp")
    msgs = [msg(id="1", texto="oi\ntudo bem", data=AGORA),
            msg(id="2", tipo=m.FOTO, texto="olha", nome_arquivo="f.jpg",
                minha=True, data=AGORA + 5),
            msg(id="3", tipo=m.VOZ, data=AGORA + 9)]
    destino = tmp_path / "saida.zip"
    n, midias = exportar.gravar_zip(
        str(destino), conv, msgs, lambda x: str(foto) if x.id == "2" else None)
    assert (n, midias) == (3, 1)
    with zipfile.ZipFile(destino) as z:
        nomes = z.namelist()
        texto = z.read("conversa.txt").decode("utf-8-sig")
    assert any(x.startswith("midias/") and x.endswith("_f.jpg")
               for x in nomes)
    assert "Ana: oi\n    tudo bem" in texto
    assert "Você: foto, legenda: olha (midias/" in texto
    assert "mensagem de voz" in texto
    assert exportar.nome_sugerido(conv) == "Conversa com Ana_Silva.zip"


def test_salvar_conversa_com_erro_nao_deixa_arquivo(tmp_path):
    import pytest
    from aurora_social.nucleo import exportar
    conv = m.Conversa("t1", "10", "Ana")
    destino = tmp_path / "x.zip"

    def quebra(x):
        raise RuntimeError("falhou")
    with pytest.raises(RuntimeError):
        exportar.gravar_zip(str(destino), conv,
                            [msg(tipo=m.FOTO)], quebra)
    assert not destino.exists()


def test_salvar_conversa_identifica_quem_enviou():
    from aurora_social.nucleo import exportar as ex
    priv = m.Conversa("t1", "10", "Ana Souza", "whatsapp", "privada")
    grupo = m.Conversa("t1", "g", "Turma", "whatsapp", "grupo")
    sem_autor = msg(autor="", remetente="5551999998888@s.whatsapp.net")
    assert m.quem_enviou(msg(minha=True), priv) == "Você"
    assert m.quem_enviou(msg(autor="Bia"), grupo) == "Bia"
    assert m.quem_enviou(sem_autor, priv) == "Ana Souza"
    assert m.quem_enviou(sem_autor, grupo, lambda x: "Carlos") == "Carlos"
    assert m.quem_enviou(sem_autor, grupo) == "+5551999998888"
    # o endereco interno (@lid) nunca vai para a lista nem para a fala
    assert m.quem_enviou(msg(autor="", remetente="101198187253781@lid"),
                         grupo) == "Participante final 3781"
    assert m.quem_enviou(msg(autor=""), grupo) == "Desconhecido"


def test_conversa_privada_mostra_o_mesmo_autor_em_todas_as_mensagens():
    priv = m.Conversa("t1", "10", "Ana Souza", "whatsapp", "privada")
    msgs = [msg(autor="Aninha"), msg(autor="+5551999998888"),
            msg(autor="Ana Souza"), msg(minha=True, autor="")]
    mudaram = m.alinhar_autores(priv, msgs)
    assert len(mudaram) == 2
    assert [x.autor for x in msgs[:3]] == ["Ana Souza"] * 3
    assert msgs[3].autor == ""                  # a minha continua sem autor
    # so o telefone (ou sem nome): nao apaga o nome de perfil da mensagem
    sem_nome = m.Conversa("t1", "10", "+5551999998888", "whatsapp", "privada")
    perfil = [msg(autor="Aninha")]
    assert m.alinhar_autores(sem_nome, perfil) == []
    assert perfil[0].autor == "Aninha"
    grupo = m.Conversa("t1", "g", "Turma", "whatsapp", "grupo")
    outro = [msg(autor="Bia")]
    assert m.alinhar_autores(grupo, outro) == [] and outro[0].autor == "Bia"


def test_sem_duplicados_junta_a_mesma_pessoa_e_mantem_quem_so_tem_o_nome():
    from aurora_social.nucleo import nova_mensagem as nm
    c = [("t1", "5551999998888@s.whatsapp.net", "Ana Souza", ""),
         ("t1", "123@lid", "Ana Souza", ""),         # mesmo nome, sem telefone
         ("t1", "5551888887777@s.whatsapp.net", "Ana Souza", ""),   # outra
         ("t1", "9@lid", "Zé", ""), ("t1", "10@lid", "ze", ""),
         ("t1", "11@s.whatsapp.net", "Bia", "+55 51 99999-8888"),  # mesmo tel
         ("t2", "5551999998888@s.whatsapp.net", "Ana Souza", "")]
    r = nm.sem_duplicados(c, lambda x: x)
    assert r == [c[0], c[2], c[3], c[6]]
    # na lista de todas as contas (janela Contatos) a pessoa vale uma vez so
    todas = nm.sem_duplicados(c, lambda x: x, entre_contas=True)
    assert todas == [c[0], c[2], c[3]]


def test_mensagem_que_o_aurora_social_entende_nao_diz_sem_suporte():
    assert m.conteudo(msg(tipo=m.OUTRO, texto="contato: Ana, +5551")) == \
        "contato: Ana, +5551"
    assert m.conteudo(msg(tipo=m.OUTRO, texto="localização")) == "localização"
    assert m.conteudo(msg(tipo=m.OUTRO, texto="tipo do WhatsApp: xyz")) == \
        "mensagem sem suporte ainda, tipo do WhatsApp: xyz"
    assert m.conteudo(msg(tipo=m.OUTRO, texto="")) == \
        "mensagem sem suporte ainda"


# ------------------------------------------------------------- encaminhar
def test_encaminhar_leva_a_descricao_da_ia_so_sem_legenda_e_se_ligado(tmp_path):
    import json
    from aurora_social.nucleo import encaminhar as enc
    arq = tmp_path / "f.jpg"
    arq.write_bytes(b"JPG")
    ia = json.dumps({"ia": {"texto": "um gato\nno sofa", "genero": "imagem"}})
    foto = msg(tipo=m.FOTO, texto="", extras=ia)
    desligado, _ = enc.preparar(foto, lambda x: str(arq))
    assert desligado.legenda_ia == ""
    ligado, _ = enc.preparar(foto, lambda x: str(arq), com_ia=True)
    assert ligado.texto == "" and ligado.legenda_ia == "Descrição: um gato no sofa"
    com_legenda, _ = enc.preparar(msg(tipo=m.FOTO, texto="praia", extras=ia),
                                  lambda x: str(arq), com_ia=True)
    assert com_legenda.texto == "praia" and com_legenda.legenda_ia == ""
    voz, _ = enc.preparar(msg(tipo=m.VOZ, extras=json.dumps(
        {"ia": {"texto": "oi", "genero": "audio"}})), lambda x: str(arq),
        com_ia=True)
    assert voz.legenda_ia == ""
    longa = json.dumps({"ia": {"texto": "a" * 3000, "genero": "imagem"}})
    f, _ = enc.preparar(msg(tipo=m.FOTO, extras=longa), lambda x: str(arq),
                        com_ia=True)
    assert len(f.legenda_ia) <= enc.LIMITE_LEGENDA_IA + 1


def test_encaminhar_prepara_texto_midia_baixada_e_explica_o_resto(tmp_path):
    from aurora_social.nucleo import encaminhar as enc
    arq = tmp_path / "f.jpg"
    arq.write_bytes(b"JPG")
    item, _ = enc.preparar(msg(texto="oi"), lambda x: None)
    assert (item.tipo, item.texto) == ("texto", "oi")
    foto = msg(tipo=m.FOTO, texto="praia")
    item, _ = enc.preparar(foto, lambda x: str(arq))
    assert (item.tipo, item.caminho, item.texto) == ("arquivo", str(arq),
                                                     "praia")
    item, motivo = enc.preparar(foto, lambda x: None)
    assert item is None and "não baixado" in motivo
    voz, _ = enc.preparar(msg(tipo=m.VOZ, texto="x"), lambda x: str(arq))
    assert voz.texto == ""                       # voz nao tem legenda
    contato, _ = enc.preparar(msg(tipo=m.OUTRO, texto="contato: Ana"),
                              lambda x: None)
    assert contato.texto == "contato: Ana"
    apagada = m.atualizar_extras(msg(texto="x"), apagada=True)
    assert enc.preparar(apagada, lambda x: None)[0] is None


def test_encaminhar_usa_o_nome_original_do_arquivo(tmp_path):
    from aurora_social.nucleo import encaminhar as enc
    doc = tmp_path / "1_relatorio.pdf"
    doc.write_bytes(b"PDF")
    item, _ = enc.preparar(
        msg(id="1", tipo=m.DOCUMENTO, nome_arquivo="relatorio.pdf"),
        lambda x: str(doc))
    assert item.nome_arquivo == "relatorio.pdf"


def test_encaminhar_destinos_so_de_contas_conectadas_sem_repetir():
    from aurora_social.nucleo import encaminhar as enc
    conversas = [m.Conversa("a", "1", "Bia"), m.Conversa("a", "2", "Ana"),
                 m.Conversa("b", "3", "Caio"),
                 m.Conversa("a", "9", "Secreta", trancada=True)]
    contatos = [("a", "1", "Bia", ""), ("a", "7", "Dora", "+55"),
                ("b", "8", "Eva", "")]
    d = enc.destinos(conversas, contatos, lambda c: c == "a")
    assert [x[2] for x in d] == ["Ana", "Bia", "Dora"]
    assert [x[2] for x in enc.filtrar(d, "bi")] == ["Bia"]
    assert len(enc.destinos(conversas, [], lambda c: True,
                            trancadas=True)) == 4


def test_texto_do_status_da_pessoa():
    agora = time.mktime((2026, 10, 19, 15, 0, 0, 0, 0, -1))
    hoje = time.mktime((2026, 10, 19, 14, 32, 0, 0, 0, -1))
    ontem = time.mktime((2026, 10, 18, 9, 5, 0, 0, 0, -1))
    antes = time.mktime((2026, 10, 12, 9, 5, 0, 0, 0, -1))
    ano_passado = time.mktime((2025, 3, 1, 9, 5, 0, 0, 0, -1))
    assert m.texto_presenca("online") == "online"
    assert m.texto_presenca("offline", hoje, agora=agora) == \
        "visto por último hoje às 14:32"
    assert m.texto_presenca("offline", ontem, agora=agora) == \
        "visto por último ontem às 09:05"
    assert m.texto_presenca("offline", antes, agora=agora) == \
        "visto por último em 12/10 às 09:05"
    assert m.texto_presenca("offline", ano_passado, agora=agora) == \
        "visto por último em 01/03/2025"
    assert m.texto_presenca("offline", aprox="recentemente") == \
        "visto por último recentemente"
    assert m.texto_presenca("offline") == ""          # escondido
    assert m.texto_presenca("digitando") == "digitando"
    assert m.texto_presenca("gravando") == "gravando áudio"
    assert m.texto_presenca("digitando", quem="Ana") == "Ana está digitando"
    assert m.texto_presenca("parou") == ""


def test_busca_de_emoji_por_nome_em_portugues():
    from aurora_social.nucleo import emojis
    assert emojis.buscar("joinha")[0].simbolo == "👍"
    assert emojis.buscar("coração vermelho")[0].simbolo == "❤️"
    assert emojis.buscar("CORACAO verm")[0].simbolo == "❤️"      # sem acento
    assert emojis.buscar("rindo")[0].simbolo == "😂" or any(
        e.simbolo == "😂" for e in emojis.buscar("rindo"))
    nomes = [e.nome for e in emojis.buscar("bolo")]
    assert "bolo de aniversário" in nomes
    assert not any("símbolo" in n for n in nomes)       # so inicio de palavra
    assert emojis.buscar("zzzzzz") == []
    assert len(emojis.buscar("", 50)) == 50
    assert not any(any("\U0001F3FB" <= c <= "\U0001F3FF" for c in e.simbolo)
                   for e in emojis.todos())              # sem tons de pele
    assert emojis.nome_de("👍") == "polegar para cima"
    assert emojis.nome_de("❤") == emojis.nome_de("❤️")   # com ou sem variacao
    assert emojis.nome_de("xyz") == "xyz"
    assert all(e in [x.simbolo for x in emojis.todos()]
               for e in emojis.RAPIDOS)


def test_textos_das_chamadas_do_whatsapp():
    from aurora_social.nucleo import chamadas as ch
    assert ch.texto_na_conversa(False, "tocando") == \
        "Chamada de voz recebida, tocando"
    assert ch.texto_na_conversa(False, "em_andamento") == \
        "Chamada de voz atendida, em andamento"
    assert ch.texto_na_conversa(True, "perdida") == "Chamada de vídeo perdida"
    assert ch.texto_na_conversa(False, "recusada") == \
        "Chamada de voz recusada"
    assert ch.texto_na_conversa(False, "atendida", 65) == \
        "Chamada de voz atendida em outro aparelho, durou 1 minuto e 5 segundos"
    assert ch.texto_na_conversa(False, "atendida") == \
        "Chamada de voz atendida em outro aparelho"
    aviso = ch.texto_do_aviso("Ana", True)
    assert aviso.startswith("Ana está te chamando por vídeo.")
    assert "atenda em outro dispositivo ou abra uma conversa" in aviso
    assert "por voz" in ch.texto_do_aviso("", False) and \
        ch.texto_do_aviso("", False).startswith("Alguém")
    assert ch.texto_do_fim("Ana", False, "perdida") == \
        "A chamada de voz de Ana terminou sem ser atendida."


def test_quem_ja_falava_mensagens_novas_continua_ouvindo_tudo(tmp_path):
    import json
    from aurora_social import config
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"falar_novas": True}), encoding="utf-8")
    cfg = config.Config(str(caminho))
    assert cfg.get("falar_novas_outras_conversas") is True
    assert cfg.get("falar_novas_fora_do_aurora_social") is True
    caminho.write_text(json.dumps({"falar_novas": True,
                                   "falar_novas_outras_conversas": False}),
                       encoding="utf-8")
    assert config.Config(str(caminho)).get(
        "falar_novas_outras_conversas") is False        # escolha respeitada
    caminho.write_text("{}", encoding="utf-8")
    novo = config.Config(str(caminho))
    assert novo.get("falar_novas_fora_do_aurora_social") is False


def test_tamanho_do_texto_da_ia_na_linha_da_mensagem():
    longa = "palavra " * 400                     # ~3200 letras
    foto = m.Mensagem("c", "v", "1", tipo=m.FOTO)
    voz = m.Mensagem("c", "v", "2", tipo=m.VOZ)
    m.atualizar_extras(foto, ia={"genero": "imagem", "texto": longa})
    m.atualizar_extras(voz, ia={"genero": "audio", "texto": longa})
    try:
        m.definir_limites_ia(0, 1000)                       # padrao
        assert "mostra tudo" not in m.trecho_da_ia(foto)    # descricao inteira
        assert longa.strip() in m.trecho_da_ia(foto)
        assert "mostra tudo" in m.trecho_da_ia(voz)
        assert len(m.trecho_da_ia(voz)) < 1100
        m.definir_limites_ia(300, 0)
        assert "mostra tudo" in m.trecho_da_ia(foto)
        assert len(m.trecho_da_ia(foto)) < 400
        assert longa.strip() in m.trecho_da_ia(voz)
    finally:
        m.definir_limites_ia(0, 1000)


def test_filtro_status_mostra_so_as_conversas_de_status():
    pessoa = m.Conversa("c", "5551@s.whatsapp.net", "Ana", "whatsapp")
    status = m.Conversa("c", "status:5551@s.whatsapp.net", "Status de Ana",
                        "whatsapp", "status", nao_lidas=2)
    assert any(t == "status" for t, _ in m.FILTROS_TIPO)
    assert m.passa_filtro(status, "status") and not m.passa_filtro(
        pessoa, "status")
    for tipo in ("todas", "nao_lidas", "pessoais", "grupos", "canais",
                 "fixadas", "silenciadas"):
        assert not m.passa_filtro(status, tipo), tipo      # fora das outras
    assert m.rotulo_conversa(status) == \
        "Status de Ana, WhatsApp, 2 não vistos"
    status.nao_lidas = 1
    assert m.rotulo_conversa(status).endswith("1 não visto")


def test_previa_de_link_na_linha_e_nos_detalhes():
    x = m.Mensagem("c", "v", "1", autor="Ana", data=1760000000,
                   texto="olha https://a.com/x")
    assert m.trecho_da_previa(x) == ""
    m.guardar_extras(x, previa=m.previa_de_link(
        "https://a.com/x", "  Título   legal ", "Uma descrição\nem duas linhas.",
        "A.com"))
    try:
        m.definir_modo_previa("completa")
        assert m.trecho_da_previa(x) == \
            "prévia do link: Título legal. Uma descrição em duas linhas"
        assert "prévia do link: Título legal" in m.formatar(
            x, m.ESTILO_AUTOR_PRIMEIRO)
        m.definir_modo_previa("titulo")
        assert m.trecho_da_previa(x) == "prévia do link: Título legal"
        m.definir_modo_previa("nenhuma")
        assert m.trecho_da_previa(x) == ""
        assert "prévia" not in m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)
        det = m.detalhes(x, "Ana")                 # nos detalhes sempre
        assert "Prévia do link: Título legal - A.com" in det
        assert "Descrição da prévia: Uma descrição em duas linhas." in det
        assert "Endereço da prévia: https://a.com/x" in det
        m.definir_modo_previa("invalido")
        assert m.MODO_PREVIA[0] == "completa"
        # a previa sobrevive a regravar os outros extras, e sem titulo nem
        # descricao nao ha previa
        m.guardar_extras(x, links=[("https://a.com/x", "https://a.com/x")])
        assert m.extras_de(x)["previa"]["titulo"] == "Título legal"
        assert m.previa_de_link("https://a.com", "", "  ") == {}
        longa = m.Mensagem("c", "v", "2", texto="x")
        m.guardar_extras(longa, previa=m.previa_de_link(
            "u", "T", "palavra " * 200))
        assert len(m.trecho_da_previa(longa)) < 440
    finally:
        m.definir_modo_previa("completa")


def test_mensagem_com_link_fala_a_previa_antes_do_texto():
    x = m.Mensagem("c", "v", "1", autor="Ana", data=1760000000,
                   texto="https://a.com/x")
    m.guardar_extras(x, previa=m.previa_de_link(
        "https://a.com/x", "Título", "Descrição", "A.com"))
    linha = m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)
    assert linha.index("prévia do link: Título") < linha.index("https://a.com/x")
    assert linha.count("prévia do link") == 1            # sem repetir no fim
    # com texto junto do link, a previa tambem vem antes do texto
    y = m.Mensagem("c", "v", "2", autor="Ana", data=1760000000,
                   texto="olha https://a.com/x que legal")
    m.guardar_extras(y, previa=m.previa_de_link("https://a.com/x", "Título"))
    linha = m.formatar(y, m.ESTILO_AUTOR_PRIMEIRO)
    assert linha.index("prévia do link: Título") < linha.index("olha")
    assert linha.count("prévia do link") == 1
    # sem previa, a linha e a de sempre
    z = m.Mensagem("c", "v", "3", autor="Ana", data=1760000000,
                   texto="olha https://a.com/x")
    assert "prévia" not in m.formatar(z, m.ESTILO_AUTOR_PRIMEIRO)


def test_conferir_o_que_vai_ser_publicado_como_status(tmp_path):
    from aurora_social.nucleo import publicar_status as ps
    foto = tmp_path / "f.jpg"
    foto.write_bytes(b"\xff\xd8\xff" + b"0" * 50)
    doc = tmp_path / "a.pdf"
    doc.write_bytes(b"%PDF-1")
    # WhatsApp: so texto, ou foto, ou os dois
    anexo, texto, erro = ps.validar("whatsapp", "  oi  ", "")
    assert (anexo, texto, erro) == (None, "oi", "")
    anexo, texto, erro = ps.validar("whatsapp", "", str(foto))
    assert anexo.tipo == "foto" and not erro
    assert "Escreva o texto" in ps.validar("whatsapp", "  ", "")[2]
    assert "foto ou vídeo" in ps.validar("whatsapp", "x", str(doc))[2]
    assert "não foi encontrado" in ps.validar("whatsapp", "x",
                                              str(tmp_path / "nao"))[2]
    assert "passa de 700" in ps.validar("whatsapp", "a" * 701, "")[2]
    # Telegram: exige foto ou video, com legenda curta
    assert "precisa de uma foto" in ps.validar("telegram", "so texto", "")[2]
    assert not ps.validar("telegram", "legenda", str(foto))[2]
    assert "passa de 200" in ps.validar("telegram", "a" * 201, str(foto))[2]
    # voz: so no WhatsApp e sem texto
    voz = tmp_path / "v.ogg"
    voz.write_bytes(b"OggS" + b"0" * 50)
    anexo, texto, erro = ps.validar("whatsapp", " ", str(voz), voz=True)
    assert anexo.tipo == "voz" and anexo.temporario and not erro
    assert "não leva texto" in ps.validar("whatsapp", "oi", str(voz), True)[2]
    assert "não aceita" in ps.validar("telegram", "", str(voz), True)[2]


# ------------------------------------------------ mensagens temporarias
def test_periodos_e_texto_das_temporarias():
    assert m.texto_periodo(0) == "desligadas"
    assert m.texto_periodo(86400) == "24 horas"
    assert m.texto_periodo(604800) == "7 dias"
    assert m.texto_periodo(7776000) == "90 dias"
    assert m.texto_periodo(2678400) == "1 mês"
    assert m.texto_periodo(3 * 86400) == "3 dias"
    assert m.texto_periodo(7200) == "2 horas"
    assert [s for s, _ in m.periodos_temporarias("whatsapp")] == [
        0, 86400, 604800, 7776000]
    assert [s for s, _ in m.periodos_temporarias("telegram")] == [
        0, 86400, 604800, 2678400]
    assert m.expira_em(1000, 604800) == 1000 + 604800
    assert m.expira_em(1000, 0) == 0.0 and m.expira_em(0, 60) == 0.0


def test_mensagem_temporaria_na_linha_e_nos_detalhes():
    x = m.Mensagem("c", "1", "1", data=AGORA, texto="oi", expira=AGORA + 3600)
    assert "(temporária)" in m.formatar(x, 1)
    texto = m.texto_temporaria(x, AGORA)
    assert texto.startswith("temporária, some ") and "às" in texto
    assert "Mensagem temporária, some" in m.detalhes(x, "Ana", AGORA)
    assert m.texto_temporaria(m.Mensagem("c", "1", "2"), AGORA) == ""
    assert "(temporária)" not in m.formatar(
        m.Mensagem("c", "1", "2", data=AGORA, texto="oi"), 1)
    vencida = m.Mensagem("c", "1", "3", data=AGORA, expira=AGORA - 5)
    assert "já passou do prazo" in m.texto_temporaria(vencida, AGORA)


# ------------------------------------------------ registro sem telefones
def test_mascarar_texto_troca_telefones_e_enderecos_pelo_fim():
    from aurora_social import config
    mt = config.mascarar_texto
    assert mt("conversa=556136863608@s.whatsapp.net remetente="
              "119975851360270@lid") == \
        "conversa=...3608@s.whatsapp.net remetente=...0270@lid"
    # grupo: o numero antes do traco e de quem o criou
    assert mt("557791063633-1577487873@g.us/3EB09A44BBE71D332F35B5 de "
              "140844996767940:58@lid") == \
        "...3633-1577487873@g.us/3EB09A44BBE71D332F35B5 de ...7940:58@lid"
    assert mt("5551999998888.0:12@s.whatsapp.net") == \
        "...8888.0:12@s.whatsapp.net"
    assert mt("conta +5551999998888 pronta") == "conta +55...8888 pronta"
    # o que nao e telefone nem endereco fica como esta
    assert mt("id 12345678901, 1234567 ms, ip 192.168.0.10, 123@newsletter, "
              "3EB0827E0A26817AE5571B") == \
        "id 12345678901, 1234567 ms, ip 192.168.0.10, 123@newsletter, " \
        "3EB0827E0A26817AE5571B"
    assert mt(5551) == "5551"


def test_formatador_do_registro_mascara_ate_a_excecao():
    import io
    import logging
    from aurora_social import config
    saida = io.StringIO()
    h = logging.StreamHandler(saida)
    h.setFormatter(config.FormatadorSemTelefones("%(levelname)s %(message)s"))
    lg = logging.getLogger("teste-mascara")
    lg.propagate = False
    lg.addHandler(h)
    try:
        try:
            raise ValueError("falhou em 5511953057252@s.whatsapp.net")
        except ValueError:
            lg.error("conversa %s e +5551999998888", "556136863608@s.whatsapp.net",
                     exc_info=True)
    finally:
        lg.removeHandler(h)
    texto = saida.getvalue()
    assert "...3608@s.whatsapp.net e +55...8888" in texto
    assert "ValueError: falhou em ...7252@s.whatsapp.net" in texto
    for numero in ("556136863608", "5511953057252", "5551999998888"):
        assert numero not in texto


def test_credenciais_embutidas_no_programa_valem_antes_das_outras(
        tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    c = config.Config()
    monkeypatch.setattr(config, "credenciais_embutidas",
                        lambda: (777, "0123456789abcdef0123456789abcdef"))
    assert config.credenciais_telegram(c, str(tmp_path / "nao.txt")) == (
        777, "0123456789abcdef0123456789abcdef")
    monkeypatch.setattr(config, "credenciais_embutidas", lambda: None)
    assert config.credenciais_telegram(c, str(tmp_path / "nao.txt")) is None


def test_modulo_de_credenciais_embutidas_e_lido(monkeypatch):
    import sys
    import types
    falso = types.ModuleType("aurora_social._credenciais")
    falso.API_ID, falso.API_HASH = 42, "0123456789abcdef0123456789abcdef"
    monkeypatch.setitem(sys.modules, "aurora_social._credenciais", falso)
    import aurora_social
    monkeypatch.setattr(aurora_social, "_credenciais", falso, raising=False)
    assert config.credenciais_embutidas() == (42, "0123456789abcdef0123456789abcdef")
    falso.API_HASH = "curto"
    assert config.credenciais_embutidas() is None


def test_tipo_nos_dados_so_diz_sem_suporte_do_que_nao_foi_reconhecido():
    def tipo(texto):
        msg = m.Mensagem("c", "g1", "1", tipo=m.OUTRO, texto=texto)
        return m.nome_do_tipo(msg)
    assert tipo("localização\ncoordenadas 1, 2") == "localização"
    assert tipo("localização em tempo real\nlink") == \
        "localização em tempo real"
    assert tipo("enquete: Q?") == "enquete"
    assert tipo("2 contatos: A, B") == "contatos"
    assert tipo("Chamada de voz perdida") == "outro conteúdo"
    assert tipo("tipo do WhatsApp: xMessage") == "mensagem sem suporte ainda"
    assert tipo("") == "mensagem sem suporte ainda"
    texto = m.Mensagem("c", "g1", "1", texto="oi")
    assert m.nome_do_tipo(texto) == "texto"
    local = m.Mensagem("c", "g1", "1", tipo=m.OUTRO, texto="localização")
    assert "Tipo: localização" in m.detalhes(local, "Grupo")


def test_acompanhamento_fala_o_movimento_e_o_fim():
    from aurora_social.nucleo import localizacao as loc
    agora = [1000.0]
    a = loc.Acompanhamento("Ana", {"lat": -30.0, "lon": -51.0, "ate": 2000.0,
                                   "quando": 1000.0}, lambda: agora[0])
    assert "Compartilhando até" in a.texto() and not a.terminou
    # perto demais: e so imprecisao, e a soma conta desde o ultimo aviso
    assert a.atualizar({"lat": -30.0001, "lon": -51.0, "ate": 2000.0}) == ""
    assert a.atualizar({"lat": -30.002, "lon": -51.0, "ate": 2000.0}) == \
        "Andou 220 metros para o sul."
    assert "Último movimento: Andou 220 metros" in a.texto()
    assert a.atualizar({"lat": -30.002, "lon": -50.98, "ate": 2000.0}) == \
        "Andou 1,9 quilômetros para o leste."
    assert a.link().endswith("q=-30.002000,-50.980000")
    agora[0] = 2001.0
    assert a.conferir_fim() == "Ana parou de compartilhar a localização."
    assert a.conferir_fim() == ""
    assert "última posição" in a.texto()


def test_acompanhamento_encerrada_pelo_telegram_guarda_a_posicao():
    from aurora_social.nucleo import localizacao as loc
    a = loc.Acompanhamento("Ana", {"lat": 1.0, "lon": 2.0})
    assert "sem prazo" in a.texto()
    assert "parou de compartilhar" in a.atualizar({"encerrada": True})
    assert a.link().endswith("q=1.000000,2.000000")


def test_limpeza_so_manda_ao_celular_o_que_apagou_aqui():
    from aurora_social.nucleo import limpeza
    sel = limpeza.Selecao(limpeza.MENSAGENS, itens=[
        ("w", "c", "1", "texto", 0, 5.0, 1, ""),
        ("w", "c", "2", "texto", 0, 6.0, 0, "r@lid"),
        ("w", "c", "local-3", "texto", 0, 7.0, 1, "")])
    sel.feitas = [("w", "c", "2"), ("w", "c", "local-3")]
    assert limpeza.para_o_celular(sel) == {
        "w": [("c", "2", False, 6.0, "r@lid")]}


def test_credenciais_recusam_telefone_e_nome():
    bom = "0123456789abcdef0123456789abcdef"
    assert config.credenciais_validas(12345, bom)
    assert config.credenciais_validas("2147483647", bom.upper())
    assert not config.credenciais_validas("554199990000", bom)
    assert not config.credenciais_validas(0, bom)
    assert not config.credenciais_validas(12345, "Fulano de Tal da Silva")
    assert not config.credenciais_validas(12345, "g" * 32)
    assert not config.credenciais_validas("abc", bom)


def test_filtro_mencoes_e_respostas_so_de_grupo_com_citacao_nao_lida():
    grupo = m.Conversa("c", "g1", "Time", "whatsapp", "grupo")
    assert any(t == "citacoes" for t, _ in m.FILTROS_TIPO)
    assert not m.passa_filtro(grupo, "citacoes")
    grupo.contar_nova()
    assert not m.passa_filtro(grupo, "citacoes")      # nao citou
    grupo.contar_nova(cita_voce=True)
    assert m.passa_filtro(grupo, "citacoes") and grupo.nao_lidas == 2
    grupo.nao_lidas = 0                               # a pessoa leu
    assert not m.passa_filtro(grupo, "citacoes")
    grupo.contar_nova()                  # a contagem antiga nao volta
    assert grupo.citacoes == 0 and not m.passa_filtro(grupo, "citacoes")
    privada = m.Conversa("c", "p1", "Ana", "whatsapp", "privada",
                         nao_lidas=1, citacoes=1)
    assert not m.passa_filtro(privada, "citacoes")


def test_citacoes_da_conversa_voltam_do_banco(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    banco = Banco(str(tmp_path / "t.db"))
    banco.salvar_conversas([m.Conversa("c", "g1", "Time", "whatsapp",
                                       "grupo", nao_lidas=3, citacoes=2)])
    assert banco.conversas("c")[0].citacoes == 2
    banco.fechar()


def test_acao_do_link_de_grupo_comunidade_ou_canal():
    from aurora_social.nucleo import grupo as ng
    assert ng.acao_do_link("https://chat.whatsapp.com/AbCdEfGhIjKl") == {
        "codigo": "AbCdEfGhIjKl"}
    assert ng.acao_do_link("whatsapp.com/channel/0029VaAbCd_Ef-Gh") == {
        "codigo": "0029VaAbCd_Ef-Gh", "modo": "canal"}
    assert ng.acao_do_link("nada a ver") is None


def test_filtro_de_conversas_com_favoritas_so_olha_a_lista_dada():
    c = m.Conversa("c", "p1", "Ana", "whatsapp", "privada")
    assert not m.passa_filtro(c, "favoritas")
    assert m.passa_filtro(c, "favoritas", com_favoritas={("c", "p1")})
    c.arquivada = True
    assert not m.passa_filtro(c, "favoritas", com_favoritas={("c", "p1")})


def test_link_so_na_previa_pode_ser_copiado():
    x = m.Mensagem("c", "v", "1", minha=True, texto="")
    m.guardar_extras(x, previa=m.previa_de_link(
        "https://chat.whatsapp.com/JULThiZpj4iFiJGHLGwVVd", "Aurora Social", "x"))
    assert m.conteudos_copiaveis(x) == [
        ("link", "Copiar link",
         "https://chat.whatsapp.com/JULThiZpj4iFiJGHLGwVVd")]


def test_estilos_da_janela_em_segundo_plano():
    from aurora_social.interface import segundo_plano as sp
    base = 0x00040100
    fora = sp.estilo_fora_do_alttab(base)
    assert fora & sp.WS_EX_TOOLWINDOW and not fora & sp.WS_EX_APPWINDOW
    assert fora & 0x100                               # o resto fica
    assert not sp.estilo_normal(fora) & sp.WS_EX_TOOLWINDOW


def test_encaminhar_destinos_inclui_grupos_da_conta_e_filtra_por_modo():
    from aurora_social.nucleo import encaminhar as enc
    conversas = [m.Conversa("a", "1", "Bia"),
                 m.Conversa("a", "g1", "Time", tipo="grupo")]
    contatos = [("a", "1", "Bia", ""), ("a", "7", "Dora", "+55")]
    grupos = [("a", "g1", "Time"), ("a", "g2", "Família"),
              ("b", "g3", "De outra conta")]
    d = enc.destinos(conversas, contatos, lambda c: c == "a", grupos=grupos)
    assert [x[2] for x in d] == ["Bia", "Dora", "Família", "Time"]
    assert [x[3] for x in d if x[2] == "Família"] == ["grupo"]
    cat = enc.categorias(conversas, contatos, grupos)
    nomes = lambda modo: [x[2] for x in enc.do_modo(d, modo, cat)]
    assert nomes("tudo") == ["Bia", "Dora", "Família", "Time"]
    assert nomes("conversas") == ["Bia", "Time"]
    assert nomes("contatos") == ["Bia", "Dora"]
    assert nomes("grupos") == ["Família", "Time"]


def test_encaminhar_meu_status_no_topo_sem_status_de_outros_e_regras():
    from aurora_social.nucleo import encaminhar as enc
    conversas = [m.Conversa("a", "1", "Bia"),
                 m.Conversa("a", "status@x", "Ana", tipo="status")]
    d = enc.destinos(conversas, [], lambda c: c in ("a", "b"),
                     contas_status=["a", "b", "c"])
    assert [(x[0], x[2]) for x in d] == [("a", "Meu status"),
                                         ("b", "Meu status"), ("a", "Bia")]
    assert [enc.eh_status(x) for x in d] == [True, True, False]
    cat = enc.categorias(conversas, [], ())
    assert [x[2] for x in enc.do_modo(d, "conversas", cat)] == [
        "Meu status", "Bia"]
    texto, foto = enc.Item("texto", "oi"), enc.Item("arquivo", "", "x", m.FOTO)
    assert enc.para_status(texto, "whatsapp") == ""
    assert "Telegram" in enc.para_status(texto, "telegram")
    assert "700" in enc.para_status(enc.Item("texto", "a" * 701), "whatsapp")
    assert enc.para_status(foto, "telegram") == ""
    voz = enc.Item("arquivo", "", "x", m.VOZ)
    assert enc.para_status(voz, "whatsapp") == ""
    assert enc.para_status(voz, "telegram") != ""
    assert enc.para_status(enc.Item("arquivo", "", "x", m.DOCUMENTO),
                           "whatsapp") != ""


def test_nova_mensagem_grupos_candidatos_com_e_sem_conversa():
    from aurora_social.nucleo import nova_mensagem as nm
    conversas = [m.Conversa("a", "g1", "Time", tipo="grupo"),
                 m.Conversa("a", "1", "Bia")]
    grupos = [("g1", "Time"), ("g2", "Família")]
    assert nm.grupos_candidatos("", conversas, grupos) == [
        ("g1", "Time", "grupo"), ("g2", "Família", "grupo")]
    assert nm.grupos_candidatos("fam", conversas, grupos) == [
        ("g2", "Família", "grupo")]
    assert nm.grupos_candidatos("", conversas, grupos,
                                so_com_conversa=True) == [
        ("g1", "Time", "grupo")]


def test_trazer_contatos_so_entram_os_que_faltam():
    from aurora_social.nucleo import trazer_contatos as tc

    class Banco:
        def __init__(self):
            self.salvos = [("a", "1", "Bia", "")]

        def contatos(self, conta_id):
            return list(self.salvos)

        def salvar_contato(self, conta_id, id_, nome, tel):
            self.salvos.append((conta_id, id_, nome, tel))

        def contatos_removidos(self, conta_id):
            return set()

    class Prov:
        def contatos_da_conta(self):
            return [("1", "Outra Bia", ""), ("2", "Caio", "+55")]

    class Quebrado:
        def contatos_da_conta(self):
            raise RuntimeError

    b = Banco()
    assert tc.salvar(b, "a", tc.ler(Prov())) == 1
    assert ("a", "2", "Caio", "+55") in b.salvos
    assert ("a", "1", "Outra Bia", "") not in b.salvos
    assert tc.ler(Quebrado()) == [] and tc.ler(None) == []


@pytest.mark.skipif(sys.platform != "win32", reason="COM do Windows")
def test_ortografia_nao_atrapalha_sair_do_alttab():
    """A ortografia configurava CoCreateInstance para o programa inteiro; depois
    dela, tirar a janela do Alt+Tab dava erro e ela continuava aparecendo."""
    from aurora_social.interface import segundo_plano
    from aurora_social.nucleo import ortografia
    ortografia.Corretor()
    assert segundo_plano._adicionar_botao(0) in (True, False)


def test_exportar_logs_compacta_e_guarda_so_o_ultimo(tmp_path):
    import zipfile
    from aurora_social.nucleo import exportar_logs as el
    logs, destino = tmp_path / "logs", tmp_path / "saida"
    logs.mkdir()
    destino.mkdir()
    (logs / "aurora_social.log").write_text("linha", encoding="utf-8")
    (logs / "falha-nativa.log").write_text("falha", encoding="utf-8")
    primeiro = el.compactar(str(logs), str(destino), agora=1000000)
    with zipfile.ZipFile(primeiro) as z:
        assert sorted(z.namelist()) == sorted(["falha-nativa.log", "aurora_social.log"])
        assert z.read("aurora_social.log") == b"linha"
    segundo = el.compactar(str(logs), str(destino), agora=2000000)
    assert primeiro != segundo
    assert [p.name for p in destino.iterdir()] == [
        __import__("os").path.basename(segundo)]
    assert el.tamanho_em_texto(1536) == "2 KB"
    assert el.tamanho_em_texto(3 * 1024 * 1024) == "3,0 MB"


def test_resumo_planeja_as_midias_sem_repetir_e_com_limite():
    from aurora_social.nucleo import resumo_midias as rm

    def genero(x):
        return x[0]

    def tem(x):
        return x[1]
    msgs = [("audio", True), ("texto", False), ("video", False),
            ("audio", False), ("imagem", False), ("figurinha", False)]
    p = rm.planejar(msgs, genero, tem, lambda g: True)
    assert p.prontas == [("audio", True)]
    assert [x[0] for x in p.processar] == ["audio", "imagem", "figurinha"]
    assert rm.contagem(p.processar, genero) == "1 áudio, 1 imagem e 1 figurinha"
    assert "Processar 3" in rm.pergunta(p, genero)
    # sem provedor de imagem, a imagem nem entra na conta
    p = rm.planejar(msgs, genero, tem, lambda g: g == "audio")
    assert [x[0] for x in p.processar] == ["audio"]
    # o limite fica com as mais novas e diz o que sobrou
    muitos = [("audio", False, i) for i in range(5)]
    p = rm.planejar(muitos, genero, tem, lambda g: True, limite=2)
    assert [x[2] for x in p.processar] == [3, 4]
    assert [x[2] for x in p.fora] == [0, 1, 2]
    assert rm.aviso_final(0, 0) == ""
    assert rm.aviso_final(1, 0) == "1 mídia ficou de fora deste resumo."
    assert rm.aviso_final(1, 2) == "3 mídias ficaram de fora deste resumo."


def test_lote_do_resumo_termina_uma_vez_e_conta_as_falhas():
    from aurora_social.nucleo import resumo_midias as rm
    andou, fim = [], []
    lote = rm.LoteDeResumo(["a", "b"], lambda f, t: andou.append((f, t)),
                           fim.append)
    lote.acabou("a", True)
    lote.acabou("a")               # repetida nao conta
    assert andou == [(1, 2)] and fim == []
    lote.acabou("b")
    assert andou[-1] == (2, 2) and fim == [1]
    cancelado = rm.LoteDeResumo(["c"], lambda f, t: andou.append("nao"),
                                fim.append)
    cancelado.cancelar()
    cancelado.acabou("c")
    assert "nao" not in andou and fim == [1]


def test_opcoes_de_contatos_exigem_telefone_e_nao_repetem():
    from aurora_social.nucleo import enviar_contatos as ec
    assert ec.opcoes([
        ("w", "1", "bia", "(51) 97777-6666"),
        ("t", "2", "Ana", "+5551999998888"),
        ("w", "3", "Ana de novo", "5551999998888"),
        ("t", "4", "Sem telefone", ""),
    ]) == [("Ana", "+5551999998888"), ("bia", "+5551977776666")]


def test_filtrar_contatos_por_nome_ou_digitos():
    from aurora_social.nucleo import enviar_contatos as ec
    itens = [("Ana", "+5551999998888"), ("Bia", "+5551977776666")]
    assert ec.filtrar(itens, " ") == itens
    assert ec.filtrar(itens, "bi") == [itens[1]]
    assert ec.filtrar(itens, "9999") == [itens[0]]


def test_vcard_protege_os_separadores_e_tira_quebras():
    from aurora_social.nucleo import enviar_contatos as ec
    cartao = ec.vcard("Ana, a\nSouza", "+5551999998888")
    assert "FN:Ana\\, a Souza\n" in cartao
    assert "waid=5551999998888:+5551999998888" in cartao


def test_como_me_chamar_troca_voce_so_na_exibicao(monkeypatch):
    from aurora_social.nucleo import lista_conversas as lc
    from aurora_social.nucleo import modelos as m
    monkeypatch.setattr(m, "_meu_nome", m.VOCE)
    x = m.Mensagem("c", "1", "9", minha=True, data=1.0, texto="oi")
    m.atualizar_extras(x, reacoes=[{"id": "eu", "quem": m.VOCE, "emoji": "👍"}])
    m.definir_meu_nome("  Juan   S ")
    assert m.meu_nome() == "Juan S"
    assert m.quem_enviou(x) == "Juan S"
    assert lc.previa_da_mensagem(x).startswith("Juan S: oi")
    assert lc.autor_da_mensagem(x, grupo=True) == "Juan S"
    assert m.resumo_reacoes(x) == "👍 de Juan S"
    assert m.minha_reacao(x) == "👍"       # o marcador guardado nao muda
    assert m.nome_a_mostrar("Ana") == "Ana"
    m.definir_meu_nome("   ")
    assert m.quem_enviou(x) == "Você"


def test_ocultar_telefone_de_remetente_sem_nome(monkeypatch):
    from aurora_social.nucleo import lista_conversas as lc
    from aurora_social.nucleo import modelos as m
    monkeypatch.setattr(m, "_ocultar_telefone", False)
    tel = m.Mensagem("c", "1", "9", data=1.0, texto="oi", autor="+55 51 99999-8888")
    ana = m.Mensagem("c", "1", "8", data=1.0, texto="oi", autor="Ana")
    assert "+55 51 99999-8888" in m.formatar(tel, m.ESTILO_AUTOR_PRIMEIRO)
    m.definir_ocultar_telefone(True)
    assert "99999" not in m.formatar(tel, m.ESTILO_AUTOR_PRIMEIRO)
    assert "oi" in m.formatar(tel, m.ESTILO_AUTOR_PRIMEIRO)
    assert not m.formatar(tel, m.ESTILO_AUTOR_PRIMEIRO).startswith((",", ":", " "))
    assert "Ana" in m.formatar(ana, m.ESTILO_AUTOR_PRIMEIRO)
    assert lc.autor_da_mensagem(tel, grupo=True) == ""
    # numero que so veio do endereco
    sem = m.Mensagem("c", "1", "7", data=1.0, texto="oi")
    assert "8888" not in m.formatar(sem, m.ESTILO_AUTOR_PRIMEIRO,
                                    quem="+5551999998888")
    assert m.nome_visivel("Participante final 1234") == "Participante final 1234"
    assert m.nome_visivel("Desconhecido") == "Desconhecido"


def test_pasta_salvar_nao_sobrescreve_e_limpa_o_nome(tmp_path):
    from aurora_social.nucleo import pasta_salvar as ps
    pasta = str(tmp_path / "nova")
    assert ps.direto(pasta, False, "a.pdf") == ""
    assert ps.direto("", True, "a.pdf") == ""
    primeiro = ps.direto(pasta, True, "a.pdf")
    assert primeiro.endswith("a.pdf")
    open(primeiro, "w").close()
    assert ps.caminho_livre(pasta, "a.pdf").endswith("a (2).pdf")
    assert ps.nome_seguro("..\\..\\mau.exe") == "_.._mau.exe"
    assert "/" not in ps.nome_seguro("a/b:c")
    assert ps.nome_seguro("con.txt") == "_con.txt"
    assert ps.nome_seguro("...") == "arquivo"


def test_fixada_agora_respeita_o_prazo():
    from aurora_social.nucleo import detalhes as det
    from aurora_social.nucleo import modelos as m
    x = m.Mensagem("c", "1", "9", data=1.0, texto="oi")
    assert not m.fixada_agora(x)
    m.atualizar_extras(x, fixada=True)
    assert m.fixada_agora(x)
    m.atualizar_extras(x, fixada_ate=100)
    assert m.fixada_agora(x, 99) and not m.fixada_agora(x, 100)
    m.atualizar_extras(x, fixada_ate=0)
    assert "(fixada)" in m.formatar(x, m.ESTILO_AUTOR_PRIMEIRO)
    assert det.fixadas([x]) == [x]


def test_silenciados_por_grupo():
    from aurora_social.nucleo import silenciados as s
    d = s.com_participante({}, "c", "g", "a@lid", "Ana", {"55@s.whatsapp.net"})
    assert s.do_grupo(d, "c", "g")["a@lid"]["nome"] == "Ana"
    assert s.formas_do_grupo(d, "c", "g") == {"a@lid", "55@s.whatsapp.net"}
    assert s.formas_do_grupo(d, "c", "outro") == set()
    assert s.sem_participante(d, "c", "g", "a@lid") == {}
    assert d != {}     # o original nao muda


def test_esperas_com_ping_nao_abrem_janela():
    """DETACHED_PROCESS anula CREATE_NO_WINDOW: o leitor de tela le a janela."""
    import pathlib
    raiz = pathlib.Path(__file__).parent.parent / "aurora_social"
    for arquivo in raiz.rglob("*.py"):
        linhas = arquivo.read_text(encoding="utf-8").splitlines()
        usos = [x for x in linhas if "DETACHED_PROCESS" in x
                and not x.strip().startswith("#")]
        assert not usos, arquivo


def test_fixada_e_arquivada_aparece_nas_fixadas():
    c = m.Conversa("t1", "1", "Ana", arquivada=True, fixada=True)
    assert m.passa_filtro(c, "fixadas") and m.passa_filtro(c, "arquivadas")
    assert not m.passa_filtro(c, "todas")
    assert not m.passa_filtro(
        m.Conversa("t1", "2", "Bia", arquivada=True), "fixadas")
    assert not m.passa_filtro(
        m.Conversa("t1", "3", "Caio", fixada=True, trancada=True), "fixadas")


def test_fixar_arquivada_tambem_desarquiva_na_conta():
    from types import SimpleNamespace
    from aurora_social.interface.janela import Janela
    feitos = []
    prov = SimpleNamespace(
        arquivar_conversa=lambda i, v: feitos.append(("arquivar", v)) or True,
        fixar_conversa=lambda i, v: feitos.append(("fixar", v)) or True)
    falhas = []

    def avisar_conta(conv, acao, texto):
        if not acao(prov):
            falhas.append(texto)
    janela = SimpleNamespace(_avisar_conta=avisar_conta)
    c = m.Conversa("t1", "1", "Ana", arquivada=True)
    assert Janela._aplicar_fixar(janela, c, True)
    assert c.fixada and not c.arquivada
    assert feitos == [("arquivar", False), ("fixar", True)] and not falhas
    # conversa fora das arquivadas e desafixar nao mexem no arquivamento
    feitos.clear()
    assert not Janela._aplicar_fixar(janela, c, False)
    assert feitos == [("fixar", False)]


def test_ordenar_destinos_alfabetica_ou_mais_recentes_com_status_na_frente():
    from aurora_social.nucleo import encaminhar as enc
    ds = [("c", "2", "Bruno", "privada"), ("c", "1", "ana", "privada"),
          ("c", "3", "Carla", "privada"), ("c", enc.STATUS_ID, "Meu status", "status")]
    datas = {"2": 50, "3": 90}
    de = lambda d: datas.get(d[1])
    assert [d[2] for d in enc.ordenar(ds, "alfabetica", de)] == [
        "Meu status", "ana", "Bruno", "Carla"]
    assert [d[2] for d in enc.ordenar(ds, "recentes", de)] == [
        "Meu status", "Carla", "Bruno", "ana"]


def test_ordenar_nova_mensagem_sem_conversa_vai_para_o_fim_em_ordem_alfabetica():
    from aurora_social.nucleo import nova_mensagem as nm
    itens = [("1", "Zeca", ""), ("2", "Ana", ""), ("3", "Bia", ""), ("4", "Caio", "")]
    datas = {"1": 10, "3": 20}
    assert [t[1] for t in nm.ordenar(itens, "alfabetica", datas.get)] == [
        "Ana", "Bia", "Caio", "Zeca"]
    assert [t[1] for t in nm.ordenar(itens, "recentes", datas.get)] == [
        "Bia", "Zeca", "Ana", "Caio"]


def test_tamanho_da_mensagem_citada_vem_da_opcao():
    from aurora_social.nucleo import modelos as mm
    msg = mm.Mensagem(id="1", conversa_id="c", conta_id="a", autor="Ana",
                      texto=("palavra " * 100).strip())
    try:
        mm.definir_limite_citacao(80)
        curto = mm.citacao(msg)
        mm.definir_limite_citacao(300)
        medio = mm.citacao(msg)
        mm.definir_limite_citacao(0)
        inteiro = mm.citacao(msg)
        mm.definir_limite_citacao(7)          # invalido: volta ao padrao
        assert mm.citacao(msg) == mm.citacao(msg, mm.LIMITE_CITACAO)
    finally:
        mm.definir_limite_citacao(mm.LIMITE_CITACAO)
    assert len(curto) <= 81 < len(medio) <= 301 < len(inteiro)
    assert inteiro == msg.texto and curto.endswith("…")
