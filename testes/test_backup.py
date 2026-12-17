# SPDX-License-Identifier: GPL-3.0-or-later
"""Backup e restauracao: partes, senha, troca na proxima abertura."""
import json
import os
import sqlite3

import pyzipper
import pytest

from aurora_social import config
from aurora_social.nucleo import backup as bk


def preparar(pasta):
    os.makedirs(pasta / "sessoes")
    os.makedirs(pasta / "midias" / "w1")
    (pasta / "midias" / "w1" / "a.jpg").write_bytes(b"JPG")
    (pasta / "sessoes" / "whatsapp-1.db").write_bytes(b"nao e sqlite")
    con = sqlite3.connect(str(pasta / "aurora_social.db"))
    con.execute("CREATE TABLE midias (caminho TEXT)")
    con.execute("INSERT INTO midias VALUES (?)",
                (str(pasta / "midias" / "w1" / "a.jpg"),))
    con.commit()
    con.close()
    return {"status_no_titulo": False, "previa_links": "titulo",
            "contas": [{"id": "w1"}],
            "telegram_api_id": 7, "codigo_trancadas": "hash",
            "trancadas_exigir_codigo": True, "depuracao": True,
            "pasta_anexos": "C:\nao-leva"}


def test_so_as_opcoes_seguras_vao_no_backup():
    dados = bk.opcoes_do_backup({"status_no_titulo": False, "depuracao": True,
                                 "trancadas_exigir_codigo": False,
                                 "contas": [1], "pasta_anexos": "x"})
    assert dados["status_no_titulo"] is False
    assert "depuracao" not in dados and "trancadas_exigir_codigo" not in dados
    assert "contas" not in dados and "pasta_anexos" not in dados


def test_opcoes_validas_descarta_lixo_e_valores_fora_da_faixa():
    boas = bk.opcoes_validas({"status_no_titulo": "sim",
                              "previa_links": "titulo", "inexistente": 1,
                              "depuracao": True, "audio_velocidade": 1.5})
    assert boas == {"previa_links": "titulo", "audio_velocidade": 1.5}


