# SPDX-License-Identifier: GPL-3.0-or-later
"""Seguranca ao entrar: PIN, este computador x outro, adulteracao, cifra local."""
import base64
import logging
import os
import sys

import pytest

from aurora_social.nucleo import backup
from aurora_social.nucleo import seguranca as seg


def dpapi_de(computador):
    """DPAPI falso: o que um computador cifra so ele decifra."""
    def dpapi(dados, cifrar):
        if cifrar:
            return computador.encode() + b"|" + dados
        dono, _, resto = dados.partition(b"|")
        return resto if dono == computador.encode() else None
    return dpapi


def test_ligar_e_conferir_o_pin(tmp_path):
    t = seg.Trava(str(tmp_path), dpapi_de("pc1"))
    assert not t.ligada
    with pytest.raises(seg.ErroSeguranca):
        t.ligar("12")                       # curto demais
    t.ligar("4321")
    assert t.ligada and t.deste_computador() and t.usar_hello()
    gravado = (tmp_path / seg.ARQUIVO).read_text(encoding="utf-8")
    assert "4321" not in gravado            # o PIN nunca e gravado
    de_novo = seg.Trava(str(tmp_path), dpapi_de("pc1"))
    assert de_novo.conferir_pin("4321") and not de_novo.conferir_pin("0000")


def test_em_outro_computador_vale_so_o_pin(tmp_path):
    seg.Trava(str(tmp_path), dpapi_de("pc1")).ligar("4321")
    longe = seg.Trava(str(tmp_path), dpapi_de("pc2"))
    assert longe.ligada and not longe.deste_computador()
    assert longe.conferir_pin("4321")
    assert longe.vincular_este_computador() and longe.deste_computador()


def test_marca_sem_arquivo_e_adulteracao(tmp_path):
    t = seg.Trava(str(tmp_path), dpapi_de("pc1"))
    assert not t.adulterada(False) and t.adulterada(True)
    t.ligar("4321")
    assert not seg.Trava(str(tmp_path)).adulterada(True)
    (tmp_path / seg.ARQUIVO).write_text("{estragado", encoding="utf-8")
    assert seg.Trava(str(tmp_path)).adulterada(True)


def test_espera_depois_de_varios_erros(tmp_path, monkeypatch):
    t = seg.Trava(str(tmp_path), dpapi_de("pc1"))
    t.ligar("4321")
    for _ in range(seg.TENTATIVAS_ANTES_DE_ESPERAR):
        assert not t.conferir_pin("0000")
    with pytest.raises(seg.ErroSeguranca):
        t.conferir_pin("4321")              # certo, mas tem de esperar
    monkeypatch.setattr(seg.time, "monotonic",
                        lambda: 10 ** 9)    # o tempo passou
    assert t.conferir_pin("4321")


def test_desligar_apaga_o_arquivo(tmp_path):
    t = seg.Trava(str(tmp_path), dpapi_de("pc1"))
    t.ligar("4321")
    t.desligar()
    assert not os.path.exists(tmp_path / seg.ARQUIVO) and not t.ligada


def test_backup_nunca_leva_nem_restaura_a_marca():
    assert "seguranca_ao_entrar" not in backup.opcoes_do_backup(
        {"seguranca_ao_entrar": True})
    assert "aviso_nova" in backup.opcoes_do_backup({})


def test_dpapi_de_verdade_deste_windows(tmp_path):
    if os.name != "nt":
        pytest.skip("Windows")
    blob = seg._dpapi(b"segredo", True)
    assert blob and blob != b"segredo"
    assert seg._dpapi(blob, False) == b"segredo"
    t = seg.Trava(str(tmp_path))
    t.ligar("4321")
    assert seg.Trava(str(tmp_path)).deste_computador()


