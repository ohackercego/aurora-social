# -*- coding: utf-8 -*-
"""Testes do migrador de dados da versao anterior (a pasta %APPDATA% do app antigo)."""
import os

import pytest

from aurora_social.nucleo import instalacao


@pytest.fixture
def appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _pasta_do_app_antigo(appdata):
    """O %APPDATA% da versao anterior: o nome que o migrador procura."""
    return appdata / instalacao.NOME_DO_APP_ANTIGO


def _dados_antigos(appdata, com_uso=True):
    antigo = appdata / instalacao.NOME_DO_APP_ANTIGO
    antigo.mkdir()
    (antigo / "telezapp.db").write_bytes(b"db antigo")
    (antigo / "config.json").write_text('{"pacote_de_som": "telezapp"}',
                                        encoding="utf-8")
    (antigo / "sessoes").mkdir()
    if com_uso:
        (antigo / "sessoes" / "signal-signal-abc.db3").write_bytes(b"sessao")
    return antigo


def test_migra_pasta_banco_e_ids(appdata):
    _dados_antigos(appdata)
    fez, motivo = instalacao.migrar_dados_legado()
    assert fez and motivo == ""
    novo = appdata / "Aurora Social"
    assert novo.is_dir()
    assert (novo / "aurora_social.db").read_bytes() == b"db antigo"
    assert not (novo / "telezapp.db").exists()
    cfg = (novo / "config.json").read_text(encoding="utf-8")
    assert "aurora_social" in cfg and "telezapp" not in cfg
    assert (novo / "sessoes" / "signal-signal-abc.db3").read_bytes() == b"sessao"
    assert not _pasta_do_app_antigo(appdata).exists()


def test_nao_mexe_quando_a_nova_ja_tem_uso(appdata):
    _dados_antigos(appdata)
    novo = appdata / "Aurora Social"
    novo.mkdir()
    (novo / "aurora_social.db").write_bytes(b"db do aurora social")
    fez, motivo = instalacao.migrar_dados_legado()
    assert not fez and motivo == ""
    assert (novo / "aurora_social.db").read_bytes() == b"db do aurora social"
    assert (_pasta_do_app_antigo(appdata) / "telezapp.db").exists()


def test_traz_conteudo_se_a_nova_so_tem_logs(appdata):
    _dados_antigos(appdata)
    novo = appdata / "Aurora Social"
    (novo / "logs").mkdir(parents=True)
    (novo / "logs" / "aurora_social.log").write_text("abertura",
                                                     encoding="utf-8")
    fez, motivo = instalacao.migrar_dados_legado()
    assert fez and motivo == ""
    assert (novo / "aurora_social.db").read_bytes() == b"db antigo"
    assert (novo / "logs" / "aurora_social.log").read_text(
        encoding="utf-8") == "abertura"


def test_sem_dados_antigos_nao_faz_nada(appdata):
    fez, motivo = instalacao.migrar_dados_legado()
    assert not fez and motivo == ""
    assert not (appdata / "Aurora Social").exists()
