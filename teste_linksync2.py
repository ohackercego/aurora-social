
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

def leitor():
    global qr_url
    for linha in p.stdout:
        txt = linha.decode(errors="replace").strip()
        out.write(txt + "\n")
        try:
            ev = json.loads(txt)
            eventos.append(ev)
            if ev.get("event") == "qr":
                qr_url = ev.get("url")
        except json.JSONDecodeError:
            pass

threading.Thread(target=leitor, daemon=True).start()

# servidor HTTP com auto-refresh (QR sempre vivo)
HTML = """<!doctype html><html><head><meta charset=utf-8>
<meta http-equiv=refresh content=20><title>QR Me Protect</title>
<style>body{font-family:sans-serif;text-align:center;background:#111;color:#eee}
img{width:420px;height:420px;image-rendering:pixelated}</style></head>
<body><h2>Escaneie com o Signal</h2>
<p>Signal > (tres pontos) > Dispositivos vinculados > Adicionar dispositivo</p>
<img src="qr.png"><p>Este QR renova sozinho a cada 20s - pode escanear quando quiser.</p>
<p id=st></p>
<script>setInterval(()=>fetch('/status').then(r=>r.text()).then(t=>document.getElementById('st').textContent=t),2000)</script>
</body></html>"""

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/":
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/qr.png":
            try:
                body = open(os.path.join(PASTA, "qr-link-historico.png"), "rb").read()
            except FileNotFoundError:
                body = b""
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/status":
            st = "aguardando escaneio"
            for ev in eventos[-4:]:
                if ev.get("event") == "linked": st = "PAREADO! importando historico..."
                if ev.get("event") == "history_status": st = ev.get("fase", st)
                if ev.get("event") == "history_done": st = f"concluido: {ev.get('itens')} itens"
            body = st.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404); self.end_headers()

socketserver.TCPServer.allow_reuse_address = True
srv = socketserver.TCPServer(("127.0.0.1", 8899), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
print("http://localhost:8899 no ar")

def novo_link():
    global qr_url
    qr_url = None
    p.stdin.write(b'{"cmd":"link_device","device_name":"Aurora Social"}\n')
    p.stdin.flush()

# ciclo: gera QR novo a cada 55s (websocket do provisioning expira rapido)
deadline = time.time() + 3600
novo_link()
importado = False
while time.time() < deadline:
    if qr_url is not None and not importado:
        try:
            import segno
            segno.make(qr_url, error="m").save(
                os.path.join(PASTA, "qr-link-historico.png"), scale=10, border=4)
        except Exception as e:
            out.write(f"qr erro: {e}\n")
        esperado = time.time() + 55
        while time.time() < esperado and qr_url is not None:
            time.sleep(0.5)
        # linked chegou? para de regerar
        if any(ev.get("event") == "linked" for ev in eventos):
            importado = True
            p.stdin.write(b'{"cmd":"import_history","timeout_secs":900}\n')
            p.stdin.flush()
            out.write("[import_history enviado]\n")
            continue
        if not importado:
            novo_link()
            out.write("[QR renovado]\n")
    else:
        time.sleep(1)
p.kill()
