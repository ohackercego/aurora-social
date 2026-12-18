# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Instalar, atualizar e remover por modulos, com um pacote de mentira."""
import json
import os
import zipfile

import pytest

from aurora_social.nucleo import atualizador
from aurora_social.nucleo import instalacao as ins
from aurora_social.nucleo import modulos
from aurora_social.nucleo import pacote_de_modulos as pm

ARQUIVOS = {
    "whatsapp": ["_internal/neonize/lib.dll", "_internal/aurora_social/wa.pyc"],
    "chamadas_whatsapp": ["_internal/livekit/rtc.pyd"],
    "telegram": ["_internal/telethon/c.pyc"],
    "chamadas_telegram": ["_internal/pytgcalls/x.pyc"],
    "imagem_video": ["_internal/cv2/cv2.pyd"],
}


def _montar(pasta):
    os.makedirs(os.path.join(pasta, "_internal"), exist_ok=True)
    with open(os.path.join(pasta, "Aurora Social.exe"), "wb") as f:
        f.write(b"exe")
    with open(os.path.join(pasta, "_internal", "nucleo.dll"), "wb") as f:
        f.write(b"n")
    entradas = []
    for codigo, arqs in ARQUIVOS.items():
        for a in arqs:
            c = os.path.join(pasta, *a.split("/"))
            os.makedirs(os.path.dirname(c), exist_ok=True)
            with open(c, "wb") as f:
                f.write(b"x")
        entradas.append({"codigo": codigo, "arquivos": arqs})
    with open(os.path.join(pasta, "modulos.json"), "w") as f:
        json.dump({"modulos": entradas}, f)
    return pasta


def _existe(pasta, rel):
    return os.path.exists(os.path.join(pasta, *rel.split("/")))


@pytest.fixture
def prog(tmp_path, monkeypatch):
    for nome in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        (tmp_path / nome).mkdir()
        monkeypatch.setenv(nome, str(tmp_path / nome))
    monkeypatch.delenv("AURORA_SOCIAL_DADOS", raising=False)
    monkeypatch.setattr(ins, "_pasta_conhecida", lambda guid: None)
    return _montar(str(tmp_path / "pacote"))


def _instalar(prog, tmp_path, **k):
    return ins.instalar(prog, str(tmp_path / "destino"), False, False,
                        fazer_atalho=lambda *a: None,
                        registrar=lambda d: None, **k)


def test_normalizar_tira_chamadas_sem_o_servico():
    assert pm.normalizar(["chamadas_telegram", "whatsapp"]) == ["whatsapp"]
    assert pm.normalizar(["telegram", "chamadas_telegram"]) == [
        "telegram", "chamadas_telegram"]
    assert pm.normalizar(["x", "imagem_video"]) == ["imagem_video"]


def test_instalar_so_telegram_nao_copia_o_resto(prog, tmp_path):
    _instalar(prog, tmp_path, modulos_marcados=["telegram"])
    d = str(tmp_path / "destino")
    assert _existe(d, "_internal/telethon/c.pyc")
    assert _existe(d, "_internal/nucleo.dll")
    for rel in ("_internal/neonize/lib.dll", "_internal/livekit/rtc.pyd",
                "_internal/pytgcalls/x.pyc", "_internal/cv2/cv2.pyd"):
        assert not _existe(d, rel)
    assert pm.ler_lista(d) == ["telegram"]
    assert ins.modulos_da_instalacao(d) == ["telegram"]


def test_instalar_com_tudo_nao_grava_lista(prog, tmp_path):
    _instalar(prog, tmp_path, modulos_marcados=modulos.codigos())
    d = str(tmp_path / "destino")
    assert not _existe(d, "modulos-instalados.txt")
    assert pm.instalados_em(d) == modulos.codigos()


def test_reinstalar_com_menos_modulos_remove_os_arquivos(prog, tmp_path):
    _instalar(prog, tmp_path)
    d = str(tmp_path / "destino")
    assert _existe(d, "_internal/cv2/cv2.pyd")
    _instalar(prog, tmp_path, modulos_marcados=[
        "whatsapp", "telegram", "chamadas_telegram"])
    assert not _existe(d, "_internal/cv2/cv2.pyd")
    assert not _existe(d, "_internal/livekit/rtc.pyd")
    assert _existe(d, "_internal/pytgcalls/x.pyc")
    assert pm.removidos(modulos.codigos(), pm.ler_lista(d)) == [
        "chamadas_whatsapp", "signal", "discord", "teams", "meet",
        "imagem_video"]


