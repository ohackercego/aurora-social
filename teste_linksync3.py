
import subprocess, threading, time, os, json, http.server, socketserver

DB = r"C:\Users\azure\Downloads\signal\Aurora Social\test-link.db3"
EXE = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
LOG = r"C:\Users\azure\Downloads\signal\Aurora Social\link_eventos.log"
PASTA = r"C:\Users\azure\Downloads\signal\Aurora Social"

for f in (DB, DB + "-wal", DB + "-shm"):
    if os.path.exists(f):
        try: os.remove(f)
        except OSError: pass

out = open(LOG, "w", buffering=1)
p = subprocess.Popen([EXE, "--db", DB], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
qr_url = None
eventos = []
lock = threading.Lock()

def leitor():
    for linha in p.stdout:
        txt = linha.decode(errors="replace").strip()
        out.write(txt + "\n")
        try:
            ev = json.loads(txt)
            with lock:
                eventos.append(ev)
                if ev.get("event") == "qr":
                    global qr_url
                    qr_url = ev.get("url")
        except json.JSONDecodeError:
            pass

threading.Thread(target=leitor, daemon=True).start()

HTML = open(os.path.join(PASTA, "qr_page.html"), "r", encoding="utf-8").read() \
    if os.path.exists(os.path.join(PASTA, "qr_page.html")) else """<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=12><title>QR Me Protect</title><body style='background:#111;color:#eee;font-family:sans-serif;text-align:center'><h2>Escaneie com o Signal</h2><img src=qr.png width=420 height=420><p id=st>carregando</p><script>setInterval(()=>fetch('/status').then(r=>r.text()).then(t=>document.getElementById('st').textContent=t),1500)</script></body>"""

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/":
            body = HTML.encode()
        elif self.path == "/qr.png":
            try:
                body = open(os.path.join(PASTA, "qr-link-historico.png"), "rb").read()
            except FileNotFoundError:
                body = b""
        elif self.path == "/status":
            with lock:
                st = "aguardando escaneio (QR renova sozinho)"
                for ev in eventos[-6:]:
                    e = ev.get("event")
                    if e == "linked": st = "PAREADO! importando historico..."
                    elif e == "history_status": st = ev.get("fase", st)
                    elif e == "history_done": st = f"CONCLUIDO: {ev.get('itens')} itens" + (" - " + str(ev.get("erro")) if ev.get("erro") else "")
            body = st.encode()
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200)
        self.send_header("Content-Type",
                         "image/png" if self.path.endswith(".png") else
                         ("text/html; charset=utf-8" if self.path == "/" else "text/plain; charset=utf-8"))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

socketserver.TCPServer.allow_reuse_address = True
srv = socketserver.TCPServer(("127.0.0.1", 8899), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()

import segno

def gera_png():
    with lock:
        u = qr_url
    if u:
        try:
            segno.make(u, error="m").save(os.path.join(PASTA, "qr-link-historico.png"), scale=10, border=4)
        except Exception as e:
            out.write(f"qr erro: {e}\n")

# UM link por vez: so renova QUANDO o anterior falhar
def novo_link():
    p.stdin.write(b'{"cmd":"link_device","device_name":"Aurora Social"}\n')
    p.stdin.flush()

time.sleep(1)
novo_link()
t0 = time.time()
importado = False
while time.time() - t0 < 3600:
    with lock:
        ult = [e.get("event") for e in eventos[-3:]]
    if not importado and "linked" in ult:
        importado = True
        p.stdin.write(b'{"cmd":"import_history","timeout_secs":900}\n')
        p.stdin.flush()
        out.write("[import_history enviado]\n")
        gera_png()
        time.sleep(1)
        continue
    if not importado and ("error" in ult or "qr" not in ult):
        # link anterior falhou (ou nenhum QR ainda): repor
        with lock:
            tem_erro = any(e.get("event") == "error" for e in eventos[-2:])
            tem_qr = any(e.get("event") == "qr" for e in eventos)
        if tem_erro or not tem_qr:
            novo_link()
            out.write("[link reposto apos falha]\n")
    gera_png()
    time.sleep(2)
p.kill()
