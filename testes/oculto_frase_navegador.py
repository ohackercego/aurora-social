# SPDX-License-Identifier: GPL-3.0-or-later
r"""Fluxo da frase do navegador: botao das Configuracoes e pedido da frase no navegador, com
as caixas de dialogo trocadas por respostas combinadas. Rodar na area de trabalho OCULTA:

    python testes\rodar_oculto.py C:\github\Aurora Social\venv\Scripts\python.exe C:\github\Aurora Social\testes\oculto_frase_navegador.py
"""
import os
import shutil
import sys
import types

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
DADOS = os.path.join(RAIZ, "testes", "_tmp_frase")
shutil.rmtree(DADOS, ignore_errors=True)
os.makedirs(DADOS, exist_ok=True)
os.environ["AURORA_SOCIAL_DADOS"] = DADOS

import wx  # noqa: E402

from aurora_social.interface import configuracoes as cfg  # noqa: E402
from aurora_social.interface import navegador as nav  # noqa: E402
from aurora_social.nucleo import sites_navegador as sn  # noqa: E402

erros = []


def confere(c, m):
    print("ok   " if c else "FALHA", m)
    if not c:
        erros.append(m)


app = wx.App()
respostas = []      # frases que o "usuario" digita, na ordem (None = cancelar)
caixas = []         # textos das MessageBox
perguntas = []


class Dlg:
    def __init__(self, parent, texto, titulo):
        perguntas.append(texto)
        self.r = respostas.pop(0)

    def ShowModal(self):
        return wx.ID_CANCEL if self.r is None else wx.ID_OK

    def GetValue(self):
        return self.r or ""

    def Destroy(self):
        pass


sim = [wx.YES]


def caixa(texto, *a, **k):
    caixas.append(texto)
    return sim[0] if (a and a[1] & wx.YES_NO) else wx.OK


wx.PasswordEntryDialog = Dlg
wx.MessageBox = caixa
cfg.wx.PasswordEntryDialog = Dlg
cfg.wx.MessageBox = caixa
nav.wx.PasswordEntryDialog = Dlg
nav.wx.MessageBox = caixa

arq = os.path.join(DADOS, "navegador_sites.json")
st = sn.SitesDoNavegador(arq)
st.guardar_senha("https://exemplo.com/entrar", "ana", "segredo1")
falas = []
fala = types.SimpleNamespace(falar=lambda t, interromper=False: falas.append(t))
tela = types.SimpleNamespace(fala=fala, controles={}, _pedir_frase=None)
tela._pedir_frase = lambda t: cfg.DialogoConfiguracoes._pedir_frase(tela, t)

# 1. frase curta nao serve
respostas[:] = ["curta"]
cfg.DialogoConfiguracoes._ligar_frase(tela, st, sn)
confere(not st.portatil_ligado(), "frase curta recusada")

# 2. confirmacao diferente
respostas[:] = ["frase bem longa 1", "frase bem longa 2"]
cfg.DialogoConfiguracoes._ligar_frase(tela, st, sn)
confere(not st.portatil_ligado(), "confirmacao diferente nada muda")

# 3. liga
respostas[:] = ["frase bem longa 1", "frase bem longa 1"]
cfg.DialogoConfiguracoes._ligar_frase(tela, st, sn)
confere(st.portatil_ligado(), "frase ligada")
confere("Frase ligada." in falas, "fala 'Frase ligada.'")
confere(os.path.exists(arq + ".antes-da-frase"), "copia .antes-da-frase")
confere("2 item" in caixas[-1], "a janela diz quantos foram convertidos: " + caixas[-1][:60])

# 4. noutro computador: o DPAPI nao abre e a chave local some
sn._CHAVES_ABERTAS.clear()
outro = sn.SitesDoNavegador(arq)
real = outro._chave_do_computador
outro._chave_do_computador = lambda: None
outro._chave = None
confere(outro.bloqueado(), "noutro computador fica bloqueado")

janela = types.SimpleNamespace(_sites=outro, _frase_recusada=False, _perguntando=False)
respostas[:] = ["errada errada", "frase bem longa 1"]
caixas.clear()
ok = nav.JanelaNavegador._abrir_frase(janela)
confere(ok and not outro.bloqueado(), "frase errada avisa e a certa abre")
confere(any("não confere" in c for c in caixas), "aviso 'A frase nao confere'")
confere(outro.senha_guardada("https://exemplo.com/entrar") is not None
        and outro.senha_guardada("https://exemplo.com/entrar")[0] == "ana",
        "a senha volta com a frase")

# 5. cancelar: nao pergunta de novo
b = sn.SitesDoNavegador(arq)
b._chave = None
sn._CHAVES_ABERTAS.clear()
b._chave_do_computador = lambda: None
b2 = sn.SitesDoNavegador(arq)
b2._chave = None
janela2 = types.SimpleNamespace(_sites=b2, _frase_recusada=False, _perguntando=False)
if b2.bloqueado():
    respostas[:] = [None]
    confere(nav.JanelaNavegador._abrir_frase(janela2) is False, "cancelar nao abre")
    n = len(perguntas)
    confere(nav.JanelaNavegador._abrir_frase(janela2) is False and len(perguntas) == n,
            "depois de cancelar nao pergunta de novo")

# 6. desliga
sn._CHAVES_ABERTAS.clear()
respostas[:] = []
cfg.DialogoConfiguracoes._desligar_frase(tela, sn.SitesDoNavegador(arq))
confere(not sn.SitesDoNavegador(arq).portatil_ligado(), "frase desligada")
confere("Frase desligada." in falas, "fala 'Frase desligada.'")
confere(sn.SitesDoNavegador(arq).senha_guardada("https://exemplo.com/entrar")[0] == "ana",
        "a senha continua abrindo aqui")

shutil.rmtree(DADOS, ignore_errors=True)
print("ERROS:", erros if erros else "nenhum")
sys.exit(1 if erros else 0)
