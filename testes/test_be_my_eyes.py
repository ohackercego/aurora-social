# SPDX-License-Identifier: GPL-3.0-or-later
"""Descrever com o Be My Eyes: a imagem vai numa copia temporaria que o
aplicativo abre (JPG ou PNG)."""
import os
import time

from PIL import Image

from aurora_social.nucleo import be_my_eyes as bme


def _imagem(caminho, tam, formato, cor=(10, 200, 30)):
    Image.new("RGB", tam, cor).save(caminho, formato)
    return str(caminho)


def test_jpg_grande_e_copiado_como_esta(tmp_path):
    origem = _imagem(tmp_path / "a.jpg", (2000, 1500), "JPEG")
    saida = bme.preparar(origem, str(tmp_path / "t"))
    assert saida.endswith(".jpg")
    assert os.path.basename(saida).startswith(bme.PREFIXO)
    assert open(saida, "rb").read() == open(origem, "rb").read()


def test_imagem_pequena_e_ampliada(tmp_path):
    origem = _imagem(tmp_path / "p.png", (200, 100), "PNG")
    saida = bme.preparar(origem, str(tmp_path / "t"))
    with Image.open(saida) as im:
        assert max(im.size) == 800  # no maximo 4 vezes


def test_figurinha_webp_vira_jpg(tmp_path):
    origem = _imagem(tmp_path / "s.webp", (512, 512), "WEBP")
    saida = bme.preparar(origem, str(tmp_path / "t"))
    assert saida.endswith(".jpg")
    with Image.open(saida) as im:
        assert im.format == "JPEG"


def test_limpa_so_as_sobras_antigas_do_programa(tmp_path):
    pasta = tmp_path / "t"
    pasta.mkdir()
    velha = pasta / (bme.PREFIXO + "velha.jpg")
    velha.write_bytes(b"x")
    outra = pasta / "outra.jpg"
    outra.write_bytes(b"x")
    antes = time.time() - bme.APAGAR_DEPOIS - 5
    os.utime(velha, (antes, antes))
    os.utime(outra, (antes, antes))
    bme.limpar_antigos(str(pasta))
    assert not velha.exists() and outra.exists()


def test_sem_windows_nao_acha_o_aplicativo(monkeypatch):
    monkeypatch.setattr(bme.sys, "platform", "linux")
    assert bme.classe_de_abrir() == "" and not bme.instalado()


def test_leitura_fora_do_windows_nao_faz_nada(monkeypatch):
    monkeypatch.setattr(bme.sys, "platform", "linux")
    assert bme.iniciar_leitura() is None


def test_ler_resposta_pega_o_json_do_leitor():
    class Proc:
        class stdout:
            @staticmethod
            def read():
                return 'lixo\n{"texto":"Uma casa."}\n'.encode("utf-8")

        @staticmethod
        def wait(timeout=None):
            return 0
    assert bme.ler_resposta(Proc) == "Uma casa."
