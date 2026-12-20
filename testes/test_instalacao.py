# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Instalar a partir da copia portatil e criar copia portatil."""
import os
import sqlite3
import sys

import pytest

from aurora_social import config
from aurora_social.nucleo import instalacao as ins


@pytest.fixture
def mundo(tmp_path, monkeypatch):
    for nome in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        pasta = tmp_path / nome
        pasta.mkdir()
        monkeypatch.setenv(nome, str(pasta))
    monkeypatch.delenv("AURORA_SOCIAL_DADOS", raising=False)
    monkeypatch.setattr(ins, "_pasta_conhecida", lambda guid: None)
    prog = tmp_path / "portatil" / "Aurora Social"
    (prog / "aurora_social" / "sons").mkdir(parents=True)
    (prog / "Aurora Social.exe").write_bytes(b"exe")
    (prog / "aurora_social" / "sons" / "a.ogg").write_bytes(b"som")
    return tmp_path, str(prog)


def _sem_atalhos():
    feitos = []
    return feitos, (lambda lnk, alvo, pasta: feitos.append((lnk, alvo))), \
        (lambda destino: feitos.append(("registro", destino)))


def _dados_portateis(prog):
    dados = os.path.join(prog, "dados")
    os.makedirs(os.path.join(dados, "midias", "c"))
    os.makedirs(os.path.join(dados, "logs"))
    with open(os.path.join(dados, "logs", "x.log"), "w") as f:
        f.write("log")
    with open(os.path.join(dados, "midias", "c", "foto.jpg"), "w") as f:
        f.write("foto")
    con = sqlite3.connect(os.path.join(dados, "aurora_social.db"))
    con.execute("CREATE TABLE midias (caminho TEXT)")
    con.execute("INSERT INTO midias VALUES (?)",
                (os.path.join(dados, "midias", "c", "foto.jpg"),))
    con.commit()
    con.close()
    return dados


def test_modo(mundo):
    _, prog = mundo
    assert ins.modo(prog) == "portatil"
    assert ins.dados_portateis(prog) is None
    os.makedirs(os.path.join(prog, "dados"))
    assert ins.dados_portateis(prog) == os.path.join(prog, "dados")
    with open(os.path.join(prog, "instalado.txt"), "w") as f:
        f.write("x")
    assert ins.modo(prog) == "instalado"


