# SPDX-License-Identifier: GPL-3.0-or-later
"""Grupo 1: versao, opcoes, paginas, tabelas novas do banco e detalhes."""
import os
import re

import aurora_social
from aurora_social import config
from aurora_social.armazenamento.banco import Banco
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import paginas

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_versao_no_formato_e_na_ultima_entrada_dos_registros():
    assert aurora_social.versao_valida(aurora_social.VERSAO)
    for ruim in ("0.1.0", "2026.13.1.0", "2026.2.30.0", "2026.1.1.70000",
                 "", "2026.1.1"):
        assert not aurora_social.versao_valida(ruim)
    assert aurora_social.versao_valida("2026.10.9.1")
    with open(os.path.join(RAIZ, "CHANGELOG.md"), encoding="utf-8") as f:
        assert re.search(r"^## %s$" % re.escape(aurora_social.VERSAO), f.read(),
                         re.M)
    with open(os.path.join(RAIZ, "aurora_social", "ajuda", "novidades.html"),
              encoding="utf-8") as f:
        titulos = re.findall(r"<h2>Versão ([\d.]+)</h2>", f.read())
    assert titulos[0] == aurora_social.VERSAO


def test_paginas_trazem_a_versao_e_o_rodape(tmp_path):
    for nome in paginas.PAGINAS:
        caminho = paginas.gerar(nome, str(tmp_path / "temp"))
        html = open(caminho, encoding="utf-8").read()
        assert "{{" not in html
        assert aurora_social.VERSAO in html and "<footer>" in html
        assert "GPL" in html and aurora_social.SITE in html
    assert paginas.gerar("../config.py", str(tmp_path)) is None
    assert paginas.gerar("guia.txt", str(tmp_path)) is None


def test_pesquisa_no_guia_acha_por_todas_as_palavras_sem_acento_nem_caixa():
    assuntos = [("Chamadas", "Atender pelo ATALHO global.\nOutra linha."),
                ("Conta do WhatsApp", "Pareie com o celular… depois use."),
                ("Segurança", "Cofre das chaves")]
    assert paginas.pesquisar(assuntos, "") == [0, 1, 2]
    assert paginas.pesquisar(assuntos, "atalho global") == [0]
    assert paginas.pesquisar(assuntos, "global atalho") == [0]
    assert paginas.pesquisar(assuntos, "seguranca") == [2]       # sem acento
    assert paginas.pesquisar(assuntos, "SEGURANÇA") == [2]
    assert paginas.pesquisar(assuntos, "whatsapp") == [1]        # no titulo
    assert paginas.pesquisar(assuntos, "atalho cofre") == []
    assert paginas.pesquisar(assuntos, "inexistente") == []


def test_primeiro_trecho_aponta_para_o_texto_original():
    texto = "Pareie… depois ATENÇÃO ao atalho"
    i, f = paginas.primeiro_trecho(texto, "atencao")
    assert texto[i:f] == "ATENÇÃO"
    i, f = paginas.primeiro_trecho(texto, "xyz atalho")
    assert texto[i:f] == "atalho"
    assert paginas.primeiro_trecho(texto, "nada") is None
    assert paginas.primeiro_trecho(texto, "") is None


def test_pesquisa_no_guia_real_acha_atender_chamada():
    assuntos = paginas.ler_assuntos()
    achados = paginas.pesquisar(assuntos, "janela da chamada")
    assert achados and all(0 <= n < len(assuntos) for n in achados)