def test_backup_com_senha_restaura_configuracoes_e_deixa_o_resto_em_espera(
        tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    arquivo = str(tmp_path / "b.zip")
    resumo = bk.criar(arquivo, str(origem), cfg,
                      ["configuracoes", "contas", "conversas", "midias"],
                      senha="segredo")
    assert resumo == {"configuracoes": 1, "contas": 1, "conversas": 1,
                      "midias": 1}
    assert bk.precisa_de_senha(arquivo)
    with pytest.raises(bk.ErroBackup):
        bk.ler_manifesto(arquivo)                     # sem senha
    with pytest.raises(bk.ErroBackup):
        bk.ler_manifesto(arquivo, "errada")
    assert bk.ler_manifesto(arquivo, "segredo").partes == [
        "configuracoes", "contas", "conversas", "midias"]

    destino = tmp_path / "b"
    os.makedirs(destino / "sessoes")
    (destino / "sessoes" / "velha.db").write_bytes(b"v")
    (destino / "config.json").write_text(json.dumps(
        {"contas": [], "status_no_titulo": True}), encoding="utf-8")
    opcoes, espera = bk.restaurar(arquivo, "segredo",
                                  ["configuracoes", "contas", "conversas",
                                   "midias"], str(destino))
    assert opcoes["status_no_titulo"] is False
    assert opcoes["previa_links"] == "titulo"
    assert "depuracao" not in opcoes
    assert espera == ["contas", "conversas", "midias"]
    assert bk.ha_pendente(str(destino))
    trocadas = bk.aplicar_pendente(str(destino))
    assert trocadas == ["contas", "conversas", "midias"]
    assert not bk.ha_pendente(str(destino))
    novo = json.loads((destino / "config.json").read_text(encoding="utf-8"))
    assert novo["contas"] == [{"id": "w1"}] and novo["codigo_trancadas"] == "hash"
    assert novo["status_no_titulo"] is True            # as opcoes se aplicam a parte
    assert (destino / "sessoes" / "whatsapp-1.db").exists()
    assert not (destino / "sessoes" / "velha.db").exists()
    assert (destino / "midias" / "w1" / "a.jpg").read_bytes() == b"JPG"
    antes = os.listdir(destino / bk.ANTES)
    assert len(antes) == 1
    assert (destino / bk.ANTES / antes[0] / "sessoes" / "velha.db").exists()
    con = sqlite3.connect(str(destino / "aurora_social.db"))
    caminho = con.execute("SELECT caminho FROM midias").fetchone()[0]
    con.close()
    assert caminho == str(destino / "midias" / "w1" / "a.jpg")


def test_backup_do_layout_antigo_na_pasta_personalizada(tmp_path):
    """Com a pasta personalizada e o layout antigo, o backup pega o banco
    unico, as sessoes e as midias dela, e a restauracao os devolve para a
    pasta escolhida, com os caminhos das midias acertados."""
    origem = tmp_path / "a"
    cfg = preparar(origem)
    arquivo = str(tmp_path / "b.zip")
    resumo = bk.criar(arquivo, str(tmp_path / "dados"), cfg,
                      ["contas", "conversas", "midias"],
                      pasta_contas=str(origem))
    assert resumo == {"contas": 1, "conversas": 1, "midias": 1}
    destino = tmp_path / "b"
    os.makedirs(destino)
    opcoes, espera = bk.restaurar(arquivo, "", ["contas", "conversas",
                                                "midias"], str(destino))
    assert espera == ["contas", "conversas", "midias"]
    contas = tmp_path / "contas-novas"
    trocadas = bk.aplicar_pendente(str(destino), str(contas))
    assert trocadas == ["contas", "conversas", "midias"]
    assert (contas / "sessoes" / "whatsapp-1.db").exists()
    assert (contas / "midias" / "w1" / "a.jpg").read_bytes() == b"JPG"
    con = sqlite3.connect(str(contas / "aurora_social.db"))
    caminho = con.execute("SELECT caminho FROM midias").fetchone()[0]
    con.close()
    assert caminho == str(contas / "midias" / "w1" / "a.jpg")


def test_backup_sem_senha_e_so_configuracoes(tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["configuracoes"])
    assert not bk.precisa_de_senha(arquivo)
    opcoes, espera = bk.restaurar(arquivo, "", ["configuracoes", "midias"],
                                  str(tmp_path / "b"))
    assert opcoes["previa_links"] == "titulo" and espera == []
    assert not bk.ha_pendente(str(tmp_path / "b"))


def test_arquivo_que_nao_e_backup_e_recusado(tmp_path):
    lixo = tmp_path / "x.zip"
    lixo.write_bytes(b"nao e zip")
    with pytest.raises(bk.ErroBackup):
        bk.ler_manifesto(str(lixo))
    with pytest.raises(bk.ErroBackup):
        bk.criar(str(tmp_path / "y.zip"), str(tmp_path), {}, [])


def test_backup_usa_a_copia_consistente_do_banco(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    origem = tmp_path / "a"
    os.makedirs(origem)
    banco = Banco(str(origem / "aurora_social.db"))
    banco.salvar_mensagens([m.Mensagem("t1", "1", "1", texto="oi")])
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), {}, ["conversas"],
             copiar_banco=banco.copiar_para)
    bk.restaurar(arquivo, "", ["conversas"], str(tmp_path / "b"))
    bk.aplicar_pendente(str(tmp_path / "b"))
    copia = Banco(str(tmp_path / "b" / "aurora_social.db"))
    assert [x.texto for x in copia.mensagens("t1", "1")] == ["oi"]
    copia.fechar()
    banco.fechar()


def test_backup_leva_a_ordem_dos_provedores_de_ia_mas_nunca_as_chaves():
    dados = bk.opcoes_do_backup({
        "ia_ordem": {"audio": ["groq", "openai"]},
        "ia_modelos": {"gemini": "gemini-x"}, "ia_chaves": {"x": "segredo"}})
    assert dados["ia_ordem"] == {"audio": ["groq", "openai"]}
    assert dados["ia_modelos"] == {"gemini": "gemini-x"}
    assert "ia_chaves" not in dados and "segredo" not in str(dados)
    boas = bk.opcoes_validas({
        "ia_ordem": {"audio": ["groq", "inexistente"], "tarefa-falsa": ["groq"],
                     "pdf": "nao-e-lista"},
        "ia_modelos": {"gemini": "m", "inexistente": "x", "claude": 5}})
    assert boas["ia_ordem"] == {"audio": ["groq"]}
    assert boas["ia_modelos"] == {"gemini": "m"}