def test_pasta_de_dados_portatil_so_no_executavel(mundo, monkeypatch):
    _, prog = mundo
    os.makedirs(os.path.join(prog, "dados"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", os.path.join(prog, "Aurora Social.exe"))
    assert config.pasta_dados() == os.path.join(prog, "dados")
    monkeypatch.setattr(sys, "frozen", False)
    assert config.pasta_dados() != os.path.join(prog, "dados")


def test_instalar_copia_marca_e_atalhos(mundo):
    tmp, prog = mundo
    os.makedirs(os.path.join(prog, "dados"))      # nao vai junto
    feitos, atalho, registro = _sem_atalhos()
    exe, avisos = ins.instalar(prog, atalho_menu=True, atalho_area=True,
                               fazer_atalho=atalho, registrar=registro)
    destino = os.path.dirname(exe)
    assert destino == os.path.join(str(tmp / "LOCALAPPDATA"), "Programs",
                                   "Aurora Social")
    assert avisos == []
    assert os.path.isfile(os.path.join(destino, "aurora_social", "sons", "a.ogg"))
    assert not os.path.exists(os.path.join(destino, "dados"))
    assert ins.modo(destino) == "instalado"
    assert len([f for f in feitos if f[0].endswith(".lnk")]) == 2
    assert ("registro", destino) in feitos
    # a copia de origem continua portatil e intacta
    assert ins.modo(prog) == "portatil"


def test_atalho_vai_para_a_area_de_trabalho_do_windows(mundo, monkeypatch):
    # a area de trabalho pode estar no OneDrive, fora de USERPROFILE\Desktop
    tmp, prog = mundo
    pastas = {ins.FOLDERID_DESKTOP: str(tmp / "OneDrive" / "Área de Trabalho"),
              ins.FOLDERID_PROGRAMS: str(tmp / "Programas")}
    monkeypatch.setattr(ins, "_pasta_conhecida", lambda guid: pastas[guid])
    feitos, atalho, registro = _sem_atalhos()
    ins.instalar(prog, atalho_menu=True, atalho_area=True,
                 fazer_atalho=atalho, registrar=registro)
    lnks = sorted(f[0] for f in feitos if f[0].endswith(".lnk"))
    assert lnks == [str(tmp / "OneDrive" / "Área de Trabalho" /
                        "Aurora Social.lnk"), str(tmp / "Programas" /
                                              "Aurora Social.lnk")]


def test_reinstalar_troca_sem_deixar_sobras(mundo):
    _, prog = mundo
    _, atalho, registro = _sem_atalhos()
    exe, _ = ins.instalar(prog, fazer_atalho=atalho, registrar=registro)
    destino = os.path.dirname(exe)
    with open(os.path.join(destino, "velho.txt"), "w") as f:
        f.write("x")
    ins.instalar(prog, fazer_atalho=atalho, registrar=registro)
    assert not os.path.exists(os.path.join(destino, "velho.txt"))
    pai = os.path.dirname(destino)
    assert sorted(os.listdir(pai)) == ["Aurora Social"]


def test_instalar_recusa_pasta_dentro_do_programa(mundo):
    _, prog = mundo
    with pytest.raises(ins.ErroInstalacao):
        ins.instalar(prog, os.path.join(prog, "dentro"))
    with pytest.raises(ins.ErroInstalacao):
        ins.instalar(prog, prog)


def test_instalar_levando_os_dados(mundo):
    tmp, prog = mundo
    dados = _dados_portateis(prog)
    # ja havia dados no computador: ficam guardados
    antigo = tmp / "APPDATA" / "Aurora Social"
    antigo.mkdir()
    (antigo / "config.json").write_text("{}")
    _, atalho, registro = _sem_atalhos()
    ins.instalar(prog, levar_dados_de=dados, fazer_atalho=atalho,
                 registrar=registro)
    novo = str(antigo)
    assert os.path.isfile(os.path.join(novo, "midias", "c", "foto.jpg"))
    assert not os.path.exists(os.path.join(novo, "logs"))
    guardadas = [n for n in os.listdir(str(tmp / "APPDATA"))
                 if n.startswith("Aurora Social.antes-da-instalacao")]
    assert len(guardadas) == 1
    con = sqlite3.connect(os.path.join(novo, "aurora_social.db"))
    caminho = con.execute("SELECT caminho FROM midias").fetchone()[0]
    con.close()
    assert caminho == os.path.join(novo, "midias", "c", "foto.jpg")


def test_falha_no_atalho_vira_aviso(mundo):
    _, prog = mundo

    def ruim(lnk, alvo, pasta):
        raise ins.ErroInstalacao("sem atalho")
    _, _, registro = _sem_atalhos()
    exe, avisos = ins.instalar(prog, fazer_atalho=ruim, registrar=registro)
    assert os.path.isfile(exe) and avisos == ["sem atalho"]


def test_criar_portatil_vazia_e_com_dados(mundo):
    tmp, prog = mundo
    saida = str(tmp / "pendrive")
    os.makedirs(saida)
    alvo = ins.criar_portatil(prog, saida)
    assert os.path.isdir(os.path.join(alvo, "dados"))
    assert os.listdir(os.path.join(alvo, "dados")) == []
    assert ins.dados_portateis(alvo)
    with pytest.raises(ins.ErroInstalacao):       # ja existe e tem coisas
        ins.criar_portatil(prog, saida)
    # com dados: logs e temp ficam de fora, caminhos de midia acertados
    dados = _dados_portateis(prog)
    saida2 = str(tmp / "pendrive2")
    alvo2 = ins.criar_portatil(prog, saida2, levar_dados_de=dados)
    d2 = os.path.join(alvo2, "dados")
    assert os.path.isfile(os.path.join(d2, "midias", "c", "foto.jpg"))
    assert not os.path.exists(os.path.join(d2, "logs"))
    con = sqlite3.connect(os.path.join(d2, "aurora_social.db"))
    caminho = con.execute("SELECT caminho FROM midias").fetchone()[0]
    con.close()
    assert caminho == os.path.join(d2, "midias", "c", "foto.jpg")
    # a portatil nova nao carrega uma pasta dados da origem
    assert not os.path.exists(os.path.join(alvo2, "instalado.txt"))


def test_desinstalar_so_instalado(mundo):
    _, prog = mundo
    with pytest.raises(ins.ErroInstalacao):
        ins.desinstalar(prog)


# ---------------------------------------------------- backup ao desinstalar
class _Dialogo:
    def __init__(self, *a, **k):
        pass

    def ShowModal(self):
        return 5100

    def Destroy(self):
        pass

    def Pulse(self):
        pass


class JanelaFalsa:
    """No lugar da JanelaDeProgresso: guarda o que a tela mostraria."""
    criadas = []

    def __init__(self, pai, titulo, texto="", ao_cancelar=None, falar=None):
        self.titulo, self.passos, self.fechada = titulo, [], False
        JanelaFalsa.criadas.append(self)

    def mostrar(self):
        pass

    def atualizar(self, percentual=None, texto=None):
        self.passos.append((percentual, texto))

    def fechar(self):
        self.fechada = True


def _preparar_oferta(monkeypatch, tmp_path, resposta, salvar=True):
    from aurora_social.interface import backup as jb
    from aurora_social.interface import instalacao as ui
    destino = str(tmp_path / "saida.zip")

    class Arquivo(_Dialogo):
        def ShowModal(self):
            return 5100 if salvar else 5101

        def GetPath(self):
            return destino

    class DlgBackup(_Dialogo):
        senha = type("S", (), {"GetValue": lambda s: ""})()

        def partes(self):
            return ["configuracoes"]
    caixas = []
    monkeypatch.setattr(ui.wx, "MessageBox", lambda texto, *a, **k: (
        caixas.append(texto), resposta)[1], raising=False)
    for nome, valor in (("YES_NO", 10), ("YES", 2), ("CANCEL", 16),
                        ("ID_OK", 5100), ("ICON_QUESTION", 0),
                        ("ICON_WARNING", 0), ("ICON_INFORMATION", 0),
                        ("OK", 4), ("FD_SAVE", 0), ("FD_OVERWRITE_PROMPT", 0),
                        ("PD_APP_MODAL", 0)):
        monkeypatch.setattr(ui.wx, nome, valor, raising=False)
    monkeypatch.setattr(ui.wx, "FileDialog", Arquivo, raising=False)
    monkeypatch.setattr(ui, "JanelaDeProgresso", JanelaFalsa)
    monkeypatch.setattr(ui.wx, "MilliSleep", lambda ms: None, raising=False)
    monkeypatch.setattr(ui.wx, "YieldIfNeeded", lambda: None, raising=False)
    monkeypatch.setattr(jb, "DialogoBackup", DlgBackup)
    return ui, destino, caixas


def test_desinstalar_oferece_o_backup(mundo, monkeypatch, tmp_path):
    monkeypatch.setenv("AURORA_SOCIAL_DADOS", str(tmp_path / "dados"))
    os.makedirs(str(tmp_path / "dados"))
    ui, destino, caixas = _preparar_oferta(monkeypatch, tmp_path, 2)
    assert ui.oferecer_backup(None, {"contas": []}) is True
    assert os.path.isfile(destino)               # backup feito
    # Nao: segue sem backup; Cancelar: desiste da desinstalacao
    ui, destino2, _ = _preparar_oferta(monkeypatch, tmp_path, 8)
    assert ui.oferecer_backup(None, {}) is True
    ui, _, _ = _preparar_oferta(monkeypatch, tmp_path, 16)
    assert ui.oferecer_backup(None, {}) is False
    # Sim, mas desistiu de escolher onde salvar: nao desinstala
    ui, _, _ = _preparar_oferta(monkeypatch, tmp_path, 2, salvar=False)
    assert ui.oferecer_backup(None, {}) is False


def test_desinstalar_tira_atalhos_registro_e_pasta(mundo, monkeypatch):
    import time
    if os.name != "nt":
        pytest.skip("usa o cmd do Windows")
    tmp, prog = mundo
    lnk = tmp / "atalho.lnk"
    lnk.write_text("x")
    chamadas = []
    monkeypatch.setattr(ins, "_caminhos_dos_atalhos",
                        lambda: (str(lnk), str(tmp / "nao-existe.lnk")))
    monkeypatch.setattr(ins, "_desregistrar", lambda: chamadas.append(1))
    # nada de mexer no registro de verdade de quem roda os testes
    from aurora_social.nucleo import protocolos
    monkeypatch.setattr(protocolos, "remover", lambda: True)
    monkeypatch.setattr(ins, "_tirar_da_inicializacao", lambda p: None)
    # o resto que o programa espalha: sobras de atualizacao ao lado da pasta,
    # fotos de grupo no %temp% (versoes antigas), pasta do instalador
    import tempfile
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp / "temp"))
    espalhadas = [prog + ".atualizacao", prog + ".antiga", prog + ".nova",
                  str(tmp / "temp" / "Aurora Social-fotos"),
                  str(tmp / "LOCALAPPDATA" / "Aurora Social-instalador")]
    for p in espalhadas:
        os.makedirs(os.path.join(p, "sub"))
    with open(prog + ".nao-atualizou", "w") as f:
        f.write("falhou")
    vizinho = tmp / "portatil" / "OutroPrograma"
    vizinho.mkdir()
    dados = tmp / "dados-a-apagar"
    dados.mkdir()
    (dados / "a.db").write_text("x")
    with open(os.path.join(prog, "instalado.txt"), "w") as f:
        f.write("sim")
    # um arquivo aberto (o log do programa que ainda esta fechando) segura a
    # pasta de dados: ela sai depois, junto com a do programa
    aberto = open(str(dados / "aurora_social.log"), "w")
    ins.desinstalar(prog, apagar_dados=True, dados=str(dados))
    assert not lnk.exists() and chamadas == [1]
    assert dados.exists()
    aberto.close()
    for _ in range(150):                  # as pastas saem em segundo plano
        if not os.path.exists(prog) and not dados.exists():
            break
        time.sleep(0.2)
    assert not os.path.exists(prog) and not dados.exists()
    assert not [p for p in espalhadas if os.path.exists(p)]
    assert not os.path.exists(prog + ".nao-atualizou")
    assert vizinho.exists()                     # o que nao e dele fica