def test_dialogo_do_guia_filtra_pela_caixa_e_leva_ao_trecho(monkeypatch):
    import wx
    from aurora_social.interface import guia
    app = wx.GetApp() if hasattr(wx, "GetApp") else None
    if hasattr(wx, "GetApp") and app is None:
        app = wx.App(False)         # o wx de verdade; o falso nao precisa
    d = guia.DialogoGuia(None)
    total = len(d.assuntos)
    assert len(d.lista.GetStrings()) == total
    d.busca.SetValue("janela da chamada")
    d._pesquisar()
    n = len(d.lista.GetStrings())
    assert 0 < n < total and "de %d" % total in d.rot_lista.GetLabel()
    achado = d._assunto_escolhido()
    texto = d.assuntos[achado][1]
    i = d.texto.GetInsertionPoint()
    assert texto[i:].lower().startswith("chamada")
    d.busca.SetValue("zzzqqq")
    d._pesquisar()
    assert d.lista.GetStrings() == [] and d.texto.GetValue() == ""
    assert "nenhum encontrado" in d.rot_lista.GetLabel()
    d.busca.SetValue("")
    d._pesquisar()
    assert len(d.lista.GetStrings()) == total and d.rot_lista.GetLabel() \
        == "Assuntos"


def test_guia_em_assuntos_com_versao_e_sem_marcas():
    assuntos = paginas.ler_assuntos()
    titulos = [t for t, _ in assuntos]
    for esperado in ("Primeiros passos", "Mudar os atalhos", "Conta do WhatsApp",
                     "Quando algo der errado", "Segurança e privacidade"):
        assert esperado in titulos
    assert len(titulos) == len(set(titulos))
    assert all(texto for _, texto in assuntos)
    tudo = "\n".join(texto for _, texto in assuntos)
    assert "{{" not in tudo and "<" not in tudo
    assert aurora_social.VERSAO in tudo and "GPL" in tudo and aurora_social.SITE in tudo
    assert "Unigram" not in tudo and "WinZapp" not in tudo
    # NVDA so para dizer com o que foi testado
    assert tudo.count("NVDA") == 1 and "testados com o NVDA" in tudo


def test_opcoes_e_busca_sem_acento():
    chaves = [o.chave for o in config.OPCOES]
    assert len(chaves) == len(set(chaves))
    assert set(chaves) <= set(config.PADROES)
    assert all(o.categoria and o.descricao for o in config.OPCOES)
    assert "falar_novas" in [
        o.chave for o in config.buscar_opcoes("leitor DE TELA")]
    assert [o.chave for o in config.buscar_opcoes("conteudo")]
    assert config.buscar_opcoes("zzz") == []


def test_temporarios_so_na_pasta_do_app(tmp_path, monkeypatch):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path))
    pasta = config.pasta_temporaria()
    assert pasta.startswith(str(tmp_path))
    open(os.path.join(pasta, "x.html"), "w").close()
    config.limpar_temporarios()
    assert not os.path.exists(pasta)


def test_banco_recibos_status_e_midias(tmp_path):
    b = Banco(str(tmp_path / "g.db"))
    b.salvar_recibos("c", "v", ["1", "2"], "ana", "lida", 100)
    b.salvar_recibos("c", "v", ["1"], "ana", "lida", 999)   # repetido
    b.salvar_recibos("c", "v", ["1"], "bia", "entregue", 50)
    assert b.recibos("c", "v", "1") == [("bia", "entregue", 50),
                                        ("ana", "lida", 100)]
    b.salvar_status("c", {"id": "s1", "autor": "Ana", "data": 5})
    b.salvar_status("c", {"id": "s2", "autor": "Bia", "data": 9})
    assert [s["id"] for s in b.status("c")] == ["s2", "s1"]
    b.registrar_midia("c", "v", "1", "foto", "x.jpg", 10, 1)
    assert b.midias("c", "v")[0][3] == "x.jpg"
    b.esquecer_midia("c", "v", "1")
    assert b.midias("c") == []
    b.registrar_midia("c", "v", "1", "foto", "x.jpg", 10, 1)
    b.apagar_conta("c")
    assert b.recibos("c", "v", "1") == [] and b.status("c") == [] and \
        b.midias("c") == []
    b.fechar()


def test_banco_antigo_ganha_as_tabelas(tmp_path):
    import sqlite3
    caminho = str(tmp_path / "v2.db")
    con = sqlite3.connect(caminho)
    con.executescript("CREATE TABLE conversas (conta_id TEXT, id TEXT);"
                      "PRAGMA user_version=2;")
    con.close()
    b = Banco(caminho)
    assert b.recibos("c", "v", "1") == []
    b.fechar()