def _autenticar_com(tmp_path, monkeypatch, resposta_do_hello, pin="1234"):
    import sys
    from testes import wx_falso
    sys.modules.setdefault("wx", wx_falso)
    from aurora_social.interface import seguranca as ui
    trava = seg.Trava(str(tmp_path))
    trava.ligar("1234", True)
    pedidos = []
    monkeypatch.setattr(seg, "hello_disponivel", lambda: True)
    monkeypatch.setattr(ui, "pedir_hello",
                        lambda pai, motivo: resposta_do_hello)
    monkeypatch.setattr(ui, "_pedir_pin",
                        lambda pai, texto, titulo="": pedidos.append(texto)
                        or pin)
    return ui.autenticar(None, trava), pedidos


def test_hello_verificado_entra_sem_pedir_o_pin(tmp_path, monkeypatch):
    ok, pedidos = _autenticar_com(tmp_path, monkeypatch, seg.HELLO_OK)
    assert ok is True and pedidos == []


def test_hello_recusado_ou_trocado_pelo_pin_pede_o_pin(tmp_path, monkeypatch):
    for resposta in (seg.HELLO_CANCELADO, seg.HELLO_INDISPONIVEL, "usar_pin"):
        ok, pedidos = _autenticar_com(tmp_path, monkeypatch, resposta)
        assert ok is True and len(pedidos) == 1


def test_guid_do_hello_tem_a_ordem_do_windows():
    from aurora_social.nucleo import hello_janela as h
    g = h._guid(h.IID_INTEROP)
    assert (g.a, g.b, g.c) == (0x39E050C3, 0x4E74, 0x441A)
    assert bytes(g.d) == bytes.fromhex("8DC0B81104DF949C")


# ----------------------------------------------------- cifra fora do Windows
def _dpapi_local(dados, cifrar):
    """O que o Linux usa quando nao ha DPAPI."""
    return seg.cifrar_local(dados) if cifrar else seg.decifrar_local(dados)


def test_cifra_local_com_chave_e_de_verdade(monkeypatch):
    monkeypatch.setenv(seg.CHAVE_SEGREDO, "chave longa de teste 123456789")
    cifrado = seg.cifrar_local(b"segredo")
    assert cifrado.startswith(seg._PREFIXO_CIFRA)
    assert b"segredo" not in cifrado
    assert seg.decifrar_local(cifrado) == b"segredo"
    # outra chave nao abre: e cifra autenticada, nao uma troca de bytes
    monkeypatch.setenv(seg.CHAVE_SEGREDO, "chave diferente 987654321")
    assert seg.decifrar_local(cifrado) is None


def test_sem_chave_e_so_ofuscacao_com_aviso(monkeypatch, caplog):
    monkeypatch.delenv(seg.CHAVE_SEGREDO, raising=False)
    monkeypatch.setattr(seg, "_aviso_ofuscacao", False)
    with caplog.at_level(logging.WARNING, logger=seg.log.name):
        cifrado = seg.cifrar_local(b"segredo")
    assert cifrado == base64.b64encode(b"segredo")
    assert "NAO cifrados" in caplog.text
    assert seg.decifrar_local(cifrado) == b"segredo"


def test_trava_com_a_cifra_local(tmp_path, monkeypatch):
    monkeypatch.setenv(seg.CHAVE_SEGREDO, "chave longa de teste 123456789")
    t = seg.Trava(str(tmp_path), _dpapi_local)
    t.ligar("4321")
    assert seg.Trava(str(tmp_path), _dpapi_local).deste_computador()
    assert seg.Trava(str(tmp_path), _dpapi_local).conferir_pin("4321")
    gravado = (tmp_path / seg.ARQUIVO).read_text(encoding="utf-8")
    assert "4321" not in gravado


