

def test_nome_do_remetente_acha_o_nome_mais_recente(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "b.db"))
    for i, (aut, data) in enumerate([("+5511999", 1), ("Bia", 2), ("Bia B", 3)]):
        x = m.Mensagem("t1", "g@g.us", str(i + 1), autor=aut, data=data,
                       texto="oi")
        x.remetente = "77@lid"
        b.salvar_mensagens([x])
    assert b.nome_do_remetente("t1", {"77@lid", "x"}) == "Bia B"
    assert b.nome_do_remetente("t1", {"99@lid"}) == ""
    assert b.nome_do_remetente("t1", []) == ""


def test_agenda_de_contatos(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    b = Banco(str(tmp_path / "c.db"))
    b.salvar_contato("t1", "10", "Zé", "+5551999998888")
    b.salvar_contato("t1", "11", "ana")
    b.salvar_contato("w1", "5551@s.whatsapp.net", "Bia", "+5551")
    assert [c[2] for c in b.contatos()] == ["ana", "Bia", "Zé"]
    assert [c[2] for c in b.contatos("t1")] == ["ana", "Zé"]
    assert b.nome_de_contato("t1", "x", "10") == "Zé"   # primeiro id que existe
    b.salvar_contato("t1", "10", "José")                 # o cache acompanha
    assert b.nome_de_contato("t1", "10") == "José"
    b.remover_contato("t1", "10")
    assert b.nome_de_contato("t1", "10") == ""
    b.apagar_conta("w1")
    assert b.contatos("w1") == []


def test_contato_removido_nao_volta_ao_trazer_os_da_conta(tmp_path):
    """27/11: contatos apagados voltavam ao reabrir o Aurora Social."""
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import trazer_contatos as tc
    b = Banco(str(tmp_path / "r.db"))
    da_conta = [("1", "Ana", "+55"), ("2", "Caio", "+56")]
    assert tc.salvar(b, "w1", da_conta) == 2
    b.remover_contato("w1", "1")
    assert tc.salvar(b, "w1", da_conta) == 0      # reabrir: Ana nao volta
    assert [c[1] for c in b.contatos("w1")] == ["2"]
    b.salvar_contato("w1", "1", "Ana")             # a pessoa a adicionou de novo
    assert b.contatos_removidos("w1") == set()
    b.apagar_conta("w1")
    assert b.contatos_removidos("w1") == set()


def test_conversa_trancada_e_arquivada_vao_e_voltam_do_banco(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "t.db"))
    b.salvar_conversas([m.Conversa("w1", "1@s.whatsapp.net", "A", "whatsapp",
                                   trancada=True, arquivada=True)])
    c = b.conversas("w1")[0]
    assert c.trancada and c.arquivada


# ------------------------------------------------ mensagens temporarias
def test_prazo_da_conversa_e_da_mensagem_sao_guardados(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "t.db"))
    b.salvar_conversas([m.Conversa("c", "1", "Ana", "whatsapp",
                                   temporaria_s=604800)])
    assert b.conversas("c")[0].temporaria_s == 604800
    b.salvar_mensagens([
        m.Mensagem("c", "1", "a", data=100, expira=500),
        m.Mensagem("c", "1", "b", data=100, expira=5000),
        m.Mensagem("c", "1", "c", data=100)])
    assert b.mensagens_expiradas(1000) == [("c", "1", "a")]
    assert b.mensagens_expiradas(10 ** 6) == [("c", "1", "a"), ("c", "1", "b")]
    assert [x.expira for x in b.mensagens("c", "1")] == [500, 5000, 0]
    b.fechar()


def test_banco_antigo_ganha_as_colunas_das_temporarias(tmp_path):
    import sqlite3
    from aurora_social.armazenamento import banco as bd
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    caminho = str(tmp_path / "velho.db")
    antigo = "\n".join(l for l in bd.ESQUEMA.splitlines()
                       if "temporaria_s" not in l and "expira REAL" not in l)
    con = sqlite3.connect(caminho)
    con.executescript(antigo)
    con.execute("INSERT INTO mensagens (conta_id, conversa_id, id, data) "
                "VALUES ('c', '1', 'x', 5)")
    con.commit()
    con.close()
    b = Banco(caminho)
    assert b.mensagens("c", "1")[0].expira == 0
    b.salvar_conversas([m.Conversa("c", "1", "Ana", "telegram",
                                   temporaria_s=86400)])
    assert b.conversas("c")[0].temporaria_s == 86400
    b.fechar()


