# SPDX-License-Identifier: GPL-3.0-or-later
"""O que o navegador interno lembra de cada site (nucleo/sites_navegador.py)."""
import json

from aurora_social.nucleo import sites_navegador as s


def _sites(tmp_path):
    return s.SitesDoNavegador(str(tmp_path / "sites.json"))


def test_dominio_e_host():
    assert s.host_do_site("https://www.exemplo.com/a") == "exemplo.com"
    assert s.host_do_site("ftp://exemplo.com") == ""
    assert s.dominio_do_site("https://trip.uber.com/x6uGg6") == "uber.com"
    assert s.dominio_do_site("https://m.uber.com/") == "uber.com"
    assert s.dominio_do_site("https://loja.exemplo.com.br/p") == "exemplo.com.br"
    assert s.dominio_do_site("http://127.0.0.1:8000/") == "127.0.0.1"


def test_exibicao_vale_para_o_dominio_todo(tmp_path):
    st = _sites(tmp_path)
    assert st.exibicao("https://trip.uber.com/x") == ""
    st.definir_exibicao("https://trip.uber.com/x", s.CELULAR)
    assert st.exibicao("https://m.uber.com/") == s.CELULAR
    assert st.exibicao("https://outro.com/") == ""
    st.definir_exibicao("https://m.uber.com/", "")
    assert st.exibicao("https://trip.uber.com/x") == ""


def test_campos_por_pagina_e_cifrados(tmp_path):
    st = _sites(tmp_path)
    st.guardar_campos("https://a.com/conf", {"c:aviso:1": "1", "t:nome": "Maria"})
    st.guardar_campos("https://a.com/conf", {"t:nome": "Ana"})
    assert st.campos("https://a.com/conf?x=1") == {"c:aviso:1": "1", "t:nome": "Ana"}
    assert st.campos("https://a.com/outra") == {}
    assert st.campos("https://b.com/conf") == {}
    bruto = (tmp_path / "sites.json").read_text(encoding="utf-8")
    assert "Ana" not in bruto and "Maria" not in bruto


def test_senha_cifrada_e_por_endereco_exato(tmp_path):
    st = _sites(tmp_path)
    assert st.senha_guardada("https://a.com/login") is None
    st.guardar_senha("https://a.com/login", "eu@x.com", "segredo123")
    assert st.senha_guardada("https://www.a.com/outra") == ("eu@x.com", "segredo123")
    assert st.senha_guardada("https://sub.a.com/") is None
    assert st.mesma_senha("https://a.com/", "eu@x.com", "segredo123")
    assert not st.mesma_senha("https://a.com/", "eu@x.com", "outra")
    bruto = (tmp_path / "sites.json").read_text(encoding="utf-8")
    assert "segredo123" not in bruto and "eu@x.com" not in bruto
    st.guardar_senha("https://a.com/", "eu@x.com", "nova")
    assert st.senha_guardada("https://a.com/") == ("eu@x.com", "nova")
    assert len(json.loads(bruto)["senhas"]["a.com"]) == 1


def test_nunca_guardar_e_esquecer(tmp_path):
    st = _sites(tmp_path)
    st.nunca_guardar("https://a.com/")
    assert st.nunca_guarda("https://a.com/x")
    st.guardar_senha("https://a.com/", "u", "p")   # guardar de novo desfaz o "nunca"
    assert not st.nunca_guarda("https://a.com/")
    st.guardar_campos("https://a.com/", {"t:x": "1"})
    st.definir_exibicao("https://a.com/", s.CELULAR)
    st.esquecer_site("https://a.com/")
    assert st.senha_guardada("https://a.com/") is None
    assert st.campos("https://a.com/") == {}
    assert st.exibicao("https://a.com/") == ""


# ------------------------------------------------- frase-senha (portatil)
def _outro_computador(monkeypatch):
    """O DPAPI de la nao abre o que foi cifrado aqui."""
    s._CHAVES_ABERTAS.clear()
    original = s._dpapi
    monkeypatch.setattr(
        s, "_dpapi", lambda d, cifrar: original(d, True) if cifrar else None)


def test_frase_curta_nao_serve(tmp_path):
    import pytest
    st = _sites(tmp_path)
    assert s.frase_valida("curta")
    with pytest.raises(ValueError):
        st.ativar_portatil("curta")
    assert not st.portatil_ligado()