def test_detalhes_mostram_quem_recebeu_e_leu():
    x = m.Mensagem("c", "v", "1", minha=True, data=100, texto="oi",
                   estado=m.LIDA)
    txt = m.detalhes(x, "Grupo", recibos=[("ana", "entregue", 110),
                                          ("ana", "lida", 120)],
                     nomes={"ana": "Ana"})
    assert "Entregue a Ana em" in txt and "Lida a Ana em" in txt
    assert "Texto completo:" in txt
    outra = m.Mensagem("c", "v", "2", minha=False, texto="x")
    assert "Lida a" not in m.detalhes(outra, "G", recibos=[("a", "lida", 1)])


def test_detalhes_mostram_se_a_midia_esta_baixada():
    x = m.Mensagem("c", "v", "1", tipo=m.FOTO, data=100)
    assert "Mídia: baixada" in m.detalhes(x, "G", midia="baixada")
    assert "Mídia" not in m.detalhes(x, "G")


def test_posicao_da_conversa(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    b = Banco(str(tmp_path / "p.db"))
    assert b.posicao("c", "1") is None
    b.salvar_posicao("c", "1", "m5")
    b.salvar_posicao("c", "2", "")
    assert b.posicao("c", "1") == "m5" and b.posicao("c", "2") == ""
    b.apagar_conta("c")
    assert b.posicao("c", "1") is None
    b.fechar()


def test_extras_na_mensagem_e_migracao_do_banco(tmp_path):
    import sqlite3
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    x = m.Mensagem("c", "1", "9", texto="oi")
    assert m.extras_de(x) == {"links": [], "botoes": [], "mencoes": [],
                              "acoes": [], "original": "", "editada": False,
                              "apagada": False, "apagada_pelo_autor": False,
                              "ouvida": False, "fixada": False, "fixada_ate": 0,
                              "fixada_em": 0,
                              "favorita": False, "reacoes": [], "enquete": {},
                              "citou_voce": False, "previa": {}, "ia": {},
                              "comentavel": False, "comentarios": 0,
                              "encaminhada": False}
    m.guardar_extras(x, links=[("https://a.com", "clique aqui")],
                     botoes=[("Abrir", "https://b.com")],
                     mencoes=[{"nome": "Ana", "id": "5"}])
    caminho = str(tmp_path / "v.db")
    b = Banco(caminho)
    b.salvar_mensagens([x])
    volta = b.mensagem("c", "1", "9")
    assert m.extras_de(volta)["links"] == [["https://a.com", "clique aqui"]]
    assert m.extras_de(volta)["mencoes"][0]["nome"] == "Ana"
    b.fechar()
    # banco antigo (sem a coluna extras) ganha a coluna sem perder mensagens
    con = sqlite3.connect(str(tmp_path / "velho.db"))
    con.executescript("""
        CREATE TABLE mensagens (conta_id TEXT, conversa_id TEXT, id TEXT,
            autor TEXT NOT NULL DEFAULT '', minha INTEGER NOT NULL DEFAULT 0,
            data REAL NOT NULL DEFAULT 0, tipo TEXT NOT NULL DEFAULT 'texto',
            texto TEXT NOT NULL DEFAULT '', segundos INTEGER NOT NULL
            DEFAULT 0, nome_arquivo TEXT NOT NULL DEFAULT '', tamanho INTEGER
            NOT NULL DEFAULT 0, estado TEXT NOT NULL DEFAULT '', resposta_a
            TEXT NOT NULL DEFAULT '', remetente TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (conta_id, conversa_id, id));
        INSERT INTO mensagens (conta_id, conversa_id, id, texto)
            VALUES ('c', '1', '1', 'antiga');""")
    con.commit()
    con.close()
    b2 = Banco(str(tmp_path / "velho.db"))
    assert b2.mensagem("c", "1", "1").texto == "antiga"
    assert b2.mensagem("c", "1", "1").extras == ""
    b2.fechar()


def test_banco_guarda_so_com_o_modo_de_depuracao_e_limita_a_500(tmp_path):
    from aurora_social.armazenamento.banco import Banco, MAX_DEPURACAO
    b = Banco(str(tmp_path / "t.db"))
    b.guardar_depuracao("c", "1", "a", "{}")
    assert b.depuracao_de("c", "1", "a") == ""          # desligado: nada
    b.depuracao = True
    for i in range(MAX_DEPURACAO + 20):
        b.guardar_depuracao("c", "1", str(i), '{"i": %d}' % i)
    assert b.depuracao_de("c", "1", "0") == ""          # as mais velhas saem
    assert b.depuracao_de("c", "1", str(MAX_DEPURACAO + 19)) != ""
    n = b._con.execute("SELECT COUNT(*) FROM depuracao").fetchone()[0]
    assert n == MAX_DEPURACAO
    b.limpar_depuracao()
    assert b.depuracao_de("c", "1", str(MAX_DEPURACAO + 19)) == ""
    b.fechar()


def test_texto_de_depuracao_de_mensagem_e_de_conversa():
    from aurora_social.nucleo import depuracao as d
    from aurora_social.nucleo import modelos as m
    x = m.Mensagem("c", "1", "9", texto="oi", tipo=m.OUTRO)
    m.guardar_extras(x, acoes=[{"tipo": "lista", "rotulo": "A", "id": "1"}])
    conv = m.Conversa("c", "1", "Ana", "whatsapp", "privada")
    t = d.texto_mensagem(x, conv, '{"mensagem": {}}', [("a@b", "lida", 5.0)],
                         "9.9", True)
    assert "DEPURAÇÃO DE MENSAGEM" in t and '"acoes"' in t and '"Ana"' in t
    assert '{"mensagem": {}}' in t and "lida" in t
    sem = d.texto_mensagem(x, conv, "", (), "9.9", False)
    assert "Ligue o Modo de depuração" in sem
    antes = d.texto_mensagem(x, conv, "", (), "9.9", True)
    assert "chegou antes" in antes
    c = d.texto_conversa(conv, [x], {"numero": "1@s"}, "9.9")
    assert "DEPURAÇÃO DE CONVERSA" in c and "Sem suporte ainda: 1" in c
    assert "1@s" in c and "| oi" in c


def test_detalhes_de_mensagem_de_grupo_mostram_so_o_resumo():
    x = m.Mensagem("c", "g@g.us", "1", minha=True, data=1760000000,
                   texto="oi", tipo=m.VOZ)
    recibos = [("a@s.whatsapp.net", "entregue", 110),
               ("b@s.whatsapp.net", "entregue", 111),
               ("a@s.whatsapp.net", "lida", 120),
               ("a@s.whatsapp.net", "lida", 125)]     # repetido: conta uma
    txt = m.detalhes(x, "Grupo", recibos=recibos, grupo=True)
    assert "Enviada em: " in txt
    assert "Recebida por 2 pessoas" in txt and "Aberta por 1 pessoa" in txt
    assert "Reproduzida por 0 pessoas" in txt          # voz: aparece sempre
    assert "Entregue a" not in txt                      # nada de lista longa
    texto = m.Mensagem("c", "g@g.us", "2", minha=True, data=1, texto="x")
    assert "Reproduzida" not in m.detalhes(texto, "G", recibos=[], grupo=True)
    # sem recibos de membros no servico (Telegram): so o envio
    sem = m.detalhes(x, "G", recibos=[], grupo=True, contagens=False)
    assert "Enviada em: " in sem and "Recebida por" not in sem
    por = m.pessoas_por_recibo(recibos)
    assert [q for q, _ in por["entregue"]] == ["a@s.whatsapp.net",
                                               "b@s.whatsapp.net"]
    assert m.texto_pessoas(1) == "1 pessoa" and m.texto_pessoas(3) == \
        "3 pessoas"