def test_mensagens_com_recibo_de_reproduzida_viram_reproduzidas_ao_abrir(
        tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    caminho = str(tmp_path / "r.db")
    b = Banco(caminho)
    b.salvar_mensagens([
        m.Mensagem("w1", "c", "V1", tipo=m.VOZ, minha=True, data=1,
                   estado=m.LIDA),
        m.Mensagem("w1", "c", "V2", tipo=m.VOZ, minha=True, data=2,
                   estado=m.LIDA)])
    b.salvar_recibos("w1", "c", ["V1"], "p", "ouvida", 5)
    b.fechar()
    b = Banco(caminho)                        # abrir de novo corrige V1
    assert b.mensagem("w1", "c", "V1").estado == m.REPRODUZIDA
    assert b.mensagem("w1", "c", "V2").estado == m.LIDA
    b.fechar()


def test_gravar_tenta_de_novo_quando_o_banco_esta_ocupado(monkeypatch):
    import sqlite3
    from aurora_social.armazenamento import banco as bd
    esperas = []
    monkeypatch.setattr(bd.time, "sleep", esperas.append)
    chamadas = []

    def gravar():
        chamadas.append(1)
        if len(chamadas) < 3:
            raise sqlite3.OperationalError("database is locked")
        return "ok"
    assert bd._com_tentativas(gravar) == "ok"
    assert len(chamadas) == 3 and esperas == [0.5, 2]


def test_gravar_desiste_e_nao_esconde_outros_erros(monkeypatch):
    import sqlite3
    import pytest
    from aurora_social.armazenamento import banco as bd
    monkeypatch.setattr(bd.time, "sleep", lambda s: None)

    def travado():
        raise sqlite3.OperationalError("database is locked")
    with pytest.raises(sqlite3.OperationalError):
        bd._com_tentativas(travado)

    chamadas = []

    def outro():
        chamadas.append(1)
        raise sqlite3.OperationalError("no such table: x")
    with pytest.raises(sqlite3.OperationalError):
        bd._com_tentativas(outro)
    assert len(chamadas) == 1


def test_regravar_a_mensagem_sem_ia_mantem_a_transcricao(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "ia.db"))
    voz = m.Mensagem("t1", "10", "5", data=1, tipo=m.VOZ)
    b.salvar_mensagens([voz])
    m.atualizar_extras(voz, ia={"genero": "audio", "texto": "olá mundo"})
    b.salvar_mensagens([voz])
    nova = m.Mensagem("t1", "10", "5", data=1, tipo=m.VOZ)   # veio do servico
    b.salvar_mensagens([nova])
    lida = b.mensagens("t1", "10")[0]
    assert m.extras_de(lida)["ia"]["texto"] == "olá mundo"
    assert m.extras_de(nova)["ia"]["texto"] == "olá mundo"
    texto = m.Mensagem("t1", "10", "6", data=2, texto="oi")
    b.salvar_mensagens([texto])
    assert m.extras_de(b.mensagens("t1", "10")[1])["ia"] == {}


def test_avisos_de_membros_so_do_grupo_so_do_tipo_e_so_dos_dias_pedidos(
        tmp_path):
    import time
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "b.db"))
    agora = time.time()
    dia = 86400
    b.salvar_mensagens([
        m.Mensagem("t1", "g1", "a1-e", data=agora - 70 * dia,
                   tipo=m.AVISO_MEMBROS, texto="Ana entrou no grupo."),
        m.Mensagem("t1", "g1", "a2-e", data=agora - 30 * dia,
                   tipo=m.AVISO_MEMBROS, texto="Bia entrou no grupo."),
        m.Mensagem("t1", "g1", "a3-s", data=agora - 1 * dia,
                   tipo=m.AVISO_MEMBROS, texto="Bia saiu do grupo."),
        m.Mensagem("t1", "g1", "5", data=agora - 1 * dia, texto="oi"),
        m.Mensagem("t1", "g2", "a4-e", data=agora - 1 * dia,
                   tipo=m.AVISO_MEMBROS, texto="Caio entrou no grupo."),
    ])
    achados = b.avisos_de_membros("t1", "g1", agora - 60 * dia)
    assert [x.texto for x in achados] == ["Bia saiu do grupo.",
                                          "Bia entrou no grupo."]
    assert b.avisos_de_membros("t1", "g3", agora - 60 * dia) == []