def test_dados_antigos_e_novos_viajam_com_a_frase(tmp_path, monkeypatch):
    s._CHAVES_ABERTAS.clear()
    st = _sites(tmp_path)
    st.guardar_senha("https://facebook.com/login", "ana@x.com", "segredo1")
    st.guardar_campos("https://a.com/conf", {"t:nome": "Maria"})
    assert st.ativar_portatil("minha frase longa") == (3, 0)
    assert (tmp_path / "sites.json.antes-da-frase").exists()
    st.guardar_senha("https://b.com/", "bia", "segredo2")
    bruto = (tmp_path / "sites.json").read_text(encoding="utf-8")
    for segredo in ("segredo1", "segredo2", "Maria", "ana@x.com"):
        assert segredo not in bruto
    # neste computador a chave do DPAPI abre sozinha, sem pedir a frase
    s._CHAVES_ABERTAS.clear()
    aqui = _sites(tmp_path)
    assert not aqui.bloqueado()
    assert aqui.senha_guardada("https://facebook.com/") == ("ana@x.com",
                                                            "segredo1")
    # em outro computador, fechado ate a frase certa
    _outro_computador(monkeypatch)
    la = _sites(tmp_path)
    assert la.bloqueado()
    assert la.senha_guardada("https://facebook.com/") is None
    assert la.campos("https://a.com/conf") == {}
    la.guardar_senha("https://c.com/", "x", "y")      # nao grava fechado
    assert la.senha_guardada("https://c.com/") is None
    assert la.desbloquear("frase errada") is False and la.bloqueado()
    assert la.desbloquear("minha frase longa") is True
    assert la.senha_guardada("https://facebook.com/") == ("ana@x.com",
                                                          "segredo1")
    assert la.senha_guardada("https://b.com/") == ("bia", "segredo2")
    assert la.campos("https://a.com/conf") == {"t:nome": "Maria"}
    la.guardar_senha("https://c.com/", "x", "y")
    assert la.senha_guardada("https://c.com/") == ("x", "y")
    assert la.mesma_senha("https://c.com/", "x", "y")


def test_valor_que_o_dpapi_nao_abre_sai_na_conversao(tmp_path, monkeypatch):
    st = _sites(tmp_path)
    st.guardar_senha("https://a.com/", "u", "p")
    _outro_computador(monkeypatch)
    la = _sites(tmp_path)
    assert la.ativar_portatil("minha frase longa") == (0, 2)
    assert la.senha_guardada("https://a.com/") is None
    assert (tmp_path / "sites.json.antes-da-frase").exists()


def test_desligar_a_frase_volta_ao_dpapi(tmp_path):
    s._CHAVES_ABERTAS.clear()
    st = _sites(tmp_path)
    st.guardar_senha("https://a.com/", "u", "p")
    st.ativar_portatil("minha frase longa")
    assert st.desativar_portatil() == (2, 0)
    assert not st.portatil_ligado()
    s._CHAVES_ABERTAS.clear()
    assert _sites(tmp_path).senha_guardada("https://a.com/") == ("u", "p")


def test_apagar_tudo_mantem_a_frase(tmp_path):
    s._CHAVES_ABERTAS.clear()
    st = _sites(tmp_path)
    st.guardar_senha("https://a.com/", "u", "p")
    st.ativar_portatil("minha frase longa")
    st.apagar_tudo()
    assert st.portatil_ligado()
    assert st.senha_guardada("https://a.com/") is None


def test_pasta_de_downloads_grava_e_desfaz_no_perfil(tmp_path):
    import json
    perfil = str(tmp_path / "perfil")
    destino = str(tmp_path / "baixados")
    arq = tmp_path / "perfil" / "EBWebView" / "Default" / "Preferences"
    arq.parent.mkdir(parents=True)
    arq.write_text(json.dumps({"outra": 1, "download": {"x": 2}}))
    assert s.definir_pasta_de_downloads(perfil, destino)
    p = json.loads(arq.read_text())
    assert p["outra"] == 1 and p["download"]["x"] == 2
    assert p["download"]["default_directory"] == destino
    assert p["download"]["prompt_for_download"] is False
    assert (tmp_path / "baixados").is_dir()
    assert s.definir_pasta_de_downloads(perfil, "")
    p = json.loads(arq.read_text())
    assert "default_directory" not in p["download"] and p["download"]["x"] == 2


def test_pasta_de_downloads_sem_perfil_cria_o_arquivo(tmp_path):
    assert s.definir_pasta_de_downloads(str(tmp_path), "")
    assert (tmp_path / "EBWebView" / "Default" / "Preferences").exists()