def test_reiniciar_espera_o_processo_antigo(monkeypatch):
    """A abertura nova espera a antiga terminar; sem isso ela a achava ainda
    aberta (na bandeja) e so a mostrava de novo, sem o backup restaurado."""
    import subprocess
    import time
    if os.name != "nt":
        pytest.skip("Windows")
    from aurora_social import __main__ as m
    filho = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(1.5)"])
    inicio = time.monotonic()
    m.esperar_processo(["--esperar-pid", str(filho.pid)])
    assert time.monotonic() - inicio >= 1 and filho.poll() is not None
    m.esperar_processo([])                       # sem o argumento: segue
    m.esperar_processo(["--esperar-pid", "x"])   # argumento ruim: segue


# ----------------------------------------------------- barra de progresso
def test_faixa_leva_o_avanco_de_uma_etapa_para_a_faixa_do_total():
    vistos = []
    f = ins.faixa(lambda pct, texto="": vistos.append((pct, texto)), 40, 100)
    f(0, "a")
    f(50, "b")
    f(100, "c")
    f(None, "d")
    assert vistos == [(40, "a"), (70, "b"), (100, "c"), (None, "d")]
    assert ins.faixa(None, 0, 10) is None


def test_instalar_e_criar_portatil_informam_o_avanco(mundo):
    tmp, prog = mundo
    dados = _dados_portateis(prog)
    _, atalho, registro = _sem_atalhos()
    vistos = []
    ins.instalar(prog, levar_dados_de=dados, fazer_atalho=atalho,
                 registrar=registro,
                 progresso=lambda pct, texto="": vistos.append((pct, texto)))
    pcts = [p for p, _ in vistos if p is not None]
    assert pcts == sorted(pcts) and pcts[0] == 0 and pcts[-1] == 100
    assert any(p and 0 < p < 60 for p in pcts)          # copiou o programa
    textos = {t for _, t in vistos}
    assert {"Copiando o programa", "Levando os dados",
            "Criando os atalhos", "Instalado"} <= textos
    vistos.clear()
    ins.criar_portatil(prog, str(tmp / "pen"), levar_dados_de=dados,
                       progresso=lambda pct, texto="": vistos.append(
                           (pct, texto)))
    pcts = [p for p, _ in vistos if p is not None]
    assert pcts == sorted(pcts) and pcts[0] == 0
    assert {"Copiando o programa", "Copiando os dados"} <= \
        {t for _, t in vistos}


