# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Atualizar pelo proprio programa: baixar, conferir, extrair e trocar."""
import hashlib
import io
import os
import shutil
import subprocess
import time
import zipfile

import pytest

from aurora_social.nucleo import atualizacao as at
from aurora_social.nucleo import atualizador as au


def _zip(conteudo=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for nome, dados in (conteudo or {
                "Aurora Social/Aurora Social.exe": b"novo",
                "Aurora Social/aurora_social/x.txt": b"x"}).items():
            z.writestr(nome, dados)
    return buf.getvalue()


class Resp(io.BytesIO):
    def __init__(self, dados):
        super().__init__(dados)
        self.headers = {"Content-Length": str(len(dados))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _lanc(versao="2026.11.1.0"):
    nome = "Aurora.Social-%s.zip" % versao
    return at.Lancamento(
        versao, "", "p", False, nome,
        "https://github.com/ohackercego/aurora-social/releases/download/x/" + nome,
        "https://github.com/ohackercego/aurora-social/releases/download/x/"
        + nome + ".sha256", 10)


def _abrir_de(zip_bytes, hash_texto=None):
    h = hash_texto or "%s *x.zip\n" % hashlib.sha256(zip_bytes).hexdigest()

    def abrir(url, tempo=30):
        return Resp(h.encode() if url.endswith(".sha256") else zip_bytes)
    return abrir


def test_release_com_zip_e_hash_vira_lancamento_atualizavel():
    versao = "2026.11.1.0"
    nome = "Aurora.Social-%s.zip" % versao
    dados = [{"tag_name": versao, "assets": [
        {"name": nome, "browser_download_url": "https://github.com/z",
         "size": 7},
        {"name": nome + ".sha256", "browser_download_url": "https://github.com/h"}]}]
    lanc = at.mais_nova(dados)
    assert (lanc.nome_zip, lanc.url_zip, lanc.url_hash, lanc.tamanho) == (
        nome, "https://github.com/z", "https://github.com/h", 7)
    # nome fixo, o que o publicar.py passou a usar
    dados[0]["assets"] = [
        {"name": "Aurora.Social.zip", "browser_download_url": "https://github.com/z2"},
        {"name": "Aurora.Social.zip.sha256", "browser_download_url": "https://github.com/h2"}]
    assert at.mais_nova(dados).nome_zip == "Aurora.Social.zip"
    dados[0]["assets"] = [
        {"name": nome, "browser_download_url": "https://github.com/z",
         "size": 7},
        {"name": nome + ".sha256", "browser_download_url": "https://github.com/h"}]
    # sem o .sha256, nao atualiza sozinho
    del dados[0]["assets"][1]
    assert at.mais_nova(dados).url_zip == ""


def test_baixar_confere_o_hash(tmp_path):
    dados = _zip()
    caminho = au.baixar(_lanc(), str(tmp_path), abrir=_abrir_de(dados))
    assert open(caminho, "rb").read() == dados
    with pytest.raises(au.ErroAtualizacao):
        au.baixar(_lanc(), str(tmp_path), abrir=_abrir_de(
            dados, "0" * 64 + " *x\n"))
    assert not os.path.exists(caminho)
    with pytest.raises(au.ErroAtualizacao):
        au.baixar(_lanc(), str(tmp_path), abrir=_abrir_de(dados, "lixo"))


def test_baixar_recusa_endereco_que_nao_e_do_github(tmp_path):
    lanc = _lanc()
    lanc.url_zip = "https://exemplo.com/a.zip"
    with pytest.raises(au.ErroAtualizacao):
        au.baixar(lanc, str(tmp_path), abrir=_abrir_de(_zip()))
    lanc.url_zip = "http://github.com/a.zip"
    with pytest.raises(au.ErroAtualizacao):
        au.baixar(lanc, str(tmp_path), abrir=_abrir_de(_zip()))


def test_extrair_valida_o_conteudo(tmp_path):
    z = tmp_path / "a.zip"
    z.write_bytes(_zip())
    nova = au.extrair(str(z), str(tmp_path / "espera"))
    assert os.path.isfile(os.path.join(nova, "Aurora Social.exe"))
    z.write_bytes(_zip({"Aurora Social/outro.txt": b"x"}))
    with pytest.raises(au.ErroAtualizacao):
        au.extrair(str(z), str(tmp_path / "espera"))
    z.write_bytes(_zip({"Aurora Social/Aurora Social.exe": b"x",
                        "../fora.txt": b"x"}))
    with pytest.raises(au.ErroAtualizacao):
        au.extrair(str(z), str(tmp_path / "espera"))


def test_script_troca_a_pasta_e_mantem_os_dados(tmp_path):
    if os.name != "nt":
        pytest.skip("script do Windows")
    prog = tmp_path / "Aurora Social"
    (prog / "dados").mkdir(parents=True)
    (prog / "dados" / "conta.db").write_text("meus dados")
    (prog / "instalado.txt").write_text("sim")
    (prog / "Aurora Social.cmd").write_text("@echo velho")
    (prog / "so-na-velha.txt").write_text("x")
    espera = tmp_path / "Aurora Social.atualizacao"
    nova = espera / "Aurora Social"
    nova.mkdir(parents=True)
    # o "executavel" da nova grava um sinal para provar que foi aberto
    # (o `start` abre o .cmd num cmd /K: sem o exit a janela ficaria aberta)
    (nova / "Aurora Social.cmd").write_text(
        '@echo aberto> "%s"\r\n@exit\r\n' % (tmp_path / "sinal.txt"))
    script = au.aplicar(str(prog), str(nova), executavel="Aurora Social.cmd")
    assert os.path.isfile(script)
    for _ in range(100):
        if (tmp_path / "sinal.txt").exists():
            break
        time.sleep(0.2)
    assert (tmp_path / "sinal.txt").exists()
    assert (prog / "dados" / "conta.db").read_text() == "meus dados"
    assert (prog / "instalado.txt").exists()
    assert not (prog / "so-na-velha.txt").exists()
    assert (prog / "Aurora Social.cmd").read_text().startswith("@echo aberto")
    time.sleep(0.5)
    au.limpar_restos(str(prog))
    assert not espera.exists() and not (tmp_path / "Aurora Social.antiga").exists()


def test_baixar_pode_ser_cancelado_e_apaga_o_parcial(tmp_path):
    dados = _zip({"Aurora Social/Aurora Social.exe": b"x" * (3 << 20)})
    chamadas = []

    def cancelado():
        chamadas.append(1)
        return len(chamadas) >= 2           # desiste no segundo pedaco
    with pytest.raises(au.ErroAtualizacao) as e:
        au.baixar(_lanc(), str(tmp_path), abrir=_abrir_de(dados),
                  cancelado=cancelado)
    assert "cancelada" in str(e.value)
    assert not os.path.exists(tmp_path / "Aurora.Social.zip")


def test_extrair_informa_o_avanco(tmp_path):
    z = tmp_path / "a.zip"
    z.write_bytes(_zip())
    vistos = []
    au.extrair(str(z), str(tmp_path / "espera"),
               lambda feito, total: vistos.append((feito, total)))
    assert vistos[-1][0] == vistos[-1][1] == 2 and len(vistos) == 2


def test_script_avisa_quando_desiste_e_a_abertura_consome_o_aviso(tmp_path):
    prog = str(tmp_path / "Aurora Social")
    texto = au.montar_script(prog, str(tmp_path / "nova"))
    assert au.marca_de_falha(prog) in texto and "goto desistir" in texto
    assert not au.troca_falhou(prog)
    with open(au.marca_de_falha(prog), "w") as f:
        f.write("falhou")
    assert au.troca_falhou(prog)
    assert not au.troca_falhou(prog)


# ---------------------------------------------------- so o que mudou
import gzip  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402

SHA = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731


def _cenario(tmp_path, local, novo, tags):
    """`local`/`novo`: {caminho: bytes}; `tags`: {caminho: tag ou None}."""
    programa = tmp_path / "Aurora Social"
    for rel, dados in local.items():
        alvo = programa / rel
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(dados)
    arquivos, nuvem = {}, {}
    for rel, dados in novo.items():
        arquivos[rel] = {"sha256": SHA(dados), "tamanho": len(dados),
                         "gz": len(gzip.compress(dados)),
                         "tag": tags.get(rel)}
        nuvem[au.url_do_arquivo(tags.get(rel) or "x", SHA(dados))] = \
            gzip.compress(dados)
    lista = json.dumps({"versao": "2026.12.7.0",
                        "arquivos": arquivos}).encode()
    pedidos = []

    def abrir(url, tempo=30):
        pedidos.append(url)
        if url.endswith("arquivos.json"):
            return Resp(lista)
        if url in nuvem:
            return Resp(nuvem[url])
        raise OSError("404 " + url)
    lanc = _lanc("2026.12.7.0")
    lanc.url_arquivos = "https://github.com/x/arquivos.json"
    lanc.tamanho = 10_000_000
    return str(programa), lanc, abrir, pedidos


def test_baixa_so_o_que_mudou_e_copia_o_resto(tmp_path):
    mod = json.dumps({"modulos": []}).encode()
    local = {"Aurora Social.exe": b"velho", "_internal/a.dll": b"igual",
             "_internal/b.dll": b"velha", "modulos.json": mod,
             "dados/x.db": b"nao-entra"}
    novo = {"Aurora Social.exe": b"novo", "_internal/a.dll": b"igual",
            "_internal/b.dll": b"nova", "_internal/c.dll": b"c",
            "modulos.json": mod}
    tags = {"Aurora Social.exe": "2026.12.7.0", "_internal/b.dll": "2026.12.6.0",
            "_internal/c.dll": "2026.12.7.0"}
    programa, lanc, abrir, pedidos = _cenario(tmp_path, local, novo, tags)
    feitos, conferidos = [], []
    nova = au.baixar_diferencas(
        lanc, str(tmp_path / "espera"), programa,
        lambda f, t: feitos.append((f, t)), abrir=abrir,
        verificando=lambda f, t: conferidos.append((f, t)))
    assert conferidos and conferidos[-1][0] == conferidos[-1][1]
    for rel, dados in novo.items():
        assert (open(os.path.join(nova, *rel.split("/")), "rb").read()
                == dados)
    assert not os.path.exists(os.path.join(nova, "dados"))
    baixados = [p for p in pedidos if p.endswith(".gz")]
    assert len(baixados) == 3             # exe, b.dll, c.dll; a.dll copiada
    assert any("/2026.12.6.0/" in p for p in baixados)
    assert feitos and feitos[-1][0] == feitos[-1][1]


def test_sem_copia_na_nuvem_ou_sem_lista_usa_o_zip(tmp_path):
    mod = json.dumps({"modulos": []}).encode()
    novo = {"Aurora Social.exe": b"novo", "modulos.json": mod}
    programa, lanc, abrir, _ = _cenario(
        tmp_path, {"modulos.json": mod}, novo, {})      # tag null no exe
    with pytest.raises(au.UsarZip):
        au.baixar_diferencas(lanc, str(tmp_path / "e"), programa, abrir=abrir)
    assert not os.path.exists(str(tmp_path / "e"))
    lanc.url_arquivos = ""
    with pytest.raises(au.UsarZip):
        au.baixar_diferencas(lanc, str(tmp_path / "e"), programa, abrir=abrir)


def test_copia_que_nao_confere_cai_no_zip(tmp_path):
    mod = json.dumps({"modulos": []}).encode()
    novo = {"Aurora Social.exe": b"novo", "modulos.json": mod}
    programa, lanc, abrir, _ = _cenario(
        tmp_path, {"modulos.json": mod}, novo, {"Aurora Social.exe": "t"})
    ruim = abrir

    def abrir_ruim(url, tempo=30):
        if url.endswith(".gz") and "/t/" in url:
            return Resp(gzip.compress(b"adulterado"))
        return ruim(url, tempo)
    with pytest.raises(au.UsarZip):
        au.baixar_diferencas(lanc, str(tmp_path / "e"), programa,
                             abrir=abrir_ruim)


def test_cancelar_nao_cai_no_zip(tmp_path):
    mod = json.dumps({"modulos": []}).encode()
    novo = {"Aurora Social.exe": b"novo", "modulos.json": mod}
    programa, lanc, abrir, _ = _cenario(
        tmp_path, {"modulos.json": mod}, novo, {"Aurora Social.exe": "t"})
    with pytest.raises(au.ErroAtualizacao):
        au.baixar_diferencas(lanc, str(tmp_path / "e"), programa,
                             abrir=abrir, cancelado=lambda: True)


def test_modulo_nao_instalado_nao_e_baixado(tmp_path):
    mod = json.dumps({"modulos": [{"codigo": "telegram", "arquivos": [
        "_internal/tg.pyd"]}]}).encode()
    novo = {"Aurora Social.exe": b"novo", "modulos.json": mod,
            "_internal/tg.pyd": b"tg"}
    programa, lanc, abrir, pedidos = _cenario(
        tmp_path, {"modulos.json": mod, "modulos-instalados.txt": b"whatsapp\n"},
        novo, {"Aurora Social.exe": "t", "_internal/tg.pyd": "t"})
    nova = au.baixar_diferencas(lanc, str(tmp_path / "e"), programa,
                                abrir=abrir)
    assert not os.path.exists(os.path.join(nova, "_internal", "tg.pyd"))
    assert not any(SHA(b"tg") in p for p in pedidos)


def test_publicar_monta_arquivos_json_so_com_o_que_mudou(tmp_path):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "ferramentas"))
    import publicar
    zip_ = tmp_path / "Aurora.Social.zip"
    with zipfile.ZipFile(zip_, "w") as z:
        z.writestr("Aurora Social/Aurora Social.exe", b"novo")
        z.writestr("Aurora Social/_internal/a.dll", b"igual")
    anteriores = {"_internal/a.dll": {"sha256": SHA(b"igual"), "tamanho": 5,
                                      "gz": 0, "tag": "2026.12.6.0"},
                  "Aurora Social.exe": {"sha256": SHA(b"velho"), "tamanho": 5,
                                   "gz": 0, "tag": None}}
    caminho, copias = publicar.montar_arquivos(
        str(zip_), "2026.12.7.0", str(tmp_path), anteriores)
    lista = json.load(open(caminho))["arquivos"]
    assert lista["_internal/a.dll"]["tag"] == "2026.12.6.0"
    assert lista["Aurora Social.exe"]["tag"] == "2026.12.7.0"
    assert [os.path.basename(c) for c in copias] == [SHA(b"novo") + ".gz"]
    assert gzip.decompress(open(copias[0], "rb").read()) == b"novo"
    # primeira vez, sem Release anterior: tudo so no zip
    caminho, copias = publicar.montar_arquivos(
        str(zip_), "2026.12.7.0", str(tmp_path), {})
    assert copias == []
    assert all(v["tag"] is None for v in
               json.load(open(caminho))["arquivos"].values())


