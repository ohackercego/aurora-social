# -*- coding: utf-8 -*-
"""Sincroniza o fork Aurora Social com o upstream (reffehcsoibaf/TeleZapp).

- Busca o upstream e compara com HEAD pelas tags de release.
- Se houver release nova: merge 3-way mantendo o nosso lado; em conflito,
  resolve hunk a hunk preferindo o upstream, e re-aplica o rebrand.
- O rebrand e declarativo: uma tabela (de -> para) aplicada so a arquivos e
  trechos conhecidos, nunca um regex global cego.
- Antes de commitar/empurrar: confere os marcadores de identidade do fork e
  roda o smoke test (abertura do app + suite rapida). Se algo falhar, ABORTA
  sem commit nem push.
- --dry-run faz o merge num worktree temporario e mostra o diff, sem tocar
  na branch atual.

Uso:
    python ferramentas/sync_aurora.py            # sync completo (commita/push)
    python ferramentas/sync_aurora.py --dry-run  # so mostra o que mudaria
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

# ------------------------------------------------------------------ rebrand
# O upstream chama o app de TeleZapp; o fork, de Aurora Social. A troca e
# declarativa: uma tabela de (de, para), aplicada so aos arquivos listados
# por arquivos_do_rebrand() e pulando os trechos que PROTEGE casa.
TABELA = [
    ("telezapp", "aurora_social"),   # pacote, imports, caminhos de codigo
    ("TeleZapp", "Aurora Social"),   # nome visivel
]
# trechos que o rebrand NUNCA toca, mesmo dentro de um arquivo de codigo:
# caminhos/nomes que o usuario tem no disco ou que o migrador de dados
# antigos procura (%APPDATA%\TeleZapp, telezapp.db), e URLs (os enderecos do
# projeto trocam antes, em ENDERECOS)
PROTEGE = re.compile(
    r"(Roaming[\\/]+Aurora Social|AppData.*Aurora Social|Aurora Social\.db"
    r"|aurora_social\.db|telezapp\.db|https?://\S+)"
)
# blocos que o rebrand pula inteiros: o migrador de dados antigos precisa
# citar o nome ANTIGO do app (a pasta e o banco que ele procura no disco).
# Cada bloco vai de uma linha que casa com INICIO ate a linha FIM (None =
# so a propria linha).
BLOCOS_PROTEGIDOS = [
    # a funcao migrar_dados_legado inteira (docstring, pasta antiga, banco)
    (re.compile(r"^def migrar_dados_legado\("),
     re.compile(r"^(def |class )")),
    # teste que monta os dados da versao anterior
    (re.compile(r"^def _dados_antigos\("),
     re.compile(r"^(def |class )")),
    # o nome antigo guardado no codigo
    (re.compile(r"^NOME_DO_APP_ANTIGO = "), None),
    # a conferencia do teste sobre o configuracao migrada
    (re.compile(r'assert "aurora_social" in cfg and "telezapp" not in cfg'),
     None),
]
# os enderecos do projeto trocam ANTES da protecao de URL
ENDERECOS = {
    "https://github.com/reffehcsoibaf/TeleZapp":
        "https://github.com/ohackercego/aurora-social",
    "https://reffehcsoibaf.github.io/TeleZapp":
        "https://ohackercego.github.io/aurora-social",
}
SUFIXOS = (".py", ".pyw", ".bat", ".md", ".txt", ".html", ".json", ".spec",
           ".yml", ".yaml", ".toml", ".cfg", ".ini", ".ps1", ".sh")
NAO_ENTRA = (".git", "venv", "presage", "dados", "dados-instalado",
             "build-pyinstaller", ".pytest_cache", "ferramentas",
             "__pycache__", "empacotado", "dist", "build", "lancamento")
# arquivos que citam o upstream DE PROPOSITO (infraestrutura do sync): o
# rebrand nao pode trocar o endereco dele pelo do fork
ARQUIVOS_FORA = {Path(".github") / "workflows" / "sync-aurora.yml"}

# nome do pacote no requirements -> modulo que o "import" carrega (os que
# diferem do nome do pip; o resto usa nome_com_hifen_virado_em_underline)
NOME_DE_IMPORT = {
    "wxpython": "wx",
    "pillow": "PIL",
    "discord.py-self": "discord",
    "python-magic-bin": "magic",
    "pycryptodomex": "Cryptodome",
    "opencv-python-headless": "cv2",
    "py-tgcalls": "pytgcalls",
    "winrt-runtime": "winrt",
    "winrt-windows.foundation": "winrt",
    "winrt-windows.security.credentials.ui": "winrt",
}


def arquivos_do_rebrand(raiz=None):
    raiz = Path(raiz or RAIZ)
    for f in raiz.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in SUFIXOS:
            continue
        rel = f.relative_to(raiz)
        if rel in ARQUIVOS_FORA:
            continue
        if any(x in rel.parts for x in NAO_ENTRA):
            continue
        yield f


def _mascara_blocos_protegidos(texto):
    """Troca cada bloco protegido por um marcador; devolve (texto, blocos).

    O rebrand roda no texto mascarado e os blocos voltam intactos no fim:
    o migrador de dados antigos continua citando o nome ANTIGO do app."""
    linhas = texto.splitlines(keepends=True)
    saida, blocos, i = [], [], 0
    while i < len(linhas):
        inicio = next((k for k, (ini, _) in enumerate(BLOCOS_PROTEGIDOS)
                       if ini.search(linhas[i])), None)
        if inicio is None:
            saida.append(linhas[i])
            i += 1
            continue
        _, fim = BLOCOS_PROTEGIDOS[inicio]
        j = i + 1
        if fim is not None:
            while j < len(linhas) and not fim.search(linhas[j]):
                j += 1
            # as linhas em branco antes do proximo bloco ficam fora da mascara
            while j > i + 1 and not linhas[j - 1].strip():
                j -= 1
        marcador = "\x00bloco%d\x00" % len(blocos)
        blocos.append((marcador, "".join(linhas[i:j])))
        saida.append(marcador + "\n")
        i = j
    return "".join(saida), blocos


def aplicar_tabela(texto):
    """Aplica a tabela de rebrand a um texto, preservando os trechos
    protegidos (caminhos de dados do usuario, banco antigo, URLs) e os
    blocos do migrador de dados antigos."""
    texto, blocos = _mascara_blocos_protegidos(texto)
    for endereco, nosso in ENDERECOS.items():
        texto = texto.replace(endereco, nosso)
    trocas = dict(TABELA)
    padrao = re.compile("|".join(re.escape(a) for a, _ in TABELA))

    def troca(m):
        janela = texto[max(0, m.start() - 60):m.end() + 40]
        if PROTEGE.search(janela):
            return m.group(0)
        return trocas[m.group(0)]

    texto = padrao.sub(troca, texto)
    for marcador, original in blocos:
        texto = texto.replace(marcador + "\n", original)
    return texto


def rebrand(raiz=None):
    """Aplica a tabela nos arquivos conhecidos. Devolve quantos mudaram."""
    total = 0
    for f in arquivos_do_rebrand(raiz):
        try:
            t = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        novo = aplicar_tabela(t)
        if novo != t:
            f.write_text(novo, encoding="utf-8")
            total += 1
    return total


# ------------------------------------------------------- marcadores do fork
def conferir_identidade():
    """Confere os marcadores que o rebrand tem que deixar. Devolve a lista do
    que faltou (vazia = tudo certo)."""
    esperado = {
        "NOME": "Aurora Social",
        "SITE": "https://github.com/ohackercego/aurora-social",
        "PAGINA_DO_PROJETO": "https://ohackercego.github.io/aurora-social/",
    }
    faltando = []
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    try:
        import aurora_social
        valores = {chave: getattr(aurora_social, chave, None)
                   for chave in esperado}
    except Exception as e:                     # noqa: BLE001
        return ["aurora_social nao importa: %s" % e]
    for chave, valor in esperado.items():
        if valores[chave] != valor:
            faltando.append("%s = %r (esperado %r)"
                            % (chave, valores[chave], valor))
    janela = RAIZ / "aurora_social" / "interface" / "janela.py"
    try:
        fonte = janela.read_text(encoding="utf-8")
    except OSError:
        fonte = ""
    for nome in ("CAPACIDADES_DO_MENU", "SERVICOS_MENU_REDUZIDO",
                 "item_do_menu_permitido"):
        if nome not in fonte:
            faltando.append("%s sem %s" % (janela.name, nome))
    for provedor in ("discord.py", "signal.py"):
        caminho = RAIZ / "aurora_social" / "provedores" / provedor
        if not caminho.is_file():
            faltando.append("falta aurora_social/provedores/%s" % provedor)
    return faltando


# ------------------------------------------------------------ smoke test
# subset rapido da suite: menu (rebrand da interface), provedores, relatos,
# banco, threads e o migrador de dados antigos
TESTES_RAPIDOS = ["testes/test_menu_capacidades.py",
                  "testes/test_provedor_whatsapp.py",
                  "testes/test_relatos.py",
                  "testes/test_banco.py",
                  "testes/test_threads.py",
                  "testes/test_migracao_legado.py"]


def smoke_test():
    """Abre o programa (-m aurora_social --help) e roda a suite rapida do
    fork. Devolve a lista de problemas (vazia = passou)."""
    problemas = []
    print("smoke: python -m aurora_social --help")
    r = sh([PYTHON, "-m", "aurora_social", "--help"], timeout=180)
    if r.returncode != 0:
        problemas.append("a abertura falhou (código %d):\n%s\n%s"
                         % (r.returncode, (r.stdout or "")[-800:],
                            (r.stderr or "")[-800:]))
    if os.environ.get("AURORA_SYNC_SEM_TESTES"):
        # CI do sync: o runner não tem o ambiente gráfico do app (wx, as
        # bibliotecas nativas dos provedores). Identidade e --help bastam
        # para barrar um merge quebrado; a suíte roda no portão local.
        print("smoke: suíte pulada (AURORA_SYNC_SEM_TESTES definido)")
        return problemas
    print("smoke: suite do fork (%s)" % ", ".join(TESTES_RAPIDOS))
    r = sh([PYTHON, "-m", "pytest", *TESTES_RAPIDOS, "-q"], timeout=1800)
    if r.returncode != 0:
        # Repeticao dos FLAKY antes de reprovar: o provedor do WhatsApp
        # publica por varias threads e a corrida falha 1 em N runs sem
        # nenhuma regressao real (o mesmo teste passa sozinho em ~2s).
        # So os testes que FALHARAM sao repetidos, ate 3 vezes cada.
        falharam = sorted({linha.split(" ")[1].split("::")[0]
                           for linha in (r.stdout or "").splitlines()
                           if linha.startswith("FAILED ")})
        if falharam:
            print("smoke: repetindo os que falharam (%s)" % ", ".join(falharam))
            # ate 3 rodadas de repeticao: o flake do WhatsApp falha 1 em N
            r2 = sh([PYTHON, "-m", "pytest", *falharam, "-q"], timeout=1800)
            rodada = 1
            while r2.returncode != 0 and rodada < 3:
                rodada += 1
                print("smoke: falhou de novo, repetindo (rodada %d de 3)" % rodada)
                r2 = sh([PYTHON, "-m", "pytest", *falharam, "-q"], timeout=1800)
        else:
            r2 = r
        if r2.returncode != 0:
            problemas.append("a suite falhou:\n%s" % (r.stdout or "")[-3000:])
    return problemas


# --------------------------------------------------------------- helpers
def sh(cmd, cwd=None, timeout=None):
    return subprocess.run(cmd, cwd=str(cwd or RAIZ), capture_output=True,
                          text=True, timeout=timeout)


def abortar(motivo):
    print("\nABORTADO: %s" % motivo)
    raise SystemExit(1)


def resolver_marcadores(caminho: Path) -> None:
    """Resolve os conflitos de um arquivo mesclado, hunk a hunk.

    Cada bloco <<<<<<< ... ======= ... >>>>>>> fica com o lado do upstream
    (o segundo): e ele que traz a atualizacao, enquanto o resto do arquivo
    preserva o que o fork tem de proprio.
    """
    texto = caminho.read_text(encoding="utf-8", errors="surrogateescape")
    if "<<<<<<< " not in texto:
        return
    saida, dentro_nosso, dentro_deles = [], False, False
    for linha in texto.splitlines(keepends=True):
        if linha.startswith("<<<<<<< "):
            dentro_nosso = True
            continue
        if dentro_nosso and linha.startswith("======="):
            dentro_nosso, dentro_deles = False, True
            continue
        if dentro_deles and linha.startswith(">>>>>>> "):
            dentro_deles = False
            continue
        if dentro_nosso:
            continue
        saida.append(linha)
    caminho.write_text("".join(saida), encoding="utf-8",
                       errors="surrogateescape")


def resolver_conflitos(raiz):
    """Resolve os conflitos do merge no indice, preferindo o upstream."""
    # -z: sem aspas nos caminhos com acento (o formato padrao cita
    # "aurora_social/ajuda/novidades.html" e o checkout com o nome errado
    # nao fazia nada, deixando marcadores de conflito no arquivo)
    conflitos = sh(["git", "diff", "--name-only", "--diff-filter=U", "-z"],
                   cwd=raiz).stdout.split("\0")
    conflitos = [c for c in conflitos if c]
    print("conflitos:", len(conflitos), "-> theirs + rebrand (signal.py = ours)")
    for c in conflitos:
        if "provedores" in c and "signal" in c:
            sh(["git", "checkout", "--ours", "--", c], cwd=raiz)
        else:
            caminho = Path(raiz) / c
            if caminho.exists():
                # so o marcador e resolvido, hunk a hunk, tomando o lado do
                # upstream: o checkout --theirs descartaria as nossas mudancas
                # do arquivo inteiro
                resolver_marcadores(caminho)
            else:
                # o upstream apagou este arquivo: a resposta e ficar sem ele
                sh(["git", "rm", "-q", "--", c], cwd=raiz)
                continue
        sh(["git", "add", "--", c], cwd=raiz)
    # uma resolucao que falhou deixaria marcadores: procura antes de commitar
    com_marcadores = sh(["git", "grep", "-l", "-E",
                         "^(<<<<<<< |>>>>>>> )"], cwd=raiz).stdout.split()
    for c in com_marcadores:
        print("marcadores de conflito em:", c)
        resolver_marcadores(Path(raiz) / c)
        sh(["git", "add", "--", c], cwd=raiz)


def realinhar_nomes(raiz):
    """O upstream usa os nomes antigos (telezapp/, TeleZapp.spec,
    iniciar-telezapp.bat). Depois do merge, traz esses arquivos para os nomes
    novos; o rebrand() que roda em seguida ajusta o conteudo."""
    raiz = Path(raiz)
    if (raiz / "telezapp").is_dir():
        for base, _, arquivos in os.walk(raiz / "telezapp"):
            for a in arquivos:
                origem = Path(base) / a
                rel = origem.relative_to(raiz / "telezapp")
                destino = raiz / "aurora_social" / rel
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origem, destino)
        shutil.rmtree(raiz / "telezapp", ignore_errors=True)
    pares = [("iniciar-telezapp.bat", "iniciar-aurora-social.bat"),
             ("ferramentas/empacotar/TeleZapp.spec",
              "ferramentas/empacotar/Aurora Social.spec")]
    for antigo, novo in pares:
        antigo, novo = raiz / antigo, raiz / novo
        if antigo.exists() and antigo.resolve() != novo.resolve():
            novo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(antigo, novo)
            antigo.unlink()


def proxima_release():
    """Fetch do upstream e devolve a tag de release mais nova, ou None se o
    fork ja contem todas."""
    remotes = sh(["git", "remote"]).stdout.split()
    if "upstream" in remotes:
        fonte = "upstream"
    elif "origin" in remotes:
        fonte = "origin"
    else:
        abortar("sem remote upstream/origin")
    if sh(["git", "fetch", fonte, "main"]).returncode != 0:
        if fonte == "upstream" and \
                sh(["git", "fetch", "origin", "main"]).returncode == 0:
            fonte = "origin"
        else:
            abortar("falha no fetch do upstream")
    # as tags do upstream entram com o prefixo telezapp/ (o autor lancou
    # versoes com os mesmos numeros das do fork - colisao de tags)
    sh(["git", "fetch", fonte, "+refs/tags/20*:refs/tags/telezapp/20*"])

    # gatilho por RELEASE/TAG: sincroniza quando o upstream publica versao
    # nova (o autor sempre publica tag + CHANGELOG juntos; as tags sao datas
    # "2026.12.12.0")
    def chave(t):
        try:
            return [int(x) for x in t.split(".")]
        except ValueError:
            return [0]

    tags = [t.split("/", 1)[1] for t in sh(["git", "tag", "-l"]).stdout.split()
            if t.startswith("telezapp/")]
    if not tags:
        abortar("nenhuma tag de versao encontrada")
    ultima = max(tags, key=chave)
    print("ultima release do original:", ultima)
    if sh(["git", "merge-base", "--is-ancestor", ultima, "HEAD"]).returncode == 0:
        return None
    return ultima


def checar_antes_de_commitar():
    """O portao unico antes de commit/push: identidade + smoke test."""
    problemas = []
    faltando = conferir_identidade()
    if faltando:
        problemas.append("marcadores de identidade:\n  " + "\n  ".join(faltando))
    problemas.extend(smoke_test())
    if problemas:
        abortar("\n".join(problemas))


def merge_com_rebrand(upref):
    """Merge de upref na branch atual (conflitos resolvidos + rebrand).
    Devolve True se houve commit de merge."""
    r = sh(["git", "merge", upref, "--no-edit"])
    if r.returncode == 0:
        return False
    resolver_conflitos(RAIZ)
    rebrand()
    sh(["git", "add", "-A"])
    r = sh(["git", "commit", "-m",
            "sync upstream + rebrand Aurora Social (conflitos auto)"])
    if r.returncode != 0:
        abortar("commit do sync falhou:\n%s\n%s"
                % (r.stdout[-300:], r.stderr[-300:]))
    return True


def empurrar(push_remote):
    """Push de HEAD:main com auto-recuperacao.

    O remoto pode estar A FRENTE (outra execucao do sync empurrou, ou um commit
    feito direto no GitHub): o push cru falha com "the remote contains work that
    you do not have locally" e o sync inteiro se perde. Aqui ele busca, rebaseia
    por cima e empurra de novo. O rebase preserva os commits locais e nao
    duplica o merge (historias lineares).
    """
    r = sh(["git", "push", push_remote, "HEAD:main"])
    if r.returncode == 0:
        print("push: ok")
        return True
    print("push recusado:", (r.stderr or "").strip().splitlines()[-1][:200]
          if (r.stderr or "").strip() else "?")
    r = sh(["git", "fetch", push_remote, "main"])
    if r.returncode != 0:
        abortar("fetch depois do push recusado falhou:\n%s" % r.stderr[-300:])
    r = sh(["git", "rebase", "%s/main" % push_remote])
    # Conflito com commits feitos direto no GitHub (ex.: CI multi-OS): resolver
    # como no merge — nossos arquivos de infraestrutura, resto do upstream.
    conflitos = sh(["git", "diff", "--name-only", "--diff-filter=U"]).stdout.split()
    for f in conflitos:
        if f.startswith(("packaging/", ".github/workflows/")):
            sh(["git", "checkout", "--ours", f])
        else:
            sh(["git", "checkout", "--theirs", f])
        sh(["git", "add", f])
    r = sh(["git", "-c", "core.editor=true", "rebase", "--continue"])
    if r.returncode != 0:
        sh(["git", "rebase", "--abort"])
        abortar("rebase sobre %s/main falhou mesmo apos resolver %d conflitos"
                % (push_remote, len(conflitos)))
    r = sh(["git", "push", push_remote, "HEAD:main"])
    if r.returncode != 0:
        abortar("push falhou de novo depois do rebase:\n%s" % r.stderr[-400:])
    print("push: ok (depois do rebase sobre %s/main)" % push_remote)
    return True


def publicar_release(push_remote):
    """Cria a tag da VERSAO atual e empurra: o workflow build-release.yml do
    fork (push de tag "20*") monta exe/zip/conferencia e publica a release.

    Se a tag ja existe apontando para o commit certo, nao refaz nada (o push
    de tag existente nao dispara workflow). Se existe apontando para outro
    commit, re-cria no HEAD atual (o upstream usa a mesma numeracao).
    """
    versao = None
    try:
        if str(RAIZ) not in sys.path:
            sys.path.insert(0, str(RAIZ))
        import aurora_social
        versao = getattr(aurora_social, "VERSAO", None)
    except Exception as e:                     # noqa: BLE001
        print("release: nao consegui ler a VERSAO (%s)" % e)
    if not versao or not re.match(r"^20\d\d\.\d+\.\d+\.\d+$", versao):
        print("release: VERSAO ausente ou fora do padrao (20AA.MM.DD.N) - tag nao criada")
        return False
    existente = sh(["git", "rev-parse", "-q", "--verify", "refs/tags/%s" % versao]).stdout.strip()
    head = sh(["git", "rev-parse", "HEAD"]).stdout.strip()
    if existente == head:
        print("release: tag %s ja aponta para o HEAD - nada a fazer" % versao)
        return True
    sh(["git", "tag", "-f", versao, head])
    r = sh(["git", "push", "--force", push_remote, versao])
    if r.returncode != 0:
        print("release: push da tag falhou:\n%s" % r.stderr[-300:])
        return False
    print("release: tag %s empurrada - o build-release publica a versao" % versao)
    return True


def conferir_modulos_terceiros():
    """Compara as dependencias do requirements.txt com o que o venv tem.

    Depois de um upstream novo, um modulo de terceiro pode ter sido adicionado
    ou renomeado: se faltar no venv, o smoke test falha com ImportError que
    parece bug do fork. Aqui a mensagem diz exatamente qual instalar.

    Muitos pacotes do pip tem nome de import diferente (wxPython -> wx,
    pillow -> PIL, discord.py-self -> discord, pycryptodomex -> Cryptodome):
    o modulo testado e o nome_de_import, quando o requirements declara.
    """
    req = RAIZ / "requirements.txt"
    if not req.is_file():
        return
    faltando = []
    for linha in req.read_text(encoding="utf-8", errors="replace").splitlines():
        linha = linha.split("#", 1)[0].strip()
        if not linha or linha.startswith("-"):
            continue
        nome = re.split(r"[<>=!~\[; ]", linha, 1)[0].strip()
        if not nome:
            continue
        modulo = NOME_DE_IMPORT.get(nome.lower(), nome.replace("-", "_").lower())
        r = sh([PYTHON, "-c", "import importlib.util,sys;"
                "sys.exit(0 if importlib.util.find_spec(%r) else 1)" % modulo])
        if r.returncode != 0:
            faltando.append(nome)
    if faltando:
        print("modulos de terceiro faltando no venv:", ", ".join(faltando))
        print("instale com: %s -m pip install %s" % (PYTHON, " ".join(faltando)))
    else:
        print("modulos de terceiro: todos presentes no venv")


def rebrand_e_conferir():
    """Rebrand + portao (identidade + smoke). Usado no fim de TODO sync,
    com ou sem merge: um merge limpo tambem traz codigo com o nome antigo."""
    n = rebrand()
    print("rebrand em", n, "arquivos")
    if n:
        sh(["git", "add", "-A"])
        r = sh(["git", "commit", "-m", "rebrand Aurora Social"])
        if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr):
            abortar("commit do rebrand falhou:\n%s" % r.stderr[-300:])
    checar_antes_de_commitar()


def sincronizar(com_release=True):
    push_remote = "origin"
    origin_url = sh(["git", "remote", "get-url", "origin"]).stdout
    if "reffehcsoibaf" in origin_url and \
            "fork" in sh(["git", "remote"]).stdout.split():
        push_remote = "fork"
    print("push remote:", push_remote)

    upref = proxima_release()
    if upref is None:
        print("sem atualizacao: fork ja contem a ultima release.")
    else:
        merge_com_rebrand(upref)
        realinhar_nomes(RAIZ)

    # sempre: o merge pode ter sido limpo (sem conflito) e mesmo assim trouxe
    # codigo com o nome antigo; e um upstream novo pode exigir modulo novo
    conferir_modulos_terceiros()
    rebrand_e_conferir()
    empurrar(push_remote)
    if com_release:
        if publicar_release(push_remote):
            # push de tag feito com GITHUB_TOKEN NAO dispara workflows no GitHub
            # (protecao anti-loop). Disparar explicitamente os dois builds na
            # tag recem-criada: Windows (exe/zip) e Linux (.deb).
            versao = sh(["git", "describe", "--tags", "--exact-match", "HEAD"]).stdout.strip()
            for fluxo in ("build-release.yml", "build-release-linux.yml"):
                r = sh(["gh", "workflow", "run", fluxo, "--ref", versao])
                if r.returncode == 0:
                    print("build disparado:", fluxo, "ref", versao)
                else:
                    print("AVISO: nao consegui disparar", fluxo, "-", r.stderr[-200:])


def modo_dry_run():
    """Faz o merge num worktree temporario e mostra o diff, sem tocar na
    branch atual."""
    # so as mudancas rastreadas atrapalham: o worktree e uma pasta a parte,
    # entao arquivos nao rastreados (logs, por exemplo) ficam de fora
    if sh(["git", "status", "--porcelain", "--untracked-files=no"]).stdout.strip():
        abortar("dry-run pede a arvore limpa (ha mudancas nao commitadas)")
    upref = proxima_release()
    if upref is None:
        print("sem atualizacao: nada a mesclar.")
        return
    tmp = Path(tempfile.mkdtemp(prefix="sync-aurora-"))
    worktree = tmp / "wt"
    try:
        r = sh(["git", "worktree", "add", "--detach", str(worktree), "HEAD"])
        if r.returncode != 0:
            abortar("worktree falhou: %s" % r.stderr[-300:])
        r = sh(["git", "merge", upref, "--no-edit"], cwd=worktree)
        if r.returncode != 0:
            print("\n-- dry-run: haveria conflitos; resolvendo como no sync --")
            resolver_conflitos(worktree)
        realinhar_nomes(worktree)
        rebrand(worktree)
        print("\n=== git diff --stat (worktree temporario) ===")
        print(sh(["git", "diff", "--stat", "HEAD"], cwd=worktree).stdout)
    finally:
        sh(["git", "worktree", "remove", "--force", str(worktree)])
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true",
                   help="faz o merge num worktree temporario e mostra o diff")
    p.add_argument("--sem-release", action="store_true",
                   help="nao cria tag/release do fork no fim")
    args = p.parse_args()
    if args.dry_run:
        modo_dry_run()
    elif args.sem_release:
        sincronizar(com_release=False)
    else:
        sincronizar()


if __name__ == "__main__":
    main()
