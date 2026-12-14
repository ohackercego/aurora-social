# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Juan Mathews Rebello Santos
"""Confere a caixa "Tipo de instalacao" do dialogo, com wx real.

    python testes\\rodar_oculto.py <python.exe> ferramentas\\medicao\\dialogo_instalacao.py
"""
import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, RAIZ)
import wx  # noqa: E402

from aurora_social.interface.instalacao import DialogoInstalacao  # noqa: E402
from aurora_social.nucleo import modulos  # noqa: E402

falhas = []


def conferir(ok, texto):
    print(("  ok   " if ok else "  FALHOU ") + texto)
    if not ok:
        falhas.append(texto)


app = wx.App()
tudo = modulos.codigos()
for instalar in (True, False):
    d = DialogoInstalacao(None, instalar, os.path.join(RAIZ, "x"))
    conferir(d.tipo.GetSelection() == 0, "completa vem escolhida")
    conferir(not any(c.IsShown() for c in d.caixas_modulos.values()),
             "completa: caixas dos modulos escondidas")
    conferir(not d.rotulo_modulos.IsShown(), "completa: rotulo escondido")
    conferir(d.modulos_marcados() == list(tudo), "completa: todos os modulos")
    altura = d.GetSize().height
    d.tipo.SetSelection(1)
    d._mostrar_modulos()
    conferir(all(c.IsShown() for c in d.caixas_modulos.values()),
             "por modulos: caixas aparecem")
    conferir(d.GetSize().height > altura, "a janela cresce")
    d.caixas_modulos["telegram"].SetValue(False)
    d._acertar_modulos()
    conferir("telegram" not in d.modulos_marcados() and
             "chamadas_telegram" not in d.modulos_marcados(),
             "por modulos: respeita as caixas e as dependencias")
    d.tipo.SetSelection(0)
    d._mostrar_modulos()
    conferir(d.modulos_marcados() == list(tudo),
             "voltar a completa marca tudo")
    d.Destroy()

d = DialogoInstalacao(None, True, os.path.join(RAIZ, "x"),
                      marcados=["telegram"])
conferir(d.tipo.GetSelection() == 1, "copia parcial reaberta: por modulos")
conferir(d.modulos_marcados() == ["telegram"], "marcados mantidos")
d.Destroy()
print("FALHAS: %s" % falhas if falhas else "TUDO OK")
sys.exit(1 if falhas else 0)
