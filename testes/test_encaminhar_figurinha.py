# SPDX-License-Identifier: GPL-3.0-or-later
"""Encaminhar figurinha com som: o audio embutido acompanha a imagem."""
from aurora_social.nucleo import encaminhar as enc, modelos as m


def figurinha(segundos):
    return m.Mensagem("w1", "ana", "F1", tipo=m.FIGURINHA, segundos=segundos,
                      data=1.0)


def test_figurinha_com_som_leva_o_audio_ja_baixado(tmp_path):
    img = tmp_path / "F1.webp"
    img.write_bytes(b"x")
    aud = tmp_path / "F1-audio.ogg"
    aud.write_bytes(b"y")
    item, motivo = enc.preparar(figurinha(3), lambda x: str(img),
                                caminho_do_audio=lambda x: str(aud))
    assert item.tipo_midia == m.FIGURINHA and item.caminho == str(img)
    assert item.caminho_audio == str(aud) and item.segundos_audio == 3


def test_sem_audio_baixado_ou_sem_som_vai_so_a_imagem(tmp_path):
    img = tmp_path / "F1.webp"
    img.write_bytes(b"x")
    item, _ = enc.preparar(figurinha(3), lambda x: str(img),
                           caminho_do_audio=lambda x: None)
    assert item.caminho_audio == ""
    item, _ = enc.preparar(figurinha(0), lambda x: str(img),
                           caminho_do_audio=lambda x: str(img))
    assert item.caminho_audio == "" and not enc.tem_audio_embutido(
        figurinha(0))
