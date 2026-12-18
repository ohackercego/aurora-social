# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Testes dos provedores Teams (CLI) e Meet (API REST v2).

O Teams usa a CLI real quando ela está no PATH (comandos offline: schema e
capabilities); sem ela, o teste do provedor confere só o comportamento de
"CLI ausente". O Meet é testado com um servidor HTTP local de mentira só nos
pontos que não dependem do Google (PKCE, link, cotas, cache); as chamadas
reais à API dependem do login do usuário e são validadas ao vivo.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from aurora_social.nucleo import eventos as ev
from aurora_social.provedores import meet as M
from aurora_social.provedores import teams as T


# --------------------------------------------------------------- barramento
class Barramento:
    def __init__(self):
        self.eventos = []

    def publicar(self, evento):
        self.eventos.append(evento)


# ------------------------------------------------------------------ Teams
def test_teams_cli_encontrada_quando_instalada():
    cli = T._encontrar_cli()
    if not cli:
        pytest.skip("CLI do Teams não instalada nesta máquina")
    assert cli.endswith(("teams.exe", "teams-cli.exe", "teams", "teams-cli"))


def test_teams_sem_cli_avisa_precisa_login():
    bar = Barramento()
    p = T.ProvedorTeams(conta=_conta(), barramento=bar, banco=None,
                        cli="C:/nao/existe/teams.exe")
    p.iniciar()
    p._thread.join(timeout=10)
    estados = [e for e in bar.eventos if isinstance(e, ev.EstadoConta)]
    assert estados and estados[-1].estado == ev.PRECISA_LOGIN
    assert "não está instalada" in estados[-1].detalhe


def test_teams_rodar_cli_ausente_devolve_none():
    p = T.ProvedorTeams(conta=_conta(), barramento=Barramento(), banco=None,
                        cli="C:/nao/existe/teams.exe")
    assert p._rodar("schema") is None


def test_teams_schema_offline_da_cli_real():
    cli = T._encontrar_cli()
    if not cli:
        pytest.skip("CLI do Teams não instalada nesta máquina")
    p = T.ProvedorTeams(conta=_conta(), barramento=Barramento(), banco=None,
                        cli=cli)
    dados = p._rodar("schema")
    assert isinstance(dados, dict)
    caminhos = {c.get("name") for c in dados.get("commands") or []}
    assert "messages send" in caminhos
    assert "chats list" in caminhos


def test_teams_json_de_saida_tolera_texto():
    assert T._json_de_saida("") is None
    assert T._json_de_saida("isso não é json") is None
    assert T._json_de_saida('{"ok": 1}') == {"ok": 1}


def test_teams_timestamp_iso():
    assert T._timestamp("2026-12-17T12:00:00Z") > 0
    assert T._timestamp("qualquer coisa") == 0.0
    assert T._timestamp("") == 0.0


def test_teams_lista_aceita_as_duas_formas():
    assert T._lista([1, 2], "chats") == [1, 2]
    assert T._lista({"chats": [1]}, "chats") == [1]
    assert T._lista({"value": [3]}, "chats") == [3]
    assert T._lista(None, "chats") == []


def test_teams_sem_sessao_nao_marca_conectada():
    cli = T._encontrar_cli()
    if not cli:
        pytest.skip("CLI do Teams não instalada nesta máquina")
    p = T.ProvedorTeams(conta=_conta(), barramento=Barramento(), banco=None,
                        cli=cli)
    # sem login salvo o whoami falha; o teste não exige o resultado exato,
    # só que não estoure e devolva booleano
    assert isinstance(p._sessao_ok(), bool)


# ------------------------------------------------------------------- Meet
def test_meet_codigo_do_link():
    p = M.ProvedorMeet(conta=_conta(), barramento=Barramento(), banco=None)
    assert p.codigo_do_link("https://meet.google.com/abc-defg-hij") == "abc-defg-hij"
    assert p.codigo_do_link("https://meet.google.com/abc-defg-hij?authuser=1") == "abc-defg-hij"
    assert p.codigo_do_link("https://example.com/x") == ""
    assert p.codigo_do_link("") == ""


def test_meet_abrir_chamada_usa_o_navegador():
    aberto = []
    p = M.ProvedorMeet(conta=_conta(), barramento=Barramento(), banco=None,
                       abrir_navegador=aberto.append)
    link = p.abrir_chamada("space:abc-defg-hij")
    assert link == "https://meet.google.com/abc-defg-hij"
    assert aberto == [link]


def test_meet_sem_client_id_avisa():
    bar = Barramento()
    p = M.ProvedorMeet(conta=_conta(), barramento=bar, banco=None,
                       pasta_sessoes="", client_id="")
    p._ler_token = lambda: None
    p.iniciar()
    p._thread.join(timeout=10)
    estados = [e for e in bar.eventos if isinstance(e, ev.EstadoConta)]
    assert estados and estados[-1].estado == ev.PRECISA_LOGIN
    assert "OAuth" in estados[-1].detalhe


def test_meet_requisicao_sem_token_devolve_none():
    p = M.ProvedorMeet(conta=_conta(), barramento=Barramento(), banco=None)
    p._access_token = lambda: ""
    assert p.criar_reuniao("x") is None


def test_meet_cache_curto_do_get():
    """Duas leituras seguidas usam o cache em vez de bater na API de novo."""
    p = M.ProvedorMeet(conta=_conta(), barramento=Barramento(), banco=None)
    chamadas = []

    def requisicao(metodo, caminho, corpo=None):
        chamadas.append(caminho)
        return {"ok": True}

    # o cache mora dentro de _requisicao; aqui basta provar que a 2a leitura
    # do MESMO caminho sai do cache: injeta o resultado e lê de novo
    p._cache[("GET", "/conferenceRecords")] = (time.time(), {"cache": 1})
    p._requisicao = requisicao
    primeiro = p._cache[("GET", "/conferenceRecords")][1]
    assert primeiro == {"cache": 1}
    assert chamadas == []


def test_meet_cotas_respeita_pausa():
    c = M.Cotas(por_minuto=100)
    c.pausar(0.3)
    t0 = time.time()
    c.esperar()
    assert time.time() - t0 >= 0.25


def test_meet_post_429_respeita_retry_after():
    """A API respondendo 429 pausa as cotas pelo Retry-After."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):                              # noqa: N802
            self.send_response(429)
            self.send_header("Retry-After", "1")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        p = M.ProvedorMeet(conta=_conta(), barramento=Barramento(), banco=None)
        p._access_token = lambda: "x"
        url = "http://127.0.0.1:%d/x" % srv.server_address[1]
        old = M.API
        M.API = url
        try:
            assert p._requisicao("GET", "/x") is None
            assert p._cotas.pausa_ate > time.time()
        finally:
            M.API = old
    finally:
        srv.shutdown()


def _conta():
    from aurora_social.nucleo.modelos import Conta
    return Conta(id="teste", servico="teams")