def test_cofre_com_a_cifra_local(tmp_path, monkeypatch):
    from aurora_social.nucleo.ia import cofre
    monkeypatch.setenv(seg.CHAVE_SEGREDO, "chave longa de teste 123456789")
    monkeypatch.setattr(cofre, "_dpapi", _dpapi_local)
    arquivo = str(tmp_path / "chaves.json")
    c = cofre.Cofre(arquivo)
    provedor = "personalizado"
    c.guardar(provedor, "CHAVE-SECRETA")
    assert "CHAVE-SECRETA" not in open(arquivo, encoding="utf-8").read()
    assert c.obter(provedor) == "CHAVE-SECRETA"


@pytest.mark.skipif(sys.platform == "win32", reason="socket AF_UNIX e so no Linux")
def test_sinal_de_segunda_abertura_no_linux(tmp_path, monkeypatch):
    from aurora_social.nucleo import instancia
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    sinal = instancia.criar_sinal()
    assert sinal is not None
    try:
        assert not instancia.esperar(sinal, 50)
        assert instancia.acionar()
        assert instancia.esperar(sinal, 500)
    finally:
        instancia.fechar(sinal)
    assert not os.path.exists(sinal.caminho)


def test_caminhos_socket_quando_xdg_nao_existe(tmp_path, monkeypatch):
    """XDG_RUNTIME_DIR apontando para pasta inexistente nao pode ser o unico
    caminho: quem cria e quem avisa tem de cair no mesmo fallback."""
    from aurora_social.nucleo import instancia
    xdg = str(tmp_path / "runtime-inexistente")
    monkeypatch.setenv("XDG_RUNTIME_DIR", xdg)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("USER", "usuario de teste")
    caminhos = list(instancia._caminhos_socket())
    assert caminhos
    assert all(not c.startswith(xdg) for c in caminhos)
    assert caminhos[0].startswith(str(tmp_path))
    if os.name != "nt":
        # /tmp e mundialmente gravavel: a pasta do socket e privada (0700).
        assert os.stat(os.path.dirname(caminhos[0])).st_mode & 0o777 == 0o700


def test_caminhos_socket_ignora_xdg_sem_permissao(tmp_path, monkeypatch):
    """Mesmo XDG existente deve ser descartado se nao der para gravar."""
    from aurora_social.nucleo import instancia
    xdg = tmp_path / "xdg"
    xdg.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(xdg))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    utilizavel = instancia._dir_utilizavel
    monkeypatch.setattr(instancia, "_dir_utilizavel",
                        lambda d: False if d == str(xdg) else utilizavel(d))
    caminhos = list(instancia._caminhos_socket())
    assert caminhos and all(not c.startswith(str(xdg)) for c in caminhos)


@pytest.mark.skipif(sys.platform == "win32" or
                    not hasattr(__import__("socket"), "AF_UNIX"),
                    reason="socket AF_UNIX e so no Linux")
def test_sinal_com_xdg_inutilizavel_ainda_acorda_a_janela(tmp_path,
                                                         monkeypatch):
    from aurora_social.nucleo import instancia
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "inexistente"))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    sinal = instancia.criar_sinal()
    assert sinal is not None
    try:
        assert not instancia.esperar(sinal, 50)
        assert instancia.acionar()
        assert instancia.esperar(sinal, 500)
    finally:
        instancia.fechar(sinal)
    assert not os.path.exists(sinal.caminho)


@pytest.mark.skipif(sys.platform == "win32" or
                    not hasattr(__import__("socket"), "AF_UNIX"),
                    reason="socket AF_UNIX e so no Linux")
def test_criar_sinal_tenta_o_proximo_caminho(tmp_path, monkeypatch):
    """Falha no primeiro candidato (XDG quebrado) nao aborta a abertura."""
    from aurora_social.nucleo import instancia
    ruim = str(tmp_path / "sem-pasta" / "ruim.sock")
    bom = str(tmp_path / "bom.sock")
    monkeypatch.setattr(instancia, "_caminhos_socket", lambda *a: [ruim, bom])
    sinal = instancia.criar_sinal()
    assert sinal is not None and sinal.caminho == bom
    try:
        assert instancia.acionar()
        assert instancia.esperar(sinal, 500)
    finally:
        instancia.fechar(sinal)