def _cofre(pasta):
    from aurora_social.nucleo.ia.cofre import Cofre
    os.makedirs(str(pasta), exist_ok=True)
    return Cofre(os.path.join(str(pasta), "ia_chaves.json"))


def test_chaves_de_ia_so_vao_em_backup_com_senha(tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    _cofre(origem).guardar("groq", "chave-secreta-groq")
    _cofre(origem).guardar("gemini", "chave-gemini")
    # sem senha: ficam de fora (o zip seria legivel)
    sem = str(tmp_path / "sem.zip")
    resumo = bk.criar(sem, str(origem), cfg, ["configuracoes"])
    assert "ia_chaves" not in resumo
    with pyzipper.AESZipFile(sem) as z:
        assert bk.CHAVES_IA not in z.namelist()
    # com senha: vao, cifradas no zip
    com = str(tmp_path / "com.zip")
    resumo = bk.criar(com, str(origem), cfg, ["configuracoes"], "segredo")
    assert resumo["ia_chaves"] == 2
    with pyzipper.AESZipFile(com) as z:
        with pytest.raises(RuntimeError):
            z.read(bk.CHAVES_IA)                       # sem a senha
    assert b"chave-secreta-groq" not in open(com, "rb").read()
    # restaurar em outra pasta: as chaves voltam ao cofre
    destino = tmp_path / "b"
    extra = {}
    bk.restaurar(com, "segredo", ["configuracoes"], str(destino), extra)
    assert extra == {"ia_chaves": 2}
    cofre = _cofre(destino)
    assert cofre.obter("groq") == "chave-secreta-groq"
    assert cofre.obter("gemini") == "chave-gemini"
    # sem escolher configuracoes, as chaves nao voltam
    outro = tmp_path / "c"
    extra = {}
    bk.restaurar(com, "segredo", ["conversas"], str(outro), extra)
    assert extra == {} and not _cofre(outro).provedores_com_chave()
    # chave de provedor desconhecido ou vazia no arquivo e ignorada
    ruim = str(tmp_path / "ruim.zip")
    with pyzipper.AESZipFile(ruim, "w") as z:
        z.setpassword(b"s")
        z.setencryption(pyzipper.WZ_AES, nbits=256)
        z.writestr(bk.MANIFESTO, json.dumps(
            {"versao": "x", "data": 1, "partes": ["configuracoes"]}))
        z.writestr("configuracoes.json", json.dumps({"opcoes": {}}))
        z.writestr(bk.CHAVES_IA, json.dumps(
            {"groq": "ok", "inventado": "x", "gemini": " "}))
    extra = {}
    bk.restaurar(ruim, "s", ["configuracoes"], str(tmp_path / "d"), extra)
    assert extra == {"ia_chaves": 1}


def test_backup_e_restauracao_informam_o_avanco(tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    for i in range(5):
        (origem / "midias" / "w1" / ("f%d.jpg" % i)).write_bytes(b"x" * 10)
    arquivo = str(tmp_path / "b.zip")
    vistos = []
    bk.criar(arquivo, str(origem), cfg,
             ["configuracoes", "contas", "conversas", "midias"], "senha",
             progresso=lambda pct, texto="": vistos.append((pct, texto)))
    pcts = [p for p, _ in vistos]
    assert pcts == sorted(pcts) and pcts[-1] == 100
    assert all(0 <= p <= 100 for p in pcts) and len(set(pcts)) > 3
    assert "Copiando as mídias" in {t for _, t in vistos}
    # restaurar tambem informa
    vistos.clear()
    bk.restaurar(arquivo, "senha", ["contas", "conversas", "midias"],
                 str(tmp_path / "c"),
                 progresso=lambda pct, texto="": vistos.append(pct))
    assert vistos == sorted(vistos) and vistos[-1] >= 90


def test_backup_leva_os_atalhos_personalizados():
    mapa = {"responder": "Alt+R", "anexar": "", "enviar_msg": "Ctrl+Enter"}
    levadas = bk.opcoes_do_backup({"atalhos": mapa})
    assert levadas["atalhos"] == mapa
    assert bk.opcoes_do_backup({})["atalhos"] == {}      # sem nada: vazio
    assert bk.opcoes_validas({"atalhos": mapa})["atalhos"] == mapa


def test_atalhos_do_backup_so_voltam_validos_e_sem_repeticao():
    lidos = {"a": "ctrl+shift+e",       # volta na forma canonica
             "b": "Ctrl+Shift+E",       # repete a combinacao de "a"
             "c": "Enter",              # nao pode ser atalho
             "d": "banana",             # nao e combinacao
             "e": 5,                    # nao e texto
             "f": "",                   # sem atalho de proposito
             3: "Ctrl+1"}               # funcao que nao e texto
    assert bk.opcoes_validas({"atalhos": lidos})["atalhos"] == {
        "a": "Ctrl+Shift+E", "f": ""}
    assert "atalhos" not in bk.opcoes_validas({"atalhos": "lixo"})


def test_abrir_com_o_windows_nunca_vem_do_backup():
    assert "iniciar_com_windows" not in bk.opcoes_do_backup({})
    assert "iniciar_com_windows" not in bk.opcoes_validas(
        {"iniciar_com_windows": True})


def test_ida_e_volta_do_backup_leva_o_mapa_de_atalhos(tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    cfg["atalhos"] = {"responder": "Alt+R", "anexar": ""}
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["atalhos"])
    destino = tmp_path / "b"
    os.makedirs(destino)
    opcoes, espera = bk.restaurar(arquivo, "", ["atalhos"], str(destino))
    assert opcoes["atalhos"] == {"responder": "Alt+R", "anexar": ""}


def _com_sons(tmp_path):
    origem = tmp_path / "a"
    cfg = preparar(origem)
    cfg.update({"atalhos": {"responder": "Alt+R"},
                "pacote_de_sons": "p:Meu", "sons_desativados": {
                    "p:Meu": ["erro"]}, "sons_sem_cortar": True,
                "mostrar_atalhos": False})
    os.makedirs(origem / "sons" / "pacotes" / "Meu")
    (origem / "sons" / "pacotes" / "Meu" / "nova.ogg").write_bytes(b"OGG")
    return origem, cfg


def test_cada_parte_de_configuracao_vai_e_volta_sozinha(tmp_path):
    origem, cfg = _com_sons(tmp_path)
    esperado = {
        "atalhos": {"atalhos", "mostrar_atalhos"},
        "sons": {"pacote_de_sons", "sons_desativados", "sons_de_conversa",
                 "sons_sem_cortar", "volume_dos_sons"}}
    for parte, chaves in esperado.items():
        arquivo = str(tmp_path / (parte + ".zip"))
        resumo = bk.criar(arquivo, str(origem), cfg, [parte])
        assert set(resumo) == {parte}
        assert bk.ler_manifesto(arquivo).partes == [parte]
        destino = tmp_path / ("d-" + parte)
        os.makedirs(destino)
        opcoes, espera = bk.restaurar(arquivo, "", [parte], str(destino))
        assert set(opcoes) == chaves and espera == []
        tem_sons = (destino / "sons" / "pacotes" / "Meu" / "nova.ogg"
                    ).exists()
        assert tem_sons == (parte == "sons")


def test_configuracoes_nao_leva_atalhos_nem_sons(tmp_path):
    origem, cfg = _com_sons(tmp_path)
    arquivo = str(tmp_path / "c.zip")
    bk.criar(arquivo, str(origem), cfg, ["configuracoes"])
    destino = tmp_path / "d"
    os.makedirs(destino)
    opcoes, _ = bk.restaurar(arquivo, "", ["configuracoes"], str(destino))
    assert "previa_links" in opcoes
    assert not {"atalhos", "mostrar_atalhos", "pacote_de_sons",
                "sons_desativados"} & set(opcoes)
    assert not (destino / "sons").exists()


def test_conversas_de_conta_que_nao_existe_sao_percebidas(tmp_path):
    pasta = tmp_path / "ç dados"
    assert not bk.conversas_sem_conta(str(pasta), ["w1"])
    espera = pasta / bk.ESPERA
    espera.mkdir(parents=True)
    con = sqlite3.connect(str(espera / "aurora_social.db"))
    con.execute("CREATE TABLE conversas (conta_id TEXT)")
    con.execute("INSERT INTO conversas VALUES ('w1')")
    con.commit()
    con.close()
    assert not bk.conversas_sem_conta(str(pasta), ["w1"])
    assert bk.conversas_sem_conta(str(pasta), [])
    assert bk.conversas_sem_conta(str(pasta), ["w2"])


def test_restaurar_so_atalhos_de_um_backup_com_tudo(tmp_path):
    origem, cfg = _com_sons(tmp_path)
    arquivo = str(tmp_path / "t.zip")
    bk.criar(arquivo, str(origem), cfg, ["configuracoes", "atalhos", "sons"])
    destino = tmp_path / "d"
    os.makedirs(destino)
    opcoes, _ = bk.restaurar(arquivo, "", ["atalhos"], str(destino))
    assert set(opcoes) == {"atalhos", "mostrar_atalhos"}
    assert not (destino / "sons").exists()


def test_backup_antigo_restaura_atalhos_e_sons_com_as_configuracoes(tmp_path):
    """Antes da 28.0 as tres eram uma parte so ("configuracoes")."""
    origem, cfg = _com_sons(tmp_path)
    arquivo = str(tmp_path / "novo.zip")
    bk.criar(arquivo, str(origem), cfg, ["configuracoes", "atalhos", "sons"])
    antigo = str(tmp_path / "antigo.zip")
    with pyzipper.AESZipFile(arquivo) as de, pyzipper.AESZipFile(
            antigo, "w") as para:
        for nome in de.namelist():
            dados = de.read(nome)
            if nome == bk.MANIFESTO:
                m = json.loads(dados)
                m.pop("formato")
                m["partes"] = ["configuracoes"]
                dados = json.dumps(m).encode()
            para.writestr(nome, dados)
    assert bk.ler_manifesto(antigo).formato == 1
    destino = tmp_path / "d"
    os.makedirs(destino)
    opcoes, _ = bk.restaurar(antigo, "", ["configuracoes"], str(destino))
    assert {"atalhos", "pacote_de_sons", "previa_links"} <= set(opcoes)
    assert (destino / "sons" / "pacotes" / "Meu" / "nova.ogg").exists()


def test_formato_novo_um_banco_por_conta(tmp_path, monkeypatch):
    """No formato novo, cada conta leva o banco, as sessoes e as midias
    dela, e o restore distribui nas pastas das contas."""
    monkeypatch.setattr(config, "contas_separadas", lambda: True)
    dados = tmp_path / "dados"
    pasta = dados / "contas" / "w1"
    os.makedirs(pasta / "sessoes")
    os.makedirs(pasta / "midias" / "abc")
    (pasta / "sessoes" / "w1.db").write_bytes(b"sessao")
    (pasta / "midias" / "abc" / "a.jpg").write_bytes(b"JPG")
    con = sqlite3.connect(str(pasta / "conversas.db"))
    con.execute("CREATE TABLE conversas (conta_id TEXT, id TEXT, nome TEXT)")
    con.execute("INSERT INTO conversas VALUES ('w1', 'c1', 'A')")
    con.execute("CREATE TABLE midias (caminho TEXT)")
    con.execute("INSERT INTO midias VALUES (?)",
                (str(pasta / "midias" / "abc" / "a.jpg"),))
    con.commit()
    con.close()
    cfg = {"contas": [{"id": "w1"}]}
    arquivo = str(tmp_path / "b.zip")
    resumo = bk.criar(arquivo, str(dados), cfg,
                      ["contas", "conversas", "midias"])
    assert resumo["conversas"] == 1
    assert resumo["contas"] == 1 and resumo["midias"] == 1
    assert bk.ler_manifesto(arquivo).pasta_por_conta
    with pyzipper.AESZipFile(arquivo) as z:
        nomes = z.namelist()
    assert "contas/w1/conversas.db" in nomes
    assert "sessoes/w1.db" in nomes
    assert "midias/w1/abc/a.jpg" in nomes
    # restaurar numa pasta de dados nova
    dados2 = tmp_path / "outros"
    os.makedirs(dados2)
    _, espera = bk.restaurar(arquivo, "",
                             ["contas", "conversas", "midias"], str(dados2))
    assert espera == ["contas", "conversas", "midias"]
    # as conversas em espera sao da conta do backup
    assert bk.conversas_sem_conta(str(dados2), ["w1"]) is False
    assert bk.conversas_sem_conta(str(dados2), ["w2"]) is True
    trocadas = bk.aplicar_pendente(str(dados2))
    assert sorted(trocadas) == ["contas", "conversas", "midias"]
    nova = dados2 / "contas" / "w1"
    assert (nova / "conversas.db").is_file()
    assert (nova / "sessoes" / "w1.db").is_file()
    assert (nova / "midias" / "abc" / "a.jpg").is_file()
    con = sqlite3.connect(str(nova / "conversas.db"))
    caminho = con.execute("SELECT caminho FROM midias").fetchone()[0]
    con.close()
    assert caminho.startswith(str(nova))
    assert not os.path.isdir(dados2 / "restauracao")


def test_formato_antigo_sem_separacao(tmp_path, monkeypatch):
    """Com a separacao de pastas desmarcada, o backup sai no formato
    antigo (tudo na raiz), mesmo havendo pastas de conta sobrando."""
    from aurora_social import config
    dados = tmp_path / "dados"
    pasta = dados / "contas" / "w1"
    os.makedirs(pasta)
    (pasta / "conversas.db").write_bytes(b"banco")
    os.makedirs(dados / "sessoes")
    (dados / "sessoes" / "w1.session").write_bytes(b"s")
    # a parte conversas copia o banco unico de verdade
    from aurora_social.armazenamento.banco import Banco
    Banco(str(dados / "aurora_social.db")).fechar()

    class CfgFalso:
        def get(self, chave):
            return {"contas_em_pastas": False}.get(chave)

        def contas(self):
            return [{"id": "w1"}]

    monkeypatch.setattr(config, "_cfg_de_contas", CfgFalso())
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(dados), {"contas": [{"id": "w1"}]},
             ["contas", "conversas", "midias"])
    assert not bk.ler_manifesto(arquivo).pasta_por_conta
    with pyzipper.AESZipFile(arquivo) as z:
        nomes = z.namelist()
    assert not any(n.startswith("contas/") for n in nomes)
    assert "sessoes/w1.session" in nomes


def _dados_de_duas_contas(pasta):
    from aurora_social.armazenamento.banco import Banco
    from aurora_social.nucleo import modelos as m
    os.makedirs(pasta / "sessoes")
    for conta in ("t1", "t2"):
        (pasta / "sessoes" / (conta + ".session")).write_bytes(
            conta.encode())
        os.makedirs(pasta / "midias" / conta / "x")
        (pasta / "midias" / conta / "x" / "a.jpg").write_bytes(
            ("JPG" + conta).encode())
    b = Banco(str(pasta / "aurora_social.db"))
    b.salvar_mensagens([m.Mensagem("t1", "1", "1", texto="de t1", data=1),
                        m.Mensagem("t2", "1", "1", texto="de t2", data=1)])
    b.fechar()
    cfg = {"contas": [{"id": "t1", "servico": "telegram", "nome": "Um"},
                      {"id": "t2", "servico": "telegram", "nome": "Dois"}]}
    (pasta / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return cfg


def test_backup_de_so_uma_conta_leva_so_os_dados_dela(tmp_path):
    origem = tmp_path / "a"
    cfg = _dados_de_duas_contas(origem)
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["contas", "conversas", "midias"],
             contas=["t1"])
    with pyzipper.AESZipFile(arquivo) as z:
        nomes = set(z.namelist())
        lido = json.loads(z.read("contas.json").decode("utf-8"))
        z.extract("aurora_social.db", str(tmp_path / "x"))
    assert "sessoes/t1.session" in nomes and "sessoes/t2.session" not in nomes
    assert "midias/t1/x/a.jpg" in nomes
    assert not any(n.startswith("midias/t2/") for n in nomes)
    assert [d["id"] for d in lido["contas"]] == ["t1"]
    con = sqlite3.connect(str(tmp_path / "x" / "aurora_social.db"))
    assert {c for c, in con.execute(
        "SELECT DISTINCT conta_id FROM mensagens")} == {"t1"}
    con.close()
    manifesto = bk.ler_manifesto(arquivo)
    assert manifesto.contas == ["t1"]
    assert bk.contas_do_backup(arquivo) == [("t1", "Um")]
    with pytest.raises(bk.ErroBackup):
        bk.criar(str(tmp_path / "vazio.zip"), str(origem), cfg,
                 ["conversas"], contas=[])


def test_restaurar_uma_conta_nao_mexe_nas_outras(tmp_path):
    from aurora_social.armazenamento.banco import Banco
    origem = tmp_path / "a"
    cfg = _dados_de_duas_contas(origem)
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["contas", "conversas", "midias"],
             contas=["t1"])
    # depois do backup: t1 perde tudo e t2 muda
    os.remove(origem / "sessoes" / "t1.session")
    (origem / "midias" / "t1" / "x" / "a.jpg").write_bytes(b"estragada")
    b = Banco(str(origem / "aurora_social.db"))
    b.apagar_conta("t1")
    b.fechar()
    (origem / "sessoes" / "t2.session").write_bytes(b"t2 novo")
    opcoes, espera = bk.restaurar(arquivo, "", ["contas", "conversas",
                                                "midias"], str(origem))
    assert sorted(espera) == ["contas", "conversas", "midias"]
    assert bk.aplicar_pendente(str(origem))
    assert (origem / "sessoes" / "t1.session").read_bytes() == b"t1"
    assert (origem / "sessoes" / "t2.session").read_bytes() == b"t2 novo"
    assert (origem / "midias" / "t1" / "x" / "a.jpg").read_bytes() == \
        b"JPGt1"
    assert (origem / "midias" / "t2" / "x" / "a.jpg").read_bytes() == \
        b"JPGt2"
    b = Banco(str(origem / "aurora_social.db"))
    assert [x.texto for x in b.mensagens("t1", "1")] == ["de t1"]
    assert [x.texto for x in b.mensagens("t2", "1")] == ["de t2"]
    b.fechar()
    config_json = json.loads((origem / "config.json").read_text(
        encoding="utf-8"))
    assert sorted(d["id"] for d in config_json["contas"]) == ["t1", "t2"]