def test_pasta_montada_so_com_diferencas_passa_no_validador_de_copia_oficial(
        tmp_path):
    """Com um modulo nao instalado, a pasta nova nao pode ser acusada de
    "copia nao oficial" (copia_oficial.diferencas) nem faltar nada."""
    from aurora_social.nucleo import copia_oficial as co
    mod = json.dumps({"modulos": [{"codigo": "telegram", "arquivos": [
        "_internal/tg.pyd"]}]}).encode()
    novo = {"Aurora Social.exe": b"novo", "modulos.json": mod,
            "_internal/a.dll": b"igual", "_internal/tg.pyd": b"tg"}
    programa, lanc, abrir, _ = _cenario(
        tmp_path, {"modulos.json": mod, "_internal/a.dll": b"igual",
                   "modulos-instalados.txt": b"whatsapp\n"},
        novo, {"Aurora Social.exe": "t", "_internal/tg.pyd": "t"})
    nova = au.baixar_diferencas(lanc, str(tmp_path / "e"), programa,
                                abrir=abrir)
    # o .bat move a lista de modulos instalados para a pasta nova
    shutil.copy2(os.path.join(programa, "modulos-instalados.txt"), nova)
    lista = {r: SHA(d) for r, d in novo.items()}
    assert co.diferencas(nova, lista) == []
    # e o arquivos.json bate com a lista do validador
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "ferramentas"))
    import publicar
    conf = tmp_path / "conf.txt"
    conf.write_text("".join("%s *%s\n" % (h, r) for r, h in lista.items()),
                    encoding="utf-8")
    json_ = tmp_path / "a.json"
    json_.write_text(json.dumps({"arquivos": {
        r: {"sha256": h} for r, h in lista.items()}}), encoding="utf-8")
    assert publicar.conferir_com_a_lista_oficial(str(json_), str(conf)) == []
    lista["Aurora Social.exe"] = SHA(b"outro")
    conf.write_text("".join("%s *%s\n" % (h, r) for r, h in lista.items()),
                    encoding="utf-8")
    assert publicar.conferir_com_a_lista_oficial(
        str(json_), str(conf)) == ["Aurora Social.exe"]


