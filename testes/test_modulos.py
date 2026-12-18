# SPDX-License-Identifier: GPL-3.0-or-later
"""Registro de modulos: dependencias, simulacao e a busca de verdade."""
import pytest

from aurora_social.nucleo import modulos as mod


@pytest.fixture(autouse=True)
def _volta_a_busca():
    yield
    mod.definir_instalados(None)


def test_codigos_sao_unicos_e_dependencias_existem():
    cods = mod.codigos()
    assert len(cods) == len(set(cods))
    for m in mod.MODULOS:
        for d in m.depende:
            assert d in cods
            # dependencia vem antes na ordem das caixas do instalador
            assert cods.index(d) < cods.index(m.codigo)


def test_so_telegram():
    mod.definir_instalados(["telegram", "chamadas_telegram"])
    assert mod.instalados() == ["telegram", "chamadas_telegram"]
    assert not mod.instalado("whatsapp")
    assert not mod.instalado("chamadas_whatsapp")


def test_chamadas_sem_o_servico_nao_contam():
    mod.definir_instalados(["chamadas_whatsapp", "telegram"])
    assert not mod.instalado("chamadas_whatsapp")
    assert mod.faltando("chamadas_whatsapp") == ["whatsapp"]


def test_servico_sem_chamadas():
    mod.definir_instalados(["whatsapp"])
    assert mod.instalado("whatsapp")
    assert mod.faltando("chamadas_whatsapp") == ["chamadas_whatsapp"]


def test_faltando_vazio_quando_tudo_esta():
    mod.definir_instalados(mod.codigos())
    for c in mod.codigos():
        assert mod.faltando(c) == []
        assert mod.aviso_de_ausente(c) == ""


def test_faltando_lista_dependencia_e_proprio():
    mod.definir_instalados([])
    assert mod.faltando("chamadas_telegram") == ["telegram", "chamadas_telegram"]


def test_aviso_um_e_varios():
    mod.definir_instalados(["telegram"])
    um = mod.aviso_de_ausente("whatsapp")
    assert "do módulo WhatsApp, que não está instalado" in um
    assert "marque o módulo." in um
    mod.definir_instalados([])
    varios = mod.aviso_de_ausente("chamadas_whatsapp")
    assert ("dos módulos WhatsApp e Chamadas do WhatsApp, que não estão "
            "instalados") in varios
    assert "marque os módulos." in varios


def test_codigo_desconhecido():
    assert not mod.instalado("nao_existe")
    with pytest.raises(KeyError):
        mod.definir_instalados(["nao_existe"])


def test_busca_de_verdade_acha_o_que_o_venv_tem():
    # sem simulacao: cada peca e procurada sem importar nada
    mod.definir_instalados(None)
    for c in mod.codigos():
        assert isinstance(mod.instalado(c), bool)
    # o proprio pacote sempre existe
    assert mod._peca_existe("aurora_social")
    assert not mod._peca_existe("pacote_que_nao_existe_xyz")
    assert not mod._peca_existe("aurora_social.nao.existe")


BLOQUEAR = r"""
import sys
class Bloqueio:
    def __init__(self, nomes): self.nomes = tuple(nomes)
    def find_spec(self, nome, caminho=None, alvo=None):
        if nome in self.nomes or any(nome.startswith(n + ".") for n in self.nomes):
            raise ModuleNotFoundError("bloqueado no teste: " + nome)
sys.path.insert(0, sys.argv[2])
sys.meta_path.insert(0, Bloqueio(sys.argv[1].split(",")))
import aurora_social.interface.janela
from aurora_social.nucleo import modulos
print(",".join(modulos.instalados()))
"""


@pytest.mark.parametrize("bloqueados,sobram", [
    ("neonize,aurora_social.provedores.whatsapp,"
     "aurora_social.provedores.chamadas_whatsapp,livekit", "telegram,signal,chamadas_telegram,discord,teams,meet,imagem_video"),
    ("telethon,pytgcalls,aurora_social.provedores.telegram,"
     "aurora_social.provedores.chamadas_telegram,"
     "aurora_social.provedores.chat_de_voz_telegram", "whatsapp,chamadas_whatsapp,signal,discord,teams,meet,imagem_video"),
    ("pytgcalls,livekit,aurora_social.provedores.chamadas_telegram,"
     "aurora_social.provedores.chamadas_whatsapp", "whatsapp,telegram,signal,discord,teams,meet,imagem_video"),
])
def test_janela_abre_sem_os_modulos(bloqueados, sobram):
    """O programa nao pode depender, na abertura, do que o usuario deixou de
    instalar: importar a janela nao toca nos pacotes bloqueados."""
    import subprocess
    import sys
    import pathlib
    raiz = str(pathlib.Path(__file__).resolve().parents[1])
    r = subprocess.run([sys.executable, "-I", "-c", BLOQUEAR, bloqueados, raiz],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    assert r.stdout.strip().splitlines()[-1] == sobram


def test_imagem_e_video_e_modulo_proprio_com_aviso_de_compartilhado():
    m = mod.modulo("imagem_video")
    assert m.depende == ()
    assert "compartilhado" in mod.aviso_de_remocao("imagem_video")
    assert mod.aviso_de_remocao("whatsapp") == ""


def test_sem_imagem_e_video_foto_e_qr_avisam_em_vez_de_falhar(tmp_path):
    from aurora_social.nucleo import perfil
    mod.definir_instalados(["whatsapp", "telegram"])
    try:
        with pytest.raises(ValueError) as e:
            perfil.preparar_foto(str(tmp_path / "x.jpg"))
        assert "Imagem e vídeo" in str(e.value)
    finally:
        mod.definir_instalados(None)
