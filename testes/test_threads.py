# SPDX-License-Identifier: GPL-3.0-or-later
"""Conversas em threads: quem fica na lista e quantas respostas cada raiz tem."""
from aurora_social.nucleo import modelos as m
from aurora_social.nucleo import threads as t


def msg(id, resposta_a=""):
    return m.Mensagem("t1", "g", id, data=int(id[1:]), resposta_a=resposta_a)


MSGS = [msg("a1"), msg("a2", "a1"), msg("a3", "a2"), msg("a4"),
        msg("a5", "fora"), msg("a6", "a4")]


def test_resposta_a_resposta_vai_para_a_raiz():
    porid = {x.id: x for x in MSGS}
    assert t.raiz_de(porid["a3"], porid) == "a1"
    assert t.raiz_de(porid["a5"], porid) == "a5"      # original fora da lista


def test_sem_thread_aberta_so_as_raizes():
    vistas, contagem = t.visiveis(MSGS)
    assert [x.id for x in vistas] == ["a1", "a5", "a4"]
    assert contagem == {"a1": 2, "a4": 1}


def test_thread_aberta_mostra_a_raiz_e_as_respostas():
    vistas, _ = t.visiveis(MSGS, "a1")
    assert [x.id for x in vistas] == ["a1", "a2", "a3"]


def test_ciclo_nao_trava():
    a, b = msg("a1", "a2"), msg("a2", "a1")
    assert t.raiz_de(a, {"a1": a, "a2": b}) in ("a1", "a2")


def test_rotulo():
    assert t.rotulo(1).startswith("1 resposta,")
    assert t.rotulo(3).startswith("3 respostas,")


def test_thread_com_resposta_nova_vai_para_o_fim():
    msgs = [msg("a1"), msg("a2"), msg("a3", "a1")]
    vistas, _ = t.visiveis(msgs)
    assert [x.id for x in vistas] == ["a2", "a1"]


def test_nao_lidas_e_a_thread_que_as_tem():
    msgs = [msg("a1"), msg("a2"), msg("a3", "a1"), msg("a4")]
    ids = t.nao_lidas(msgs, "a3")
    assert ids == {"a3", "a4"}
    assert t.raiz_com_nao_lida(msgs, ids) == ("a4", "a4") or \
        t.raiz_com_nao_lida(msgs, ids)[0] in ("a1", "a4")
    # a1 tem a resposta a3 (ultima 3); a4 (4) vem depois dela
    assert t.raiz_com_nao_lida(msgs, ids) == ("a1", "a3")
    assert t.raiz_com_nao_lida(msgs, ids, "a1") == ("a1", "a3")
    assert t.raiz_com_nao_lida(msgs, {"a4"}, "a1") == (None, None)
    assert t.contar_nao_lidas(msgs, ids) == {"a1": 1}
    assert t.nao_lidas(msgs, None) == set()


def test_rotulo_com_nao_lidas():
    assert t.rotulo(3, 2) == "3 respostas, 2 não lidas, Enter abre a thread"
    assert t.rotulo(1, 1) == "1 resposta, 1 não lida, Enter abre a thread"