def test_restaurar_so_algumas_contas_de_um_backup_completo(tmp_path):
    origem = tmp_path / "a"
    cfg = _dados_de_duas_contas(origem)
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["contas", "midias"])   # todas
    assert bk.ler_manifesto(arquivo).contas is None
    assert sorted(i for i, _ in bk.contas_do_backup(arquivo)) == ["t1", "t2"]
    os.remove(origem / "sessoes" / "t1.session")
    (origem / "sessoes" / "t2.session").write_bytes(b"t2 novo")
    bk.restaurar(arquivo, "", ["contas"], str(origem), contas=["t1"])
    assert bk.aplicar_pendente(str(origem)) == ["contas"]
    assert (origem / "sessoes" / "t1.session").read_bytes() == b"t1"
    assert (origem / "sessoes" / "t2.session").read_bytes() == b"t2 novo"


def test_backup_parcial_recusa_banco_unico_com_a_separacao_ligada(tmp_path):
    origem = tmp_path / "a"
    cfg = _dados_de_duas_contas(origem)
    arquivo = str(tmp_path / "b.zip")
    bk.criar(arquivo, str(origem), cfg, ["conversas"], contas=["t1"])
    (origem / "config.json").write_text(
        json.dumps({"contas_em_pastas": True}), encoding="utf-8")
    with pytest.raises(bk.ErroBackup):
        bk.restaurar(arquivo, "", ["conversas"], str(origem))


