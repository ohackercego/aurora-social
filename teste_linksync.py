"""
Teste ao vivo do link-and-sync: roda o bridge com um DB de teste, pede o link,
salva o QR em PNG pra o Juan escanear, e grava TODOS os eventos em eventos.log.
"""
import subprocess, threading, time, os, json

DB = r"C:\Users\azure\Downloads\signal\Aurora Social\test-link.db3"
EXE = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
LOG = r"C:\Users\azure\Downloads\signal\Aurora Social\link_eventos.log"

for f in (DB, DB + "-wal", DB + "-shm"):
    if os.path.exists(f):
        try:
            os.remove(f)
        except OSError:
            pass

out = open(LOG, "w", buffering=1)
p = subprocess.Popen([EXE, "--db", DB], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

qr_url = None


def leitor():
    global qr_url
    for linha in p.stdout:
        txt = linha.decode(errors="replace").strip()
        out.write(txt + "\n")
        try:
            ev = json.loads(txt)
            if ev.get("event") == "qr":
                qr_url = ev.get("url")
        except json.JSONDecodeError:
            pass


threading.Thread(target=leitor, daemon=True).start()

time.sleep(1)
p.stdin.write(b'{"cmd":"link_device","device_name":"Aurora Social-Hist"}\n')
p.stdin.flush()

t0 = time.time()
while time.time() - t0 < 30 and qr_url is None:
    time.sleep(0.3)

if qr_url:
    import segno
    qr = segno.make(qr_url, error="m")
    qr.save(r"C:\Users\azure\Downloads\signal\Aurora Social\qr-link-historico.png",
            scale=10, border=4)
    print("QR_URL=" + qr_url)
    print("QR salvo em qr-link-historico.png")
else:
    print("QR nao gerou em 30s - ver link_eventos.log")

# mantém o processo vivo esperando o escaneio (10 min)
t0 = time.time()
while time.time() - t0 < 600:
    if p.poll() is not None:
        break
    time.sleep(1)
p.kill()