def test_extrair_pacote_informa_o_avanco(mundo, tmp_path):
    import zipfile
    zip_ = tmp_path / "pacote.zip"
    with zipfile.ZipFile(zip_, "w") as z:
        z.writestr("Aurora Social/Aurora Social.exe", b"x")
        for i in range(4):
            z.writestr("Aurora Social/dados%d.txt" % i, b"y")
    vistos = []
    with ins.extrair_pacote(str(zip_), lambda pct, t: vistos.append(pct)) \
            as pasta:
        assert os.path.isfile(os.path.join(pasta, "Aurora Social.exe"))
    assert vistos == sorted(vistos) and vistos[-1] == 100


def test_renovar_registro_poe_a_versao_atual_no_desinstalador(
        tmp_path, monkeypatch):
    """Atualizar pela janela troca os arquivos mas o desinstalador seguia
    mostrando a versao de quando se instalou (2026.11.18.0 com a 23.0)."""
    import sys
    import types
    from aurora_social.nucleo import instalacao as ins
    gravado = {"DisplayVersion": "2026.11.18.0",
               "InstallLocation": str(tmp_path)}

    class Chave:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=1, KEY_QUERY_VALUE=1, KEY_SET_VALUE=2, REG_SZ=1,
        OpenKey=lambda *a, **k: Chave(),
        QueryValueEx=lambda k, nome: (gravado[nome], 1),
        SetValueEx=lambda k, nome, r, t, v: gravado.__setitem__(nome, v))
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(ins.sys, "platform", "win32")
    (tmp_path / "instalado.txt").write_text("x")
    assert ins.renovar_registro(str(tmp_path)) is True
    assert gravado["DisplayVersion"] == ins.VERSAO
    assert gravado["UninstallString"].endswith("--desinstalar")
    assert ins.renovar_registro(str(tmp_path)) is False     # ja em dia
    portatil = tmp_path / "portatil"
    portatil.mkdir()
    assert ins.renovar_registro(str(portatil)) is False     # nao instalado