def test_filtros_personalizados_vao_e_voltam_no_backup():
    valor = {"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": ["whatsapp"],
         "tipos": ["grupos", "trancadas"]}]}
    levadas = bk.opcoes_do_backup({"filtros_personalizados": valor})
    assert levadas["filtros_personalizados"] == valor
    voltou = bk.opcoes_validas({"filtros_personalizados": valor})
    assert voltou["filtros_personalizados"] == {"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": ["whatsapp"],
         "tipos": ["grupos"]}]}                       # sem trancadas
    assert "filtros_personalizados" not in bk.opcoes_validas(
        {"filtros_personalizados": "lixo"})


def test_filtros_personalizados_sao_uma_parte_do_backup(tmp_path):
    valor = {"ativo": True, "lista": [
        {"id": "a", "nome": "Grupos", "contas": [], "tipos": ["grupos"]}]}
    origem = tmp_path / "a"
    os.makedirs(origem)
    arquivo = str(tmp_path / "b.zip")
    resumo = bk.criar(arquivo, str(origem), {"filtros_personalizados": valor,
                                             "status_no_titulo": False},
                      ["filtros"])
    assert resumo == {"filtros": 1}
    assert bk.ler_manifesto(arquivo).partes == ["filtros"]
    with pyzipper.AESZipFile(arquivo) as z:
        lido = json.loads(z.read("configuracoes.json").decode("utf-8"))
    assert list(lido["opcoes"]) == ["filtros_personalizados"]   # so ela
    opcoes, espera = bk.restaurar(arquivo, "", ["filtros"], str(origem))
    assert opcoes == {"filtros_personalizados": valor} and espera == []
    assert "filtros" in bk.NOMES_PARTES