def test_esperar_pid_posix_e_o_caminho_fora_do_windows(monkeypatch):
    from aurora_social import __main__ as principal
    chamadas = []
    monkeypatch.setattr(principal, "_esperar_pid_posix",
                        lambda pid, s: chamadas.append((pid, s)))
    monkeypatch.setattr(principal.sys, "platform", "linux")
    principal.esperar_processo(["--esperar-pid", "123"], 3)
    assert chamadas == [(123, 3)]


def test_tempo_ligado_le_proc_uptime_no_linux(monkeypatch):
    from unittest import mock
    from aurora_social import __main__ as principal
    monkeypatch.setattr(principal.sys, "platform", "linux")
    with mock.patch("builtins.open", mock.mock_open(read_data="123.5 0.0\n")):
        assert principal.tempo_ligado() == 123.5


def test_caixa_de_erro_no_linux_usa_wx_ou_stderr(monkeypatch, capsys):
    import types
    from aurora_social import __main__ as principal
    monkeypatch.setattr(principal.sys, "platform", "linux")
    chamadas = []

    class WxFalso(types.ModuleType):
        def __init__(self, app):
            super().__init__("wx")
            self.app = app
            self.OK = 1
            self.ICON_ERROR = 2
            self.MessageBox = lambda *a: chamadas.append(a)
            self.GetApp = lambda: self.app

    monkeypatch.setitem(sys.modules, "wx", WxFalso(object()))
    principal.caixa_de_erro("falha com app")
    assert chamadas and chamadas[0][0] == "falha com app"
    monkeypatch.setitem(sys.modules, "wx", WxFalso(None))
    principal.caixa_de_erro("falha sem app")
    assert "falha sem app" in capsys.readouterr().err


def test_deteccao_de_leitor_no_linux_via_atspi(monkeypatch):
    from aurora_social.nucleo import aparencia
    for nome in ("GTK_MODULES", "ACCESSIBILITY_ENABLED", "QT_ACCESSIBILITY",
                 "QT_LINUX_ACCESSIBILITY_ALWAYS_ON", "AT_SPI_BUS_ADDRESS"):
        monkeypatch.delenv(nome, raising=False)
    # Sem sinal de acessibilidade, nao liga o barramento (e nao importa gi).
    assert aparencia._leitor_atspi() is False
    # Com o aviso ligado, tenta AT-SPI; sem gi no Windows, devolve False sem
    # quebrar. No Linux com ORCA, o nome do app e encontrado no barramento.
    monkeypatch.setenv("GTK_MODULES", "gail:atk-bridge")
    assert aparencia._leitor_atspi() is False


def test_tipo_do_disco_linux_classifica_montagens(monkeypatch):
    from aurora_social.nucleo import saude_dados as sd
    monkeypatch.setattr(sd, "_montagem_de",
                        lambda p: ("/dev/sdb1", "/mnt/usb", "vfat"))
    monkeypatch.setattr(sd, "_disco_de_dispositivo",
                        lambda d: "sdb" if d.endswith("sdb1") else "")
    escritos = {}

    def ler(caminho, *a, **k):
        if caminho.endswith("/removable"):
            return _ArquivoFalso("1\n")
        raise OSError(caminho)

    monkeypatch.setattr("builtins.open", ler)
    assert sd.tipo_do_disco("/mnt/usb", sistema="linux") == sd.REMOVIVEL
    escritos["feito"] = True
    assert escritos["feito"]


class _ArquivoFalso:
    def __init__(self, texto):
        self.texto = texto

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.texto


def test_pasta_de_dados_linux_usa_xdg(monkeypatch, tmp_path):
    from aurora_social import config
    monkeypatch.setattr(config.sys, "platform", "linux")
    monkeypatch.delenv("AURORA_SOCIAL_DADOS", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert config.pasta_dados() == str(tmp_path / "aurora-social")
