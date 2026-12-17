# SPDX-License-Identifier: GPL-3.0-or-later
"""Envio de relatos pela janela de Feedback."""
import io
import urllib.error

import pytest

from telezapp import VERSAO
from telezapp.nucleo import relatos as rl


class Resposta:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"ok": true}'


def test_contato_e_obrigatorio_e_descricao_so_sem_logs():
    assert rl.falta(" ", "algo", True) == "contato"
    assert rl.falta("a@b", " ", False) == "descricao"
    assert rl.falta("a@b", " ", True) == ""
    assert rl.falta("a@b", "algo", False) == ""


def test_contato_leva_a_via_e_confere_o_formato():
    assert rl.contato_de("whatsapp", "(21) 97742-5383") == (
        "WhatsApp: +5521977425383", "")
    assert rl.contato_de("whatsapp", "abc")[0] == ""
    # sem DDD (8 ou 9 digitos) nao vale: o link de conversa nao abriria
    assert rl.contato_de("whatsapp", "97742-5383")[0] == ""
    assert rl.contato_de("whatsapp", "977425383")[1]
    assert rl.contato_de("whatsapp", "5521977425383")[0] == (
        "WhatsApp: +5521977425383")
    assert rl.contato_de("whatsapp", "+351 912 345 678")[0] == (
        "WhatsApp: +351912345678")
    # Brasil: DDD + 8 ou 9 digitos; Portugal: 9 digitos com 9 ou 2 na frente
    assert rl.contato_de("whatsapp", "21 8888-7777")[0] == (
        "WhatsApp: +552188887777")
    assert rl.contato_de("whatsapp", "+55 21 99999-888")[1]      # falta 1
    assert rl.contato_de("whatsapp", "+55 21 899999-8888")[1]    # 9 faltando
    assert rl.contato_de("whatsapp", "+55 01 99999-8888")[1]     # DDD 01
    assert rl.contato_de("whatsapp", "+351 912 345 678")[1] == ""
    assert "Portugal" in rl.contato_de("whatsapp", "+351 12 345 678")[1]
    assert rl.contato_de("whatsapp", "+1 202 555 0143")[1] == ""
    assert rl.contato_de("email", "a@b.com") == ("E-mail: a@b.com", "")
    assert rl.contato_de("email", "a@b")[1]
    assert rl.contato_de("telegram", "fulano_1") == ("Telegram: @fulano_1", "")
    assert rl.contato_de("telegram", "@fulano_1")[0] == "Telegram: @fulano_1"
    assert rl.contato_de("telegram", "ab")[1]
    # Telegram nao aceita numero: so respondo a quem tem @usuario
    assert rl.contato_de("telegram", "21 99999-8888")[0] == ""
    assert "WhatsApp" in rl.contato_de("telegram", "+55 21 99999-8888")[1]
    assert [rl.via_de(x) for x in ("a@b.com", "21977425383", "@fulano")] == [
        "email", "whatsapp", "telegram"]


def test_logs_ficam_no_limite_e_guardam_o_fim(tmp_path):
    (tmp_path / "falha-nativa.log").write_bytes(b"queda\n")
    (tmp_path / "telezapp.log").write_bytes(b"velha\n" * 100 + b"ultima\n")
    (tmp_path / "telezapp.log.1").write_bytes(b"x" * 500)
    (tmp_path / "config.json").write_bytes(b"segredo")
    logs = dict(rl.juntar_logs(str(tmp_path), limite=100))
    assert logs["falha-nativa.log"] == b"queda\n"
    assert logs["telezapp.log"].endswith(b"ultima\n")
    assert logs["telezapp.log"].startswith(b"velha\n")       # sem linha cortada
    assert sum(map(len, logs.values())) <= 100
    assert "config.json" not in logs


def test_sem_arquivos_de_log_nada_e_anexado(tmp_path):
    assert rl.juntar_logs(str(tmp_path)) == []
    with pytest.raises(rl.ErroRelato):
        rl.enviar("problema", "", "a@b", " ", "", True, abrir=None,
                  pasta_logs=str(tmp_path))


def test_envio_com_logs_autoriza_e_preenche_a_descricao(tmp_path):
    (tmp_path / "telezapp.log").write_bytes("registro é\n".encode("utf-8"))
    pedidos = []
    rl.enviar("sugestao", "Ana é", "a@b", "", "hoje", True,
              abrir=lambda p, tempo: pedidos.append(p) or Resposta(),
              pasta_logs=str(tmp_path))
    pedido = pedidos[0]
    corpo = pedido.data.decode("utf-8")
    assert pedido.full_url == rl.ENDERECO
    assert pedido.get_header("User-agent") == "TeleZapp/" + VERSAO
    assert pedido.get_header("Origin") is None
    assert 'name="consentimento"\r\n\r\nsim' in corpo
    assert 'name="log"; filename="telezapp.log"' in corpo
    assert "registro é" in corpo and "Ana é" in corpo
    assert rl.SEM_DESCRICAO in corpo and VERSAO in corpo
    fronteira = pedido.get_header("Content-type").split("boundary=")[1]
    assert corpo.endswith("--%s--\r\n" % fronteira)


