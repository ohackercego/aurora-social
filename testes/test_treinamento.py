# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
from aurora_social.nucleo import atalhos as at
from aurora_social.nucleo import treinamento as t


def _registro():
    r = at.Registro()
    r.registrar("responder", "&Responder", "Mensagens", "Ctrl+R")
    r.registrar("treinamento", "Treinamento do teclado", "Ajuda", "Ctrl+F1")
    return r


def test_atalho_de_funcao_diz_categoria_e_nome_e_a_chave():
    texto, chave = t.descricao("Ctrl+R", _registro(), t.MENSAGENS)
    assert texto == "Mensagens: Responder" and chave == "responder"


def test_enter_depende_de_onde_esta_o_foco():
    r = _registro()
    assert "Abre a conversa" in t.descricao("Enter", r, t.CONVERSAS)[0]
    assert "detalhes" in t.descricao("Enter", r, t.MENSAGENS)[0]
    assert t.descricao("Enter", r, t.CAIXA, enter_envia=True)[0] == \
        "Envia a mensagem"
    assert "Quebra a linha" in t.descricao("Enter", r, t.CAIXA,
                                           enter_envia=False)[0]


def test_teclas_de_edicao_valem_como_edicao_no_campo_editavel():
    texto, chave = t.descricao("Ctrl+C", _registro(), t.CAIXA, editavel=True)
    assert "edição de texto" in texto and chave is None


def test_setas_e_letras_nas_listas_e_letras_na_caixa():
    r = _registro()
    assert "próximo item" in t.descricao("Down", r, t.CONVERSAS)[0]
    assert "começa com B" in t.descricao("B", r, t.MENSAGENS)[0]
    assert t.descricao("A", r, t.CAIXA)[0] == "Escreve A na caixa de mensagem"


def test_tecla_sem_funcao_e_sem_combinacao():
    r = _registro()
    assert "não faz nada" in t.descricao("Ctrl+Alt+Q", r, t.OUTRO)[0]
    assert "não faz nada" in t.descricao(None, r)[0]
    assert "próximo controle" in t.descricao("Tab", r)[0]
