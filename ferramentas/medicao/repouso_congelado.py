# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Memoria e CPU em repouso do programa EMPACOTADO em cada combinacao.

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\repouso_congelado.py [combinacoes]

Para cada combinacao abre o Aurora Social.exe (dados isolados, uma conta sem
sessao de cada servico instalado), espera ASSENTAR s (padrao 40) e mede, ao
longo de MEDIR s (padrao 30): memoria privada e conjunto de trabalho no fim,
CPU usada no periodo (em % de um nucleo) e quantidade de threads.
"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import congelado as cg  # noqa: E402

sys.path.insert(0, cg.RAIZ)
ASSENTAR = int(os.environ.get("ASSENTAR", "40"))
MEDIR = int(os.environ.get("MEDIR", "30"))

k = ctypes.windll.kernel32
psapi = ctypes.windll.psapi
k.OpenProcess.restype = wintypes.HANDLE


class MEM(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


def memoria(h):
    m = MEM()
    m.cb = ctypes.sizeof(m)
    psapi.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb)
    return m.PrivateUsage / 1048576.0, m.WorkingSetSize / 1048576.0


def cpu_s(h):
    t = [wintypes.FILETIME() for _ in range(4)]
    k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    f = lambda x: ((x.dwHighDateTime << 32) | x.dwLowDateTime) / 1e7  # noqa
    return f(t[2]) + f(t[3])


def threads(pid):
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "(Get-Process -Id %d).Threads.Count" % pid],
        capture_output=True, text=True).stdout.strip()
    return out or "?"


def medir(nome, marcados):
    servicos = [s for s in ("whatsapp", "telegram") if s in marcados]
    if not servicos:
        return None
    pasta, dados, _ = cg.preparar(nome, marcados)
    os.environ["AURORA_SOCIAL_DADOS"] = dados
    from aurora_social import config
    cfg = config.Config()
    for s in servicos:
        cfg.salvar_conta({"id": s[:2] + "1", "servico": s, "nome": s})
    with open(os.path.join(pasta, "instalado.txt"), "w") as f:
        f.write("teste\n")
    env = dict(os.environ, USERNAME="teste-modulos")
    p = subprocess.Popen([os.path.join(pasta, "Aurora Social.exe")], env=env,
                         cwd=pasta)
    h = k.OpenProcess(0x1000 | 0x0400, False, p.pid)  # QUERY_LIMITED | QUERY
    time.sleep(ASSENTAR)
    if p.poll() is not None:
        return "saiu cedo (codigo %s)" % p.returncode
    c0, t0 = cpu_s(h), time.time()
    time.sleep(MEDIR)
    c1, t1 = cpu_s(h), time.time()
    priv, ws = memoria(h)
    n = threads(p.pid)
    subprocess.call(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "privada %.0f MB | trabalho %.0f MB | CPU %.1f%% | threads %s" % (
        priv, ws, (c1 - c0) / (t1 - t0) * 100, n)


def main():
    quais = sys.argv[1:] or list(cg.COMBINACOES)
    for nome in quais:
        print("== %-17s %s" % (nome, medir(nome, cg.COMBINACOES[nome])),
              flush=True)
    import shutil
    shutil.rmtree(cg.BASE, ignore_errors=True)


if __name__ == "__main__":
    main()
