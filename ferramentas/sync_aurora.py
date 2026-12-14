"""Sincroniza o fork (ohackercego/TeleZapp) com o upstream (reffehcsoibaf/TeleZapp)
mantendo o rebrand Aurora Social e o modulo Signal.

Uso: python ferramentas/sync_aurora.py
Passos: fetch upstream/origin -> merge origin/main (upstream) -> re-aplica rebrand
-> commit -> push fork.
"""
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PROTEGE = re.compile(r"(Roaming[\/]+TeleZapp|AppData.*TeleZapp|TeleZapp\.db|telezapp\.db)")


def sh(cmd, **kw):
    r = subprocess.run(cmd, cwd=RAIZ, capture_output=True, text=True, **kw)
    print(r.stdout[-600:] if r.stdout else "", r.stderr[-300:] if r.returncode else "")
    return r.returncode == 0


def rebrand():
    total = 0
    for f in RAIZ.rglob("*"):
        if not f.is_file() or f.suffix not in (".py", ".bat", ".md", ".txt", ".html", ".json"):
            continue
        parts = f.parts
        if ".git" in parts or "presage" in parts or "dados" in parts or "dados-instalado" in parts:
            continue
        try:
            t = f.read_text(encoding="utf-8")
        except Exception:
            continue
        if "TeleZapp" not in t:
            continue
        novo = re.sub(r"TeleZapp", lambda m: "Aurora Social" if not PROTEGE.search(
            t[max(0, m.start()-60):m.end()+40]) else "TeleZapp", t)
        if novo != t:
            f.write_text(novo, encoding="utf-8", newline="\n")
            total += 1
    print("rebrand re-aplicado em", total, "arquivos")


if not sh(["git", "fetch", "origin", "main"]):
    sys.exit(1)
sh(["git", "merge", "origin/main", "--no-edit"])
rebrand()
sh(["git", "add", "-A"])
sh(["git", "commit", "-m", "sync upstream + rebrand Aurora Social", "--allow-empty"])
sh(["git", "push", "fork", "HEAD:main"])
print("sync concluido: fork atualizado com upstream + rebrand + modulo signal")
