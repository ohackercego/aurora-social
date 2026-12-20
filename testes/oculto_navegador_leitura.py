# SPDX-License-Identifier: GPL-3.0-or-later
r"""Modo de leitura do navegador interno com WebView2 de verdade. Rodar na
area de trabalho OCULTA:

    python testes\rodar_oculto.py C:\github\Aurora Social\venv\Scripts\python.exe C:\github\Aurora Social\testes\oculto_navegador_leitura.py
"""
import http.server
import os
import shutil
import sys
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
DADOS = os.path.join(RAIZ, "testes", "_tmp_navegador_leitura")
shutil.rmtree(DADOS, ignore_errors=True)
os.makedirs(DADOS, exist_ok=True)
os.environ["TELEZAPP_DADOS"] = DADOS

PARAGRAFO = ("Este é um parágrafo longo do artigo, com texto suficiente para "
             "que o modo de leitura o reconheça como conteúdo principal. ")
ARTIGO = ("<html><head><title>Titulo da aba</title></head><body>"
          "<nav><a href=/>Início</a> <a href=/x>Esportes</a></nav>"
          "<div class=advert>COMPRE JA</div>"
          "<article><h1>A manchete</h1>"
          + ("<p>%s</p>" % PARAGRAFO) * 6 +
          "<div class=share>Compartilhar</div>"
          "<div class=comments>comentario do leitor</div></article>"
          "<aside>Mais lidas</aside><footer>Rodape</footer></body></html>")
SEM_ARTIGO = "<html><body><p>oi</p><a href=/>menu</a></body></html>"


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        corpo = (SEM_ARTIGO if "vazio" in self.path else ARTIGO).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/" % srv.server_port

import wx  # noqa: E402
import wx.html2  # noqa: E402

from aurora_social.interface import navegador  # noqa: E402

erros = []


def confere(cond, msg):
    print(("ok   " if cond else "FALHA"), msg, flush=True)
    if not cond:
        erros.append(msg)


app = wx.App()
laco = wx.GUIEventLoop()
wx.EventLoopBase.SetActive(laco)
win = navegador.JanelaNavegador(None, URL)
avisos = []
_orig = win._avisar_leitura
win._avisar_leitura = lambda r: (avisos.append(r), _orig(r))


def esperar(ms):
    fim = time.monotonic() + ms / 1000.0
    while time.monotonic() < fim:
        while laco.Pending():
            laco.Dispatch()
        time.sleep(0.02)


def js(codigo):
    return win.web.RunScript(codigo)[1]


def esperar_pagina():
    carregou = [False]
    win.web.Bind(wx.html2.EVT_WEBVIEW_LOADED,
                 lambda e: (carregou.__setitem__(0, True), e.Skip()))
    for _ in range(300):
        esperar(100)
        if carregou[0]:
            esperar(800)
            return
    confere(False, "a pagina carregou")
    raise SystemExit


def visivel():
    """O texto que sobra visivel na pagina."""
    return js("(function(){var t='';document.querySelectorAll('body *')"
              ".forEach(function(e){});return document.body.innerText})()")


try:
    esperar_pagina()
    antes = visivel()
    confere("COMPRE JA" in antes and "Rodape" in antes, "pagina inteira antes")
    win._alternar_leitura()
    esperar(1500)
    t = visivel()
    confere(avisos == ["ligada"], "avisou que ligou: %r" % avisos)
    confere("A manchete" in t and "parágrafo longo" in t, "tem o artigo")
    for lixo in ("COMPRE JA", "Rodape", "Mais lidas", "Esportes", "Compartilhar",
                 "comentario do leitor"):
        confere(lixo not in t, "sem '%s'" % lixo)
    confere(t.count("A manchete") == 1, "titulo uma vez so")
    win._alternar_leitura()
    esperar(1000)
    d = visivel()
    confere(avisos[-1] == "desligada" and "COMPRE JA" in d and
            "Rodape" in d, "desligar devolve a pagina inteira")
    win.web.LoadURL(URL + "vazio")
    esperar_pagina()
    win._alternar_leitura()
    esperar(1000)
    confere(avisos[-1] == "nada" and "menu" in visivel(),
            "pagina sem artigo avisa e nao mexe: %r" % avisos)
finally:
    win.Destroy()
    srv.shutdown()
    shutil.rmtree(DADOS, ignore_errors=True)
print("RESULTADO:", "FALHOU" if erros else "PASSOU", flush=True)
os._exit(1 if erros else 0)
