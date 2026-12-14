
import subprocess, json, time, threading
binario = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
db = r"C:\Users\azure\AppData\Roaming\Aurora Social\sessoes\signal-signal-400f5f85.db3"
p = subprocess.Popen([binario, "--db", db], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
def le(nome, pipe):
    for linha in pipe:
        l = linha.strip()
        if l: print(f"[{nome}] {l[:220]}", flush=True)
threading.Thread(target=le, args=("out", p.stdout), daemon=True).start()
threading.Thread(target=le, args=("err", p.stderr), daemon=True).start()
time.sleep(2)
print(">>> start_receive (mande uma msg no Signal agora! 60s)", flush=True)
p.stdin.write(json.dumps({"cmd":"start_receive"})+"\n"); p.stdin.flush()
time.sleep(60)
print(">>> fim", flush=True)
p.terminate()
