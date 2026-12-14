
import subprocess, time, os
db = os.path.expandvars(r"%APPDATA%\Aurora Social\sessoes\signal-signal-400f5f85.db3")
exe = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
env = dict(os.environ, RUST_LOG="debug")
out = open(r"C:\Users\azure\Downloads\signal\Aurora Social\bridge_rx2.log", "w", buffering=1)
p = subprocess.Popen([exe, "--db", db], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
p.stdin.write(b'{"cmd":"start_receive"}\n')
p.stdin.flush()
t0 = time.time()
while time.time() - t0 < 25:
    linha = p.stdout.readline()
    if not linha:
        out.write(f"[fechou rc={p.poll()} em {time.time()-t0:.1f}s]\n")
        break
    out.write(f"[{time.time()-t0:5.1f}s] {linha.decode(errors='replace').strip()[:250]}\n")
p.kill()
out.close()
print("fim")
