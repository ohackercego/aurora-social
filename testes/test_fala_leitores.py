"""A fala direta escolhe o leitor de telas ativo: NVDA primeiro, depois JAWS.

No Linux, um leitor do sistema (Orca/AT-SPI) já fala a interface: a fala do
Aurora fica calada para não duplicar a voz.
"""
from types import SimpleNamespace

from aurora_social.acessibilidade import fala as modulo
from aurora_social.nucleo import aparencia

# o conftest troca ativa e falar (e o leitor de tela) por falsos em cada teste
_ATIVA, _FALAR = modulo.Fala.ativa, modulo.Fala.falar
_LEITOR_REAL = aparencia.leitor_de_tela_ligado


class _Jaws:
    def __init__(self):
        self.ditas = []

    def SayString(self, texto, cortar):
        self.ditas.append((texto, cortar))
        return True


class _LibNvda:
    def __init__(self):
        self.ditos = []

    def nvdaController_speakText(self, texto):
        self.ditos.append(texto)
        return 0

    def nvdaController_cancelSpeech(self):
        pass


def _fala(monkeypatch, nvda, jaws, leitor_sistema=False):
    monkeypatch.setattr(modulo.Fala, "ativa", _ATIVA)
    monkeypatch.setattr(modulo.Fala, "falar", _FALAR)
    monkeypatch.setattr(modulo, "_leitor_do_sistema", lambda: leitor_sistema)
    f = modulo.Fala()
    f.lib = None
    monkeypatch.setattr(f, "_nvda_ativo", lambda: nvda)
    monkeypatch.setattr(f, "_jaws", lambda: jaws)
    return f


def test_sem_nenhum_leitor_fica_em_silencio(monkeypatch):
    f = _fala(monkeypatch, False, None)
    assert not f.ativa()
    assert f.falar("oi") is False


def test_usa_o_jaws_quando_o_nvda_nao_esta_rodando(monkeypatch):
    jaws = _Jaws()
    f = _fala(monkeypatch, False, jaws)
    assert f.falar("Pronto: tudo certo", interromper=True)
    assert f.leitor == "jaws"
    texto, cortar = jaws.ditas[0]
    assert texto.strip() == "Pronto: tudo certo" and cortar is True


def test_nvda_tem_prioridade_sobre_o_jaws(monkeypatch):
    jaws = _Jaws()
    f = _fala(monkeypatch, True, jaws)

    class Lib:
        def nvdaController_speakText(self, t):
            self.dito = t
            return 0

    f.lib = Lib()
    assert f.falar("oi") and f.leitor == "nvda" and not jaws.ditas


def test_erro_no_jaws_nao_derruba_o_app(monkeypatch):
    class Quebrado:
        def SayString(self, *a):
            raise OSError("COM")

    f = _fala(monkeypatch, False, Quebrado())
    assert f.falar("oi") is False


def test_linux_com_leitor_do_sistema_nunca_fala(monkeypatch):
    """Mesmo NVDA/JAWS com estado preso e spd-say disponível, o Orca fala."""
    lib, jaws = _LibNvda(), _Jaws()
    f = _fala(monkeypatch, True, jaws, leitor_sistema=True)
    f.lib = lib
    f._spd = "/usr/bin/spd-say"

    assert f._leitor_ativo() == (None, None)
    assert not f.ativa()
    assert f.falar("oi") is False
    assert not lib.ditos and not jaws.ditas


def test_leitor_que_liga_depois_cala_as_proximas_falas(monkeypatch):
    """A checagem é a cada fala: o cache do spd-say não prende a decisão."""
    ligado = [False]
    f = _fala(monkeypatch, False, None)
    f._spd = "/usr/bin/spd-say"
    ditos = []
    monkeypatch.setattr(modulo, "_leitor_do_sistema", lambda: ligado[0])
    monkeypatch.setattr(aparencia, "leitor_de_tela_ligado", lambda: False)
    monkeypatch.setattr(f, "_falar_spd",
                        lambda texto, cortar: ditos.append(texto) or True)

    assert f.falar("antes") is True
    ligado[0] = True
    assert f.falar("depois") is False
    assert f._leitor_ativo() == (None, None)
    assert ditos == ["antes"]


def test_guarda_do_sistema_so_vale_fora_do_windows(monkeypatch):
    consultas = []

    def leitor_ligado():
        consultas.append(1)
        return True

    monkeypatch.setattr(aparencia, "leitor_de_tela_ligado", leitor_ligado)
    monkeypatch.setattr(modulo, "sys", SimpleNamespace(platform="win32"))
    assert modulo._leitor_do_sistema() is False
    assert not consultas

    monkeypatch.setattr(modulo, "sys", SimpleNamespace(platform="linux"))
    assert modulo._leitor_do_sistema() is True
    assert consultas


def test_erro_ao_consultar_o_leitor_nao_impede_a_fala(monkeypatch):
    def quebra():
        raise RuntimeError("AT-SPI fora do ar")

    monkeypatch.setattr(aparencia, "leitor_de_tela_ligado", quebra)
    monkeypatch.setattr(modulo, "sys", SimpleNamespace(platform="linux"))
    assert modulo._leitor_do_sistema() is False


def test_processo_do_leitor_detecta_orca_sem_barramento(monkeypatch, tmp_path):
    (tmp_path / "321").mkdir()
    (tmp_path / "321" / "comm").write_text("orca\n", encoding="utf-8")
    monkeypatch.setattr(aparencia, "sys", SimpleNamespace(platform="linux"))
    assert aparencia._leitor_por_processo(str(tmp_path)) is True

    (tmp_path / "322").mkdir()
    (tmp_path / "322" / "comm").write_text("python3\n", encoding="utf-8")
    vazia = tmp_path / "sem_leitor"
    vazia.mkdir()
    assert aparencia._leitor_por_processo(str(vazia)) is False


def test_linux_usa_processo_ou_atspi_e_windows_nao(monkeypatch):
    monkeypatch.setattr(aparencia, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(aparencia, "_leitor_por_processo", lambda: True)
    monkeypatch.setattr(aparencia, "_leitor_atspi", lambda: False)
    assert _LEITOR_REAL() is True

    monkeypatch.setattr(aparencia, "_leitor_por_processo", lambda: False)
    monkeypatch.setattr(aparencia, "_leitor_atspi", lambda: True)
    assert _LEITOR_REAL() is True

    # no Windows continua valendo só a SPI_GETSCREENREADER (aqui: sem leitor)
    import ctypes as ctypes_real

    def spi(acao, param, valor, flags):
        valor._obj.value = 0
        return 1

    falso = SimpleNamespace(
        c_int=ctypes_real.c_int, byref=ctypes_real.byref,
        windll=SimpleNamespace(user32=SimpleNamespace(
            SystemParametersInfoW=spi)))
    monkeypatch.setattr(aparencia, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(aparencia, "ctypes", falso)
    assert _LEITOR_REAL() is False
