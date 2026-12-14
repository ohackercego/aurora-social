# SPDX-License-Identifier: GPL-3.0-or-later
r"""Navegador interno com WebView2 de verdade: o download vai para a pasta das
configuracoes. Rodar na area de trabalho OCULTA:

    python testes\rodar_oculto.py C:\github\Aurora Social\venv\Scripts\python.exe C:\github\Aurora Social\testes\oculto_navegador_downloads.py

Os temporarios ficam em logs\_tmp_downloads (ignorada pelo git) e saem no fim.
"""
import http.server
import os
import shutil
import sys
import threading
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
DADOS = os.path.join(RAIZ, "logs", "_tmp_downloads")
shutil.rmtree(DADOS, ignore_errors=True)
os.makedirs(DADOS, exist_ok=True)
os.environ["AURORA_SOCIAL_DADOS"] = DADOS
DESTINO = os.path.join(DADOS, "baixados")


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition",
                         'attachment; filename="teste.bin"')
        self.end_headers()
        self.wfile.write(b"conteudo do teste")

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:%d/arquivo" % srv.server_port

import wx  # noqa: E402

from aurora_social import config  # noqa: E402
from aurora_social.interface import navegador  # noqa: E402

app = wx.App()
config.Config().set("navegador_pasta_downloads", DESTINO)
j = navegador.JanelaNavegador(None, URL)
alvo = os.path.join(DESTINO, "teste.bin")
inicio = time.time()


def conferir():
    if os.path.exists(alvo) or time.time() - inicio > 45:
        ok = os.path.exists(alvo)
        msg = "%s arquivo na pasta escolhida: %s | conteudo da pasta: %s" % (
            "ok   " if ok else "FALHA", alvo, os.listdir(DESTINO))
        print(msg)
        open(os.path.join(RAIZ, "logs", "_resultado_downloads.txt"),
             "w").write(msg)
        j.Destroy()
        os._exit(0 if ok else 1)


tempo = wx.Timer(app)
app.Bind(wx.EVT_TIMER, lambda e: conferir(), tempo)
tempo.Start(200)
app.MainLoop()