def test_esquecer_conversas_que_o_servico_nao_lista_mais(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "e.db"))
    b.salvar_conversas([
        m.Conversa("t1", "1", "fica", "telegram", tipo="grupo"),
        m.Conversa("t1", "1#5", "topico de quem fica", "telegram"),
        m.Conversa("t1", "2", "saiu", "telegram", tipo="grupo"),
        m.Conversa("t1", "2#7", "topico de quem saiu", "telegram"),
        m.Conversa("t1", "9", "historia", "telegram", tipo="status"),
        m.Conversa("w1", "3", "outra conta", "whatsapp")])
    assert b.esquecer_conversas_fora("t1", {"1"}) == 1
    assert sorted(c.id for c in b.conversas("t1")) == ["1", "1#5", "9"]
    assert [c.id for c in b.conversas("w1")] == ["3"]


def test_unir_conversa_passa_tudo_para_o_telefone(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "u.db"))
    lid, pn = "99@lid", "5551@s.whatsapp.net"
    b.salvar_conversas([m.Conversa("w1", lid, "Contato sem nome", "whatsapp",
                                   data=10, nao_lidas=2),
                        m.Conversa("w1", pn, "Ana", "whatsapp", data=5)])
    b.salvar_mensagens([m.Mensagem("w1", lid, "A", data=1, texto="a"),
                        m.Mensagem("w1", lid, "B", data=2, texto="velha"),
                        m.Mensagem("w1", pn, "B", data=2, texto="certa")])
    b.unir_conversa("w1", lid, pn)
    ids = {c.id: c for c in b.conversas("w1")}
    assert list(ids) == [pn] and ids[pn].nome == "Ana"
    assert ids[pn].data == 10 and ids[pn].nao_lidas == 2
    textos = {x.id: x.texto for x in b.mensagens("w1", pn, 50)}
    assert textos == {"A": "a", "B": "certa"}
    assert b.mensagens("w1", lid, 50) == []


def test_unir_conversa_sem_a_do_telefone_so_troca_o_id(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    b = Banco(str(tmp_path / "u2.db"))
    b.salvar_conversas([m.Conversa("w1", "99@lid", "Zé", "whatsapp")])
    b.salvar_mensagens([m.Mensagem("w1", "99@lid", "A", data=1, texto="a")])
    b.unir_conversa("w1", "99@lid", "5551@s.whatsapp.net")
    assert [c.id for c in b.conversas("w1")] == ["5551@s.whatsapp.net"]
    assert len(b.mensagens("w1", "5551@s.whatsapp.net", 50)) == 1


def test_resposta_do_muse_ganha_as_opcoes_pelo_texto(tmp_path):
    """Qualquer caminho de gravacao (inteira, edicao, sincronizacao) deixa as
    opcoes numeradas do Muse como acoes, e o banco antigo e refeito."""
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo.modelos import Mensagem, extras_de
    b = Banco(str(tmp_path / "t.db"))
    texto = ("Queres que eu abra um PR?\n\n1. Abre um PR\n2. Deixa o patch\n"
             "A mídia nessa mensagem pode ser visualizada no WhatsApp.")
    x = Mensagem("c", "123@bot", "m1", texto=texto)
    b.salvar_mensagens([x])
    gravada = b.mensagens("c", "123@bot")[0]
    assert [a["rotulo"] for a in extras_de(gravada)["acoes"]] == \
        ["1. Abre um PR", "2. Deixa o patch"]
    y = Mensagem("c", "123@bot", "m2", texto="sem opcoes aqui")
    b.salvar_mensagens([y])
    assert not extras_de(b.mensagens("c", "123@bot")[1])["acoes"]
