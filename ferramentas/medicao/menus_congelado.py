# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Le os menus do programa EMPACOTADO em cada combinacao de modulos.

Rode pela area oculta (a janela do programa nasce na mesma area oculta, e
EnumWindows enxerga so ela):

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\menus_congelado.py

Grava a arvore de menus de cada combinacao em build-pyinstaller\\menus-*.txt
(apagados pelo proprio script no fim, depois de imprimir as diferencas).
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import congelado as cg  # noqa: E402
sys.path.insert(0, cg.RAIZ)

u = ctypes.windll.user32
u.GetMenu.restype = ctypes.c_void_p
u.GetMenu.argtypes = [wintypes.HWND]
u.GetSubMenu.restype = ctypes.c_void_p
u.GetSubMenu.argtypes = [ctypes.c_void_p, ctypes.c_int]
u.GetMenuItemCount.argtypes = [ctypes.c_void_p]
u.GetMenuStringW.argtypes = [ctypes.c_void_p, wintypes.UINT,
                             wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
u.GetMenuItemID.argtypes = [ctypes.c_void_p, ctypes.c_int]
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def arvore(menu, nivel=0, saida=None):
    saida = [] if saida is None else saida
    for i in range(u.GetMenuItemCount(menu)):
        buf = ctypes.create_unicode_buffer(300)
        u.GetMenuStringW(menu, i, buf, 300, 0x400)    # MF_BYPOSITION
        sub = u.GetSubMenu(menu, i)
        texto = buf.value.split("\t")[0].replace("&", "")
        saida.append("  " * nivel + (texto or "-----"))
        if sub:
            arvore(sub, nivel + 1, saida)
    return saida


def menus_do(pid):
    achados = []

    def cb(hwnd, _):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid:
            m = u.GetMenu(hwnd)
            if m:
                achados.append(arvore(m))
        return True
    u.EnumWindows(ENUM(cb), 0)
    return max(achados, key=len) if achados else []


def main():
    resultados = {}
    for nome, marcados in cg.COMBINACOES.items():
        if nome not in (sys.argv[1:] or ("tudo", "so_telegram")):
            continue
        pasta, dados, _ = cg.preparar(nome, marcados)
        env = dict(os.environ, AURORA_SOCIAL_DADOS=dados, USERNAME="teste-modulos")
        servicos = [s for s in ("whatsapp", "telegram")
                    if s in marcados]
        if not servicos:
            print("== %s: sem servico, o programa pede para escolher um "
                  "(sem menu para ler)" % nome)
            continue
        # uma conta de cada servico instalado (sem sessao), para a janela
        # principal abrir em vez da tela de boas-vindas
        os.environ["AURORA_SOCIAL_DADOS"] = dados
        from aurora_social import config
        cfg = config.Config()
        for s in servicos:
            cfg.salvar_conta({"id": s[:2] + "1", "servico": s, "nome": s})
        with open(os.path.join(pasta, "instalado.txt"), "w") as f:
            f.write("teste\n")      # sem ela, abre a tela de boas-vindas
        p = subprocess.Popen([os.path.join(pasta, "Aurora Social.exe")], env=env,
                             cwd=pasta)
        linhas = []
        for _ in range(30):
            time.sleep(1)
            linhas = menus_do(p.pid)
            if linhas:
                time.sleep(2)
                linhas = menus_do(p.pid)
                break
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        resultados[nome] = linhas
        print("== %s: %d linhas de menu" % (nome, len(linhas)))
    base = resultados["tudo"]
    for nome, linhas in resultados.items():
        if nome == "tudo":
            continue
        print("\n-- %s: itens que SAIRAM em relacao a 'tudo' --" % nome)
        for l in base:
            if l not in linhas and l.strip() != "-----":
                print("   " + l.strip())
        print("-- %s: itens que APARECEM so aqui --" % nome)
        for l in linhas:
            if l not in base:
                print("   " + l.strip())
    shutil.rmtree(cg.BASE, ignore_errors=True)


if __name__ == "__main__":
    main()
