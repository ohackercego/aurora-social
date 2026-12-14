# SPDX-License-Identifier: GPL-3.0-or-later
"""Gravar chamadas: o gravador dos dois lados, o estado da chamada e o
caminho completo com uma ponte de mentira."""
import os
import struct

import pytest

from aurora_social import config
from aurora_social.midia import gravacao_chamada as gc
from aurora_social.nucleo import chamadas as ch
from aurora_social.nucleo import eventos as ev
from testes.test_chamadas_whatsapp import (  # noqa: F401
    CID, QUADRO, esperar, mundo, sem_eco_por_padrao)

N = 960


def quadro(valor):
    return struct.pack("<h", valor) * N


def ler(caminho):
    import soundfile as sf
    return sf.read(caminho, dtype="int16", always_2d=True)


def test_estereo_poe_voce_a_esquerda_e_a_outra_pessoa_a_direita(tmp_path):
    g = gc.GravadorDeChamada(str(tmp_path), "x", estereo=True, formato="wav")
    g.iniciar()
    g.outro(quadro(-200))
    g.meu(quadro(100))
    g.meu(quadro(300))          # a outra pessoa ainda nao mandou: silencio
    caminho = g.parar()
    dados, taxa = ler(caminho)
    assert taxa == gc.TAXA and dados.shape == (2 * N, 2)
    assert set(dados[:N, 0]) == {100} and set(dados[:N, 1]) == {-200}
    assert set(dados[N:, 0]) == {300} and set(dados[N:, 1]) == {0}


def test_mono_soma_as_duas_vozes_sem_estourar(tmp_path):
    g = gc.GravadorDeChamada(str(tmp_path), "x", estereo=False, formato="wav")
    g.iniciar()
    g.outro(quadro(30000))
    g.meu(quadro(30000))
    dados, _ = ler(g.parar())
    assert dados.shape == (N, 1) and set(dados[:, 0]) == {32767}


def test_acumulo_da_outra_pessoa_e_limitado(tmp_path):
    g = gc.GravadorDeChamada(str(tmp_path), "x", formato="wav")
    g.iniciar()
    for k in range(gc.MAXIMO_ESPERANDO + 10):
        g.outro(quadro(k + 1))
    g.meu(quadro(1))
    dados, _ = ler(g.parar())
    assert dados[0, 1] == 11          # os 10 mais antigos foram descartados


def test_sem_nada_gravado_nao_deixa_arquivo(tmp_path):
    g = gc.GravadorDeChamada(str(tmp_path), "x", formato="wav")
    g.iniciar()
    assert g.parar() == ""
    assert os.listdir(tmp_path) == []


def test_m4a_fica_pronto_e_o_temporario_some(tmp_path):
    g = gc.GravadorDeChamada(str(tmp_path), "Conversa", formato="m4a")
    g.iniciar()
    for _ in range(20):
        g.meu(quadro(1000))
        g.outro(quadro(-1000))
    caminho = g.parar()
    assert caminho.endswith("Conversa.m4a") and os.path.getsize(caminho) > 0
    assert os.listdir(tmp_path) == ["Conversa.m4a"]


def test_nome_do_arquivo_limpa_o_nome_e_nao_sobrescreve(tmp_path):
    nome = gc.nome_do_arquivo('Ana: "a/b"')
    assert nome.startswith("Chamada com Ana") and "/" not in nome \
        and '"' not in nome and ":" not in nome
    (tmp_path / "x.wav").write_bytes(b"1")
    assert gc.caminho_livre(str(tmp_path), "x", ".wav").endswith(
        "x (2).wav")


def test_opcoes_validas():
    assert gc.formato_valido("ogg") == "m4a" and gc.formato_valido("wav") == "wav"
    assert gc.canais_validos("x") == "estereo"


def test_opcoes_de_gravacao_usam_a_pasta_certa(tmp_path):
    cfg = config.Config(str(tmp_path / "c.json"))
    padrao = config.opcoes_de_gravacao_de_chamada(cfg)
    assert padrao["pasta"].endswith("gravacoes_de_chamadas")
    assert padrao["canais"] == "estereo" and padrao["formato"] == "m4a"
    cfg.set("pasta_salvar", str(tmp_path / "salvos"))
    assert config.opcoes_de_gravacao_de_chamada(cfg)["pasta"] == \
        str(tmp_path / "salvos")
    cfg.set("chamada_gravar_pasta", str(tmp_path / "chamadas"))
    assert config.opcoes_de_gravacao_de_chamada(cfg)["pasta"] == \
        str(tmp_path / "chamadas")


