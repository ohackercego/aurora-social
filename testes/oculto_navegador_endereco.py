# SPDX-License-Identifier: GPL-3.0-or-later
r"""Navegador interno: itens novos do menu (endereco e copiar link) e atalhos.
Rodar na area de trabalho OCULTA:

    python testes\rodar_oculto.py C:\github\Aurora Social\venv\Scripts\python.exe C:\github\Aurora Social\testes\oculto_navegador_endereco.py
"""
import os
import shutil
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
DADOS = os.path.join(RAIZ, "testes", "_tmp_navegador_endereco")
shutil.rmtree(DADOS, ignore_errors=True)
os.makedirs(DADOS, exist_ok=True)
os.environ["TELEZAPP_DADOS"] = DADOS

import wx
from aurora_social import config
from aurora_social.interface import navegador

app = wx.App()
cfg = config.Config()
cfg.set("atalhos", {"navegador_copiar_link": "Ctrl+Shift+L",
                    "navegador_endereco": "Ctrl+L"})
j = navegador.JanelaNavegador(None, "about:blank")
menu, _, _ = j._montar_menu()
rotulos = [i.GetItemLabel() for i in menu.GetMenuItems()]
print(rotulos)
assert any(r.startswith("&Ir para o endereço") and "Ctrl+L" in r
           for r in rotulos), rotulos
assert any(r.startswith("Copiar o &link") and "Ctrl+Shift+L" in r
           for r in rotulos), rotulos
assert j._atalhos == {"copiar_link": "Ctrl+Shift+L", "endereco": "Ctrl+L"}
assert navegador.normalizar_endereco("oi.com") == "https://oi.com"
print("OK")
j.Destroy()
shutil.rmtree(DADOS, ignore_errors=True)