def test_envio_sem_logs_nao_le_a_pasta_nem_pede_autorizacao(tmp_path):
    (tmp_path / "telezapp.log").write_bytes(b"registro")
    pedidos = []
    rl.enviar("duvida", "", "a@b", "minha dúvida", "", False,
              abrir=lambda p, tempo: pedidos.append(p) or Resposta(),
              pasta_logs=str(tmp_path))
    corpo = pedidos[0].data.decode("utf-8")
    assert "registro" not in corpo and "consentimento" not in corpo


def test_erro_do_recebedor_e_da_rede_viram_frase():
    def recusa(pedido, tempo):
        raise urllib.error.HTTPError(
            "u", 429, "x", {}, io.BytesIO('{"erro": "Muitos envios."}'.encode()))

    def sem_rede(pedido, tempo):
        raise urllib.error.URLError("sem rede")
    with pytest.raises(rl.ErroRelato, match="Muitos envios"):
        rl.enviar("duvida", "", "a@b", "x", "", False, abrir=recusa)
    with pytest.raises(rl.ErroRelato, match="internet"):
        rl.enviar("duvida", "", "a@b", "x", "", False, abrir=sem_rede)


def test_relato_de_problema_exige_os_logs(tmp_path):
    assert rl.logs_obrigatorios("problema")
    assert not rl.logs_obrigatorios("sugestao")
    assert not rl.logs_obrigatorios("duvida")
    with pytest.raises(rl.ErroRelato, match="obrigat"):
        rl.enviar("problema", "", "a@b", "descrevi tudo", "", False,
                  abrir=None, pasta_logs=str(tmp_path))
    # com descricao, mas sem nenhum arquivo de log: tambem nao sai
    with pytest.raises(rl.ErroRelato, match="Não achei logs"):
        rl.enviar("problema", "", "a@b", "descrevi tudo", "", True,
                  abrir=None, pasta_logs=str(tmp_path))


def test_janela_desliga_o_envio_sem_logs_para_relato_de_problema(monkeypatch):
    import sys
    from testes import wx_falso
    monkeypatch.setitem(sys.modules, "wx", wx_falso)
    sys.modules.pop("telezapp.interface.relato", None)
    from telezapp.interface import relato as ir
    falas = []
    dlg = ir.DialogoRelato(None, falar=falas.append)
    # abre em "Relatar um problema": so com os logs
    assert dlg.sem_logs.IsEnabled() is False
    assert dlg.com_logs.IsEnabled() is not False
    assert ir.LOGS_OBRIGATORIOS in dlg.sobre.GetValue()
    dlg.tipo.SetSelection(1)                      # Sugerir algo
    dlg._ao_trocar_tipo(True)
    assert dlg.sem_logs.IsEnabled() is True
    assert ir.LOGS_OBRIGATORIOS not in dlg.sobre.GetValue()
    dlg.tipo.SetSelection(0)
    dlg._ao_trocar_tipo(True)
    assert falas[-1] == ir.LOGS_OBRIGATORIOS
    # o atalho do botao desligado nao enviar nada
    dlg.contato.SetValue("@fulano")
    dlg.descricao.SetValue("deu erro")
    avisos = []
    dlg._avisar = lambda t, i: avisos.append(t)
    dlg._enviar(False)
    assert avisos == [ir.LOGS_OBRIGATORIOS] and not dlg._enviando
    sys.modules.pop("telezapp.interface.relato", None)


def test_janela_preenche_o_contato_com_a_conta_do_programa(monkeypatch):
    import sys
    from testes import wx_falso
    monkeypatch.setitem(sys.modules, "wx", wx_falso)
    sys.modules.pop("telezapp.interface.relato", None)
    from telezapp.interface import relato as ir
    contas = {"whatsapp": [("Pessoal", "+5521977425383"),
                           ("Trabalho", "+5551988887777")],
              "telegram": [("Fulano", "@fulano_1")]}
    # sem contato guardado: entra o numero da primeira conta
    dlg = ir.DialogoRelato(None, via="whatsapp", contas=contas)
    assert dlg.contato.GetValue() == "+5521977425383"
    assert dlg.conta.GetSelection() == 1
    dlg.conta.SetSelection(2)
    dlg._ao_trocar_conta()
    assert dlg.contato.GetValue() == "+5551988887777"
    dlg.conta.SetSelection(0)
    dlg._ao_trocar_conta()
    assert dlg.contato.GetValue() == ""
    # trocar a via para Telegram traz o @usuario da conta
    dlg.via.SetSelection(0)
    dlg._ao_trocar_via()
    assert dlg.contato.GetValue() == "@fulano_1"
    # contato guardado de uma das contas: ela vem escolhida
    dlg = ir.DialogoRelato(None, contato="(51) 98888-7777", via="whatsapp",
                           contas=contas)
    assert dlg.conta.GetSelection() == 2
    dlg = ir.DialogoRelato(None, contato="@Fulano_1", via="telegram",
                           contas=contas)
    assert dlg.conta.GetSelection() == 1
    # contato guardado que nao e de nenhuma conta: fica como esta
    dlg = ir.DialogoRelato(None, contato="@outro_x", via="telegram",
                           contas=contas)
    assert dlg.conta.GetSelection() == 0
    assert dlg.contato.GetValue() == "@outro_x"
    # sem contas: nada e preenchido
    dlg = ir.DialogoRelato(None, via="whatsapp")
    assert dlg.contato.GetValue() == ""