def test_linux_aplicar_gera_script_sh_com_elevacao(tmp_path, monkeypatch):
    """No Linux o atualizador troca a pasta (como o Windows) por um .sh, e
    só o mv precisa de pkexec/sudo — o caminho do Windows (cmd/.bat) não."""
    monkeypatch.setattr(au.plataforma, "LINUX", True)
    monkeypatch.setattr(au.plataforma, "elevacao",
                        lambda cmd, grafica=True: ["pkexec"] + list(cmd))
    chamadas = []
    monkeypatch.setattr(au.subprocess, "Popen",
                        lambda *a, **k: chamadas.append((a, k)))
    nova = tmp_path / "nova"
    nova.mkdir()
    script = au.aplicar("/usr/lib/aurora-social", str(nova))
    assert script.endswith("atualizar-aurora.sh")
    texto = open(script, encoding="utf-8").read()
    assert "pkexec mv" in texto
    assert "apt install" not in texto
    assert "aurora-social.antiga" in texto
    assert "pgrep -f aurora-social" in texto
    assert "@echo off" not in texto
    args, kwargs = chamadas[0]
    assert args[0][0] == "sh"
    assert kwargs["start_new_session"] is True


def test_linux_pasta_de_espera_fica_no_temp_nao_em_usr_lib(monkeypatch, tmp_path):
    """O programa no Linux vive em /usr/lib (root): baixar o .deb ao lado
    dele dá Errno 13. A espera da atualização tem de ficar no temporário."""
    monkeypatch.setattr(au.plataforma, "LINUX", True)
    monkeypatch.setattr(au.tempfile, "gettempdir", lambda: str(tmp_path))
    espera = au.pasta_de_espera("/usr/lib/aurora-social")
    assert espera == str(tmp_path / "aurora-social.atualizacao")
    assert "/usr/lib" not in espera