def test_instalar_pedindo_para_apagar_dados_deixa_a_marca(prog, tmp_path):
    _instalar(prog, tmp_path, modulos_marcados=["whatsapp"],
              apagar_dados_de=["telegram", "chamadas_telegram"])
    d = str(tmp_path / "destino")
    with open(os.path.join(d, "modulos-apagar-dados.txt")) as f:
        assert f.read().split() == ["telegram"]


def test_portatil_tambem_escolhe_modulos(prog, tmp_path):
    alvo = ins.criar_portatil(prog, str(tmp_path / "pen"),
                              modulos_marcados=["whatsapp"])
    assert not _existe(alvo, "_internal/telethon/c.pyc")
    assert _existe(alvo, "_internal/neonize/lib.dll")
    assert pm.ler_lista(alvo) == ["whatsapp"]


def test_pacote_sem_manifesto_instala_tudo(prog, tmp_path):
    os.remove(os.path.join(prog, "modulos.json"))
    _instalar(prog, tmp_path, modulos_marcados=["telegram"])
    assert _existe(str(tmp_path / "destino"), "_internal/neonize/lib.dll")


def test_atualizacao_mantem_so_os_modulos_instalados(prog, tmp_path):
    zip_ = str(tmp_path / "t.zip")
    with zipfile.ZipFile(zip_, "w") as z:
        for atual, _, nomes in os.walk(prog):
            for n in nomes:
                c = os.path.join(atual, n)
                z.write(c, os.path.join("Aurora Social",
                                        os.path.relpath(c, prog)))
    instalada = str(tmp_path / "instalada")
    os.makedirs(instalada)
    pm.gravar_lista(instalada, ["telegram"])
    nova = atualizador.extrair(zip_, str(tmp_path / "novo"),
                               programa=instalada)
    assert _existe(nova, "_internal/telethon/c.pyc")
    assert not _existe(nova, "_internal/neonize/lib.dll")
    assert not _existe(nova, "_internal/cv2")
    # sem lista na instalada, vem tudo
    sem = str(tmp_path / "sem")
    os.makedirs(sem)
    nova = atualizador.extrair(zip_, str(tmp_path / "novo2"), programa=sem)
    assert _existe(nova, "_internal/neonize/lib.dll")
    assert "modulos-instalados.txt" in atualizador.MANTER


class CfgFalsa:
    def __init__(self, contas):
        self._c = list(contas)

    def contas(self):
        return list(self._c)


def test_dados_pendentes_apagam_so_as_contas_do_servico(tmp_path):
    pm.pedir_apagar_dados(str(tmp_path), ["telegram", "chamadas_telegram"])
    cfg = CfgFalsa([{"id": "t1", "servico": "telegram"},
                    {"id": "w1", "servico": "whatsapp"},
                    {"id": "t2", "servico": "telegram"}])
    apagadas = []
    n = pm.apagar_dados_pendentes(
        str(tmp_path), cfg, None, lambda c, b, i: apagadas.append(i))
    assert n == 2 and apagadas == ["t1", "t2"]
    assert not os.path.exists(tmp_path / "modulos-apagar-dados.txt")
    assert pm.apagar_dados_pendentes(str(tmp_path), cfg, None, None) == 0


def test_dados_pendentes_mantem_a_marca_se_falhar(tmp_path):
    pm.pedir_apagar_dados(str(tmp_path), ["whatsapp"])
    cfg = CfgFalsa([{"id": "w1", "servico": "whatsapp"}])

    def quebra(c, b, i):
        raise OSError("em uso")
    assert pm.apagar_dados_pendentes(str(tmp_path), cfg, None, quebra) == 0
    assert os.path.exists(tmp_path / "modulos-apagar-dados.txt")


def test_modulo_sem_dados_nao_deixa_marca(tmp_path):
    pm.pedir_apagar_dados(str(tmp_path), ["imagem_video"])
    assert not os.path.exists(tmp_path / "modulos-apagar-dados.txt")


def test_contas_dos_modulos_lista_so_o_servico(tmp_path):
    cfg = CfgFalsa([{"id": "t1", "servico": "telegram"},
                    {"id": "w1", "servico": "whatsapp"}])
    assert [c["id"] for c in pm.contas_dos(cfg, ["whatsapp"])] == ["w1"]
    assert pm.contas_dos(cfg, ["imagem_video"]) == []


def test_aviso_de_remocao_cita_o_compartilhado():
    from aurora_social.interface import instalacao as ui
    t = ui.texto_de_remocao(["imagem_video"])
    assert "compartilhado entre o WhatsApp e o Telegram" in t
    t2 = ui.texto_de_apagar_dados(["telegram"], [("t1", "Ana")])
    assert "NÃO dá para desfazer" in t2 and "Ana" in t2
