# SPDX-License-Identifier: GPL-3.0-or-later
"""Ritmo do encaminhamento em lote (protege a conta do WhatsApp): nada e
recusado; o que passa do limite entra numa fila e sai devagar."""
import random

from aurora_social.nucleo import ritmo_de_envio as r

WA, TG = "whatsapp", "telegram"


def test_uma_conversa_ate_50_mensagens_nao_pergunta_nada():
    p = r.avaliar(50, [(WA, False)])
    assert not p.confirmar and p.envios_whatsapp == 50 and p.na_fila == 0


def test_ate_5_conversas_nao_pergunta_nada():
    p = r.avaliar(10, [(WA, False)] * 5)
    assert not p.confirmar and p.envios_whatsapp == 50 and p.na_fila == 0


def test_sexta_conversa_vai_para_a_fila():
    p = r.avaliar(1, [(WA, False)] * 6)
    assert p.na_fila == 1 and "6 envios" in p.confirmar
    assert "ficam numa fila" in p.confirmar and "restringir" in p.confirmar


def test_passar_de_50_mensagens_na_conversa_vai_para_a_fila():
    p = r.avaliar(400, [(WA, False)])
    assert p.na_fila == 350 and "400 envios" in p.confirmar
    assert "horas" in p.confirmar


def test_rapida():
    assert r.rapida(0, 49) and r.rapida(4, 0)
    assert not r.rapida(0, 50) and not r.rapida(5, 0)


def test_telegram_nao_entra_na_conta_do_whatsapp():
    p = r.avaliar(100, [(TG, False)] * 10)
    assert not p.confirmar and p.envios_whatsapp == 0
    misto = r.avaliar(10, [(WA, False)] * 6 + [(TG, False)] * 8)
    assert misto.envios_whatsapp == 60 and misto.na_fila == 10


def test_status_conta_nos_envios():
    p = r.avaliar(3, [(WA, False)] * 4 + [(WA, True)])
    assert p.envios_whatsapp == 15 and p.na_fila == 0


def test_pausa_do_whatsapp_curta_para_rapidos_e_lenta_para_o_resto():
    rng = random.Random(1)
    assert all(2 <= r.pausa(WA, True, rng) <= 5 for _ in range(200))
    assert all(10 <= r.pausa(WA, False, rng) <= 20 for _ in range(200))
    assert all(0.5 <= r.pausa(TG, False, rng) <= 1.5 for _ in range(200))


def test_duracao_estimada():
    assert r.duracao_estimada(5, 0) == "1 minuto"
    assert r.duracao_estimada(20, 0) == "1 minuto"
    assert r.duracao_estimada(20, 40) == "11 minutos"
    assert r.duracao_estimada(50, 350) == "1,5 horas"
