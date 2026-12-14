# SPDX-License-Identifier: GPL-3.0-or-later
"""A sequencia de audios pula quem foi silenciado no grupo."""
import types

import pytest

from aurora_social.nucleo import modelos as m

wx = pytest.importorskip("wx")


def _aud(id_, remetente):
    return m.Mensagem(conta_id="c", conversa_id="g", id=id_, autor=remetente,
                      remetente=remetente, tipo=m.VOZ, data=1.0)


def _janela(silenciados):
    from aurora_social.interface.janela import Janela
    tocados = []
    j = types.SimpleNamespace(
        cache={("c", "g"): [_aud("1", "ana"), _aud("2", "beto"),
                            _aud("3", "ana")]},
        _escondida=lambda x: x.remetente in silenciados,
        _acompanhar_audio=lambda x: None,
        _abrir_midia=lambda x=None: tocados.append(x.id),
        tocados=tocados)
    j._tocar_proximo_audio = lambda *a, **k: Janela._tocar_proximo_audio(
        j, *a, **k)
    return j


@pytest.mark.parametrize("seguidos", [False, True])
def test_pula_o_silenciado(seguidos):
    j = _janela({"beto"})
    assert j._tocar_proximo_audio(("c", "g", "1"), so_seguidos=seguidos)
    assert j.tocados == ["3"]


def test_sem_silenciado_toca_o_proximo():
    j = _janela(set())
    j._tocar_proximo_audio(("c", "g", "1"))
    assert j.tocados == ["2"]