# ------------------------------------------------------------------ Linux
@pytest.fixture
def linux(monkeypatch, tmp_path):
    """Simula Linux dentro da suíte que roda no Windows."""
    monkeypatch.setattr(ins.plataforma, "LINUX", True)
    casa = tmp_path / "home"
    casa.mkdir()
    monkeypatch.setenv("HOME", str(casa))
    monkeypatch.setenv("USERPROFILE", str(casa))
    for nome in ("APPDATA", "LOCALAPPDATA", "AURORA_SOCIAL_DADOS",
                 "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_DESKTOP_DIR",
                 "USERNAME", "USER"):
        monkeypatch.delenv(nome, raising=False)
    return casa


def test_linux_dados_seguem_xdg_e_atalhos_sao_desktop(linux, monkeypatch):
    compartilhado = linux / ".local" / "share"
    (compartilhado / "aurora-social").mkdir(parents=True)
    assert ins.dados_do_computador() == str(compartilhado / "aurora-social")
    monkeypatch.setenv("XDG_DATA_HOME", str(compartilhado))
    assert ins.dados_do_computador() == str(compartilhado / "aurora-social")
    area = linux / "MinhaArea"
    monkeypatch.setenv("XDG_DESKTOP_DIR", str(area))
    menu, na_area = ins._caminhos_dos_atalhos()
    assert menu == str(compartilhado / "applications" /
                       "Aurora Social.desktop")
    assert na_area == str(area / "Aurora Social.desktop")
    ins._atalho(na_area, "/usr/bin/aurora-social", "/usr/lib/aurora-social")
    texto = open(na_area, encoding="utf-8").read()
    assert "[Desktop Entry]" in texto and "Exec=" in texto
    assert "Name=Aurora Social" in texto
    assert "Path=/usr/lib/aurora-social" in texto


def test_linux_usa_pasta_legada_quando_nao_ha_xdg(linux):
    legado = linux / "Aurora Social"
    legado.mkdir()
    assert ins.dados_do_computador() == str(legado)
    novo = linux / ".local" / "share" / "aurora-social"
    novo.mkdir(parents=True)
    assert ins.dados_do_computador() == str(novo)


