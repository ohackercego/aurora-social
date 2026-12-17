# -*- coding: utf-8 -*-
"""Sincroniza o fork Aurora Social com o upstream Aurora Social.

- Busca o upstream (reffehcsoibaf/TeleZapp) e compara com HEAD.
- Se houver commit novo: merge; em conflito, pega a versao do upstream e
  re-aplica o rebrand "Aurora Social" sobre ela (modulo Signal e preservado
  com --ours).
- Push para o remote de destino (no GitHub Actions: origin = o fork).
"""
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PROTEGE = re.compile(
    r"(Roaming[\\/]+Aurora Social|AppData.*Aurora Social|Aurora Social\.db|aurora_social\.db"
    # o migrador procura a pasta e o banco do app ANTIGO por esses nomes
    r"|TeleZapp[\\/]|TeleZapp\.db|https?://\S+)"
)
# os endereços do projeto, que o rebrand não deve "traduzir" do upstream
ENDERECOS = {
    "https://github.com/reffehcsoibaf/TeleZapp": "https://github.com/ohackercego/aurora-social",
    "https://reffehcsoibaf.github.io/TeleZapp": "https://ohackercego.github.io/aurora-social",
}


def resolver_marcadores(caminho: Path) -> None:
    """Resolve os conflitos de um arquivo mesclado, hunk a hunk.

    Cada bloco <<<<<<< ... ======= ... >>>>>>> fica com o lado do upstream
    (o segundo): é ele que traz a atualização, enquanto o resto do arquivo
    preserva o que o fork tem de próprio.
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
    caminho.write_text("".join(saida), encoding="utf-8", errors="surrogateescape")


def sh(cmd):
    return subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True)


def rebrand():
    total = 0
    for f in RAIZ.rglob("*"):
        if not f.is_file() or f.suffix not in (".py", ".bat", ".md", ".txt", ".html", ".json"):
            continue
        parts = f.parts
        if any(x in parts for x in (".git", "presage", "dados", "dados-instalado",
                                    "build-pyinstaller", ".pytest_cache", "ferramentas")):
            continue
        try:
            t = f.read_text(encoding="utf-8")
        except Exception:
            continue
        if "Aurora Social" not in t and "TeleZapp" not in t:
            continue
        # o upstream chama o app de TeleZapp: troca pelo nome do fork, sem
        # tocar nos caminhos de dados do usuário (que o migrador lê)
        original = t
        # os endereços do projeto trocam ANTES da proteção de URL (o PROTEGE
        # casa qualquer https:// e deixaria o do upstream)
        for endereco, nosso in ENDERECOS.items():
            t = t.replace(endereco, nosso)
        novo = re.sub(
            r"TeleZapp|Aurora Social",
            lambda m: m.group(0) if PROTEGE.search(
                t[max(0, m.start()-60):m.end()+40]) else "Aurora Social",
            t,
        )
        if novo != original:
            f.write_text(novo, encoding="utf-8")
            total += 1
    return total


def realinhar_nomes():
    """O upstream usa os nomes antigos (telezapp/, TeleZapp.spec,
    iniciar-telezapp.bat). Depois do merge, traz esses arquivos para os nomes
    novos; o rebrand() que roda em seguida ajusta o conteudo."""
    import os
    import shutil
    if os.path.isdir("telezapp"):
        for raiz, _, arquivos in os.walk("telezapp"):
            for a in arquivos:
                origem = os.path.join(raiz, a)
                rel = os.path.relpath(origem, "telezapp")
                destino = os.path.join("aurora_social", rel)
                os.makedirs(os.path.dirname(destino), exist_ok=True)
                shutil.copy2(origem, destino)
        shutil.rmtree("telezapp", ignore_errors=True)
    pares = [("iniciar-telezapp.bat", "iniciar-aurora-social.bat"),
             ("ferramentas/empacotar/TeleZapp.spec",
              "ferramentas/empacotar/Aurora Social.spec")]
    for antigo, novo in pares:
        if os.path.exists(antigo):
            os.makedirs(os.path.dirname(novo) or ".", exist_ok=True)
            shutil.copy2(antigo, novo)
            os.remove(antigo)



def main():
    remotes = sh(["git", "remote"]).stdout.split()
    origin_url = sh(["git", "remote", "get-url", "origin"]).stdout
    if "reffehcsoibaf" in origin_url and "fork" in remotes:
        push_remote = "fork"
    else:
        push_remote = "origin"
    print("push remote:", push_remote)

    upref = None
    if sh(["git", "fetch", "upstream", "main"]).returncode == 0:
        upref = "upstream/main"
    elif sh(["git", "fetch", "origin", "main"]).returncode == 0:
        upref = "origin/main"
    else:
        raise SystemExit("falha no fetch do upstream")
    # as tags do upstream entram com o prefixo telezapp/ (o autor lancou
    # versoes com os mesmos numeros das do fork - colisao de tags)
    sh(["git", "fetch", "upstream", "+refs/tags/20*:refs/tags/telezapp/20*"])

    # gatilho por RELEASE/TAG: sincroniza quando o upstream publica versao nova.
    # (autor sempre publica tag + CHANGELOG juntos; tags sao datas "2026.12.12.0")
    def chave(t):
        try:
            return [int(x) for x in t.split(".")]
        except ValueError:
            return [0]

    tags = [t.split("/", 1)[1] for t in sh(["git", "tag", "-l"]).stdout.split()
            if t.startswith("telezapp/")]
    if not tags:
        raise SystemExit("nenhuma tag de versao encontrada")
    ultima = max(tags, key=chave)
    ancestral = sh(["git", "merge-base", "--is-ancestor", ultima, "HEAD"])
    print("ultima release do original:", ultima)
    if ancestral.returncode == 0:
        print("sem atualizacao: fork ja contem a ultima release.")
        # o rebrand ainda roda: a identidade do fork (nome, site, página) tem
        # que valer mesmo quando não veio release nova
        n = rebrand()
        if n:
            sh(["git", "add", "-A"])
            sh(["git", "commit", "-m", "rebrand Aurora Social (sem atualizacao upstream)"])
            sh(["git", "push", push_remote, "HEAD:main"])
        print("rebrand em", n, "arquivos")
        return
    upref = ultima  # merge ate o commit marcado pela tag (versao estavel)

    r = sh(["git", "merge", upref, "--no-edit"])
    if r.returncode != 0:
        # -z: sem aspas nos caminhos com acento (o formato padrão cita
        # "aurora_social/ajuda/novidades.html" e o checkout com o nome
        # errado não fazia nada, deixando marcadores de conflito no arquivo)
        conflitos = sh(["git", "diff", "--name-only", "--diff-filter=U", "-z"]).stdout.split("\0")
        conflitos = [c for c in conflitos if c]
        print("conflitos:", len(conflitos), "-> theirs + rebrand (signal.py = ours)")
        for c in conflitos:
            if "provedores" in c and "signal" in c:
                sh(["git", "checkout", "--ours", "--", c])
            else:
                caminho = Path(c)
                if caminho.exists():
                    # só o marcador é resolvido, hunk a hunk, tomando o lado
                    # do upstream: o checkout --theirs descartaria as nossas
                    # mudanças do arquivo inteiro
                    resolver_marcadores(caminho)
                else:
                    # o upstream apagou este arquivo: a resposta é ficar sem ele
                    sh(["git", "rm", "-q", "--", c])
                    continue
            sh(["git", "add", "--", c])
        # uma resolução que falhou deixaria marcadores: procura antes de commitar
        com_marcadores = sh(["git", "grep", "-l", "-E", "^(<<<<<<< |>>>>>>> )"]).stdout.split()
        for c in com_marcadores:
            print("marcadores de conflito em:", c)
            resolver_marcadores(Path(c))
            sh(["git", "add", "--", c])
        rebrand()
        sh(["git", "add", "-A"])
        r = sh(["git", "commit", "-m", "sync upstream + rebrand Aurora Social (conflitos auto)"])
        if r.returncode != 0:
            print("commit do sync falhou:", r.stdout[-300:], r.stderr[-300:])
            return

    realinhar_nomes()
    n = rebrand()
    if n:
        sh(["git", "add", "-A"])
        sh(["git", "commit", "-m", "rebrand Aurora Social sobre atualizacao upstream"])
    print("rebrand extra em", n, "arquivos")

    r = sh(["git", "push", push_remote, "HEAD:main"])
    print("push:", "ok" if r.returncode == 0 else r.stderr[-300:])


if __name__ == "__main__":
    main()