def test_gravar_comeca_desligado_e_os_bipes_sao_opcionais():
    opcoes = {o.chave: o for o in config.OPCOES}
    assert opcoes["chamada_gravar_bipes"].padrao is False
    assert opcoes["chamada_gravar_formato"].padrao == "m4a"
    assert opcoes["chamada_gravar_canais"].padrao == "estereo"


# ------------------------------------------------------------ o estado
def test_janela_da_chamada_oferece_gravar_so_a_quem_sabe():
    c = ch.Chamada("w", "cid", "Ana", True, ch.TOCANDO)
    assert ch.apresentar(c).botoes == (ch.ATENDER, ch.RECUSAR)
    c.suporta_gravar = True
    assert ch.apresentar(c).botoes == (ch.ATENDER, ch.ATENDER_GRAVAR,
                                       ch.RECUSAR)
    c.estado = ch.EM_CHAMADA
    botoes = ch.apresentar(c).botoes
    assert ch.GRAVAR in botoes and botoes.index(ch.SILENCIAR) < \
        botoes.index(ch.GRAVAR)
    assert "Gravando a chamada" not in ch.apresentar(c).fala
    c.gravando = True
    assert "Gravando a chamada" in ch.apresentar(c).fala
    assert ch.rotulo_gravar(c) == "Parar de &gravar a chamada"


# --------------------------------------------- da chamada ao arquivo
def test_chamada_gravada_do_comeco_ao_fim(mundo, tmp_path):
    v, ponte, bus, audio = mundo
    v.opcoes_de_gravacao = lambda: {"pasta": str(tmp_path),
                                    "canais": "estereo", "formato": "wav"}
    v.gravar_ao_conectar(CID)
    v.ligar(CID, "Mic A", "Saida A")
    assert esperar(lambda: ponte.ligadas)
    ponte.fila.put({"ev": "ready", "call": "C1"})
    assert esperar(lambda: any(
        isinstance(e, ev.EstadoChamada) and e.gravando for e in bus.eventos))
    assert all(e.suporta_gravar for e in bus.eventos
               if isinstance(e, ev.EstadoChamada))
    for _ in range(5):
        ponte.recebidos.put(quadro(500))
    assert esperar(lambda: ponte.recebidos.empty())
    assert esperar(lambda: v.ligacoes[CID].gravacao._quadros > 8)
    v.encerrar(CID)
    ponte.fila.put({"ev": "end", "call": "C1", "reason": "hangup"})
    assert esperar(lambda: any(isinstance(e, ev.GravacaoDeChamada)
                               for e in bus.eventos))
    pronta = [e for e in bus.eventos if isinstance(e, ev.GravacaoDeChamada)][0]
    assert pronta.erro == "" and pronta.caminho.endswith(".wav")
    dados, _ = ler(pronta.caminho)
    assert len(dados) > N and 500 in set(dados[:, 1])
    assert not any(e.gravando for e in bus.eventos[-1:]
                   if isinstance(e, ev.EstadoChamada))


def test_gravar_e_parar_durante_a_chamada(mundo, tmp_path):
    v, ponte, bus, audio = mundo
    v.opcoes_de_gravacao = lambda: {"pasta": str(tmp_path),
                                    "canais": "mono", "formato": "wav"}
    v.ligar(CID, "Mic A", "Saida A")
    assert esperar(lambda: ponte.ligadas)
    v.gravar(CID)                       # ainda chamando: ignorado
    assert v.ligacoes[CID].gravacao is None
    ponte.fila.put({"ev": "ready", "call": "C1"})
    assert esperar(lambda: (ch.EM_CHAMADA, "") in bus.estados())
    v.gravar(CID)
    assert v.ligacoes[CID].chamada.gravando is True
    assert esperar(lambda: v.ligacoes[CID].gravacao._quadros > 3)
    v.gravar(CID)
    assert v.ligacoes[CID].chamada.gravando is False
    assert esperar(lambda: any(isinstance(e, ev.GravacaoDeChamada)
                               for e in bus.eventos))
    assert len(os.listdir(tmp_path)) == 1


def test_sem_pasta_a_gravacao_avisa_e_a_chamada_segue(mundo):
    v, ponte, bus, audio = mundo
    v.opcoes_de_gravacao = lambda: {}
    v.ligar(CID, "Mic A", "Saida A")
    assert esperar(lambda: ponte.ligadas)
    ponte.fila.put({"ev": "ready", "call": "C1"})
    assert esperar(lambda: (ch.EM_CHAMADA, "") in bus.estados())
    v.gravar(CID)
    assert v.ligacoes[CID].gravacao is None
    assert any(isinstance(e, ev.Aviso) for e in bus.eventos)
    assert esperar(lambda: ponte.escritos > 2)