def test_linux_registro_do_desinstalador_e_dpkg(linux, monkeypatch, caplog):
    import logging
    import sys
    import types

    caplog.set_level(logging.INFO, logger="aurora_social.instalacao")

    def nao_usar(*a, **k):
        raise AssertionError("winreg não pode ser usado no Linux")

    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        CreateKeyEx=nao_usar, DeleteKey=nao_usar))
    ins._registrar("/tmp/qualquer")
    ins._desregistrar()
    assert ins.renovar_registro("/tmp/qualquer") is False
    assert "dpkg" in caplog.text


def test_linux_apagar_depois_gera_script_sh(linux, monkeypatch, tmp_path):
    chamadas = []
    monkeypatch.setattr(ins.subprocess, "Popen",
                        lambda *a, **k: chamadas.append((a, k)))
    monkeypatch.setattr(ins.tempfile, "gettempdir", lambda: str(tmp_path))
    pasta = tmp_path / "pasta com espaço"
    arquivo = tmp_path / "arquivo.log"
    ins._apagar_depois([str(pasta)], [str(arquivo)])
    args, kwargs = chamadas[0]
    assert args[0][0] == "sh"
    script = args[0][1]
    assert script.endswith(".sh")
    texto = open(script, encoding="utf-8").read()
    assert "rm -rf --" in texto and "rm -f --" in texto
    assert "pasta com espaço" in texto
    assert kwargs["start_new_session"] is True


def test_linux_remover_pacote_deb(linux, monkeypatch):
    cmds = []

    class Resultado:
        returncode = 0
        stderr = ""

    monkeypatch.setattr(ins.subprocess, "run", lambda cmd, **k: (
        cmds.append(cmd), Resultado())[1])
    monkeypatch.setattr(ins.plataforma, "elevacao",
                        lambda cmd: ["pkexec"] + list(cmd))
    dados = linux / ".local" / "share" / "aurora-social" / "logs"
    dados.mkdir(parents=True)
    (dados / "x.log").write_text("x")
    assert ins.desinstalar_deb(apagar_dados=True) is True
    assert cmds == [["pkexec", "apt", "remove", "-y",
                     "aurora-social"]]
    assert not linux.joinpath(".local", "share", "aurora-social").exists()


def test_linux_protocolos_escrevem_desktop_e_nao_roubam_o_padrao(
        linux, monkeypatch):
    from aurora_social.nucleo import protocolos as pr
    monkeypatch.setattr(pr.plataforma, "LINUX", True)
    base = linux / ".local" / "share"
    monkeypatch.setenv("XDG_DATA_HOME", str(base))
    chamadas = []

    class Resposta:
        def __init__(self, saida=""):
            self.stdout = saida
            self.returncode = 0
            self.stderr = ""

    def run(cmd, **k):
        chamadas.append(cmd)
        return Resposta()

    monkeypatch.setattr(pr.subprocess, "run", run)
    assert pr.registrar(linha='"/opt/aurora/aurora-social" --link "%1"') is True
    desktop = base / "applications" / "Aurora Social.desktop"
    texto = desktop.read_text(encoding="utf-8")
    assert "MimeType=x-scheme-handler/tg;x-scheme-handler/whatsapp;" in texto
    assert "Exec=" in texto and "%u" in texto
    assert [c for c in chamadas if c[:2] == ["xdg-mime", "default"]]

    chamadas.clear()

    def run_com_dono(cmd, **k):
        chamadas.append(cmd)
        return Resposta("firefox.desktop\n" if cmd[:2] ==
                        ["xdg-mime", "query"] else "")

    monkeypatch.setattr(pr.subprocess, "run", run_com_dono)
    assert pr.registrar(linha='"/opt/aurora/aurora-social" --link "%1"') is True
    assert not [c for c in chamadas if c[:2] == ["xdg-mime", "default"]]

    mimeapps = linux / ".config" / "mimeapps.list"
    mimeapps.parent.mkdir(parents=True, exist_ok=True)
    mimeapps.write_text(
        "[Default Applications]\n"
        "x-scheme-handler/tg=org.telegram.desktop\n"
        "x-scheme-handler/whatsapp=Aurora Social.desktop\n", encoding="utf-8")
    assert pr.remover() is True
    restante = mimeapps.read_text(encoding="utf-8")
    assert "org.telegram.desktop" in restante
    assert "Aurora Social.desktop" not in restante
    assert not desktop.exists()


