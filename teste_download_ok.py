
import sys, os, json, threading, time
sys.path.insert(0, r"C:\Users\azure\Downloads\signal\Aurora Social")
os.chdir(r"C:\Users\azure\Downloads\signal\Aurora Social")
os.makedirs("tmp-dl", exist_ok=True)
from aurora_social.nucleo.contas import Conta
from aurora_social.provedores.signal import ProvedorSignal
from aurora_social.nucleo.modelos import Mensagem

class FakeBus:
    def publicar(self, e): pass
class FakeBanco:
    def salvar_conversas(self, cs): pass
    def salvar_mensagens(self, ms): pass
    def mensagem(self, *a): return None
    def mensagens(self, *a, **k): return []
conta = Conta("t", "signal", "")
p = ProvedorSignal(conta, FakeBus(), FakeBanco(), pasta_sessoes="tmp-dl")

alvo = os.path.abspath("tmp-dl/audio-final.ogg")
comandos = []
class FS:
    def write(self, x): comandos.append(x.strip()); return len(x)
    def flush(self): pass
p._proc = type("P", (), {"poll": lambda s: None, "stdin": FS()})()

def resposta():
    time.sleep(0.2)
    # simula o bridge: salva o arquivo onde o comando pediu e responde
    cmd = json.loads(comandos[0])
    destino = os.path.join(cmd["destino"], cmd["file_name"])
    with open(destino, "wb") as f:
        f.write(b"ODA-FAKE" * 100)
    p._tratar_evento({"event": "attachment_saved", "path": destino, "bytes": 800})
threading.Thread(target=resposta).start()
m = Mensagem(conta_id="t", conversa_id="c", id="1", tipo="audio",
             extras=json.dumps({"cdn_id": 3, "cdn_number": 2, "key_hex": "abcd",
                                "digest_hex": "ef01", "size": 1234,
                                "file_name": "audio-final.ogg",
                                "content_type": "audio/aac"}))
progressos = []
caminho = p.baixar_arquivo(m, "tmp-dl/base", lambda x: progressos.append(x), lambda: False)
print("caminho:", caminho)
print("progressos:", progressos)
assert os.path.exists(caminho) and os.path.getsize(caminho) == 800
assert progressos[-1] == 100
print("=== DOWNLOAD FELIZ OK: arquivo salvo e devolvido ===")
