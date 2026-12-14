
import subprocess, json, time, threading, os, sys
binario = r"C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\bin\presage-bridge.exe"
db = r"C:\Users\azure\AppData\Roaming\Aurora Social\sessoes\signal-signal-400f5f85.db3"
p = subprocess.Popen([binario, "--db", db], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, text=True, encoding="utf-8", bufsize=1)
def le(nome, pipe):
    for linha in pipe:
        l = linha.strip()
        if l:
            print(f"[{nome}] {l[:250]}", flush=True)
threading.Thread(target=le, args=("out", p.stdout), daemon=True).start()
threading.Thread(target=le, args=("err", p.stderr), daemon=True).start()
time.sleep(2)
print(">>> status", flush=True)
p.stdin.write(json.dumps({"cmd":"status"})+"\n"); p.stdin.flush()
time.sleep(2)
print(">>> start_receive", flush=True)
p.stdin.write(json.dumps({"cmd":"start_receive"})+"\n"); p.stdin.flush()
time.sleep(3)
print(">>> list_contacts", flush=True)
p.stdin.write(json.dumps({"cmd":"list_contacts"})+"\n"); p.stdin.flush()
time.sleep(5)
print(">>> fim (o bridge fica rodando recebendo - mate com Ctrl+C)", flush=True)
time.sleep(30)
p.terminate()