def test_linux_abertura_ao_entrar_usa_autostart_xdg(linux, monkeypatch):
    from aurora_social.nucleo import inicializacao as ini
    monkeypatch.setattr(ini.plataforma, "LINUX", True)
    configdir = linux / ".config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(configdir))
    assert ini.ativado() is False
    assert ini.definir(True) is True
    caminho = configdir / "autostart" / "Aurora Social.desktop"
    assert caminho.is_file()
    assert "--segundo-plano" in caminho.read_text(encoding="utf-8")
    assert ini.ativado() is True
    assert "--segundo-plano" in ini.linha_atual()
    assert ini.definir(False) is True
    assert ini.ativado() is False


def test_linux_lista_navegadores_dos_desktop(linux, monkeypatch, tmp_path):
    from aurora_social.nucleo import navegadores as nav
    monkeypatch.setattr(nav.plataforma, "LINUX", True)
    apps = linux / ".local" / "share" / "applications"
    apps.mkdir(parents=True)
    # shlex.split é POSIX: o caminho do .desktop usa `/` mesmo no host Windows
    fogo = str(tmp_path / "firefox").replace("\\", "/")
    sem = str(tmp_path / "outro").replace("\\", "/")
    (tmp_path / "firefox").write_text("x")
    (tmp_path / "outro").write_text("x")
    (apps / "firefox.desktop").write_text(
        "[Desktop Entry]\nName=Firefox\nExec=%s %%u\n"
        "MimeType=text/html;x-scheme-handler/http;\n" % fogo,
        encoding="utf-8")
    (apps / "outro.desktop").write_text(
        "[Desktop Entry]\nName=AAA Navegador\nExec=%s\n"
        "MimeType=x-scheme-handler/http;\n" % sem, encoding="utf-8")
    (apps / "nao-navegador.desktop").write_text(
        "[Desktop Entry]\nName=PDF\nExec=%s\nMimeType=application/pdf;\n" %
        sem, encoding="utf-8")
    monkeypatch.setattr(nav.subprocess, "run", lambda *a, **k: type(
        "R", (), {"returncode": 0, "stdout": "firefox.desktop"})())
    assert nav.listar() == [("Firefox", str(fogo)),
                            ("AAA Navegador", str(sem))]


def test_checker_de_instancia_usa_o_usuario_no_linux(linux, monkeypatch):
    from aurora_social.interface import instalacao as ui
    monkeypatch.setattr(ui.getpass, "getuser", lambda: "juan")
    vistos = []

    class Checador:
        def __init__(self, nome, pasta):
            vistos.append((nome, pasta))

        def IsAnotherRunning(self):
            return True

    monkeypatch.setattr(ui.wx, "SingleInstanceChecker", Checador,
                        raising=False)
    assert ui.outro_aberto() is True
    assert vistos[0][0] == "Aurora Social-juan"
    monkeypatch.delattr(ui.wx, "SingleInstanceChecker", raising=False)
    assert ui.outro_aberto() is False


def test_linux_fluxo_instalar_aceita_o_retorno_do_deb(linux, monkeypatch):
    """instalar_deb() devolve só o exe; o fluxo esperava (exe, avisos)."""
    from aurora_social.interface import instalacao as ui

    class Dialogo:
        def __init__(self, *a, **k):
            pass

        def ShowModal(self):
            return ui.wx.ID_OK

        def resultado(self):
            return {"abrir": False}

        def Destroy(self):
            pass

    monkeypatch.setattr(ui, "DialogoInstalacao", Dialogo)
    monkeypatch.setattr(ui, "com_espera", lambda pai, titulo, trabalho: (
        trabalho(lambda pct, texto="": None), None))
    monkeypatch.setattr(ui.wx, "MessageBox", lambda *a, **k: None,
                        raising=False)
    monkeypatch.setattr(ins, "instalar_deb",
                        lambda **k: "/usr/bin/aurora-social")
    assert ui.fluxo_instalar(None) == ("/usr/bin/aurora-social", False)
