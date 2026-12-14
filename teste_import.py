
import subprocess, time, os
db = os.path.expandvars(r"%APPDATA%\Aurora Social\sessoes\signal-signal-400f5f85.db3")
exe = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
out = open(r"C:\Users\azure\Downloads\signal\Aurora Social\import_out.log", "w", buffering=1)
p = subprocess.Popen([exe, "--db", db], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
p.stdin.write(b'{"cmd":"status"}\n'); p.stdin.flush()
p.stdin.write(b'{"cmd":"import_history","timeout_secs":15}\n'); p.stdin.flush()
t0 = time.time()
while time.time() - t0 < 40:
    linha = p.stdout.readline()
    if not linha:
        out.write(f"[fechou rc={p.poll()}]\n"); break
    out.write(linha.decode(errors="replace").strip()[:220] + "\n")
p.kill(); out.close()
print("fim")
