
import sys, os, json, threading, time
sys.path.insert(0, r"C:\Users\azure\Downloads\signal\Aurora Social")
os.chdir(r"C:\Users\azure\Downloads\signal\Aurora Social")
from aurora_social.nucleo.contas import Conta
from aurora_social.provedores.signal import ProvedorSignal

recebido = {}
class FakeBus:
    def publicar(self, e):
        recebido.setdefault(type(e).__name__, []).append(e)
class FakeBanco:
    def __init__(self):
        self.msgs = []
    def salvar_conversas(self, cs): pass
    def salvar_mensagens(self, ms):
        for m in ms:
            self.msgs.append(m)
    def mensagem(self, conta_id, conversa_id, mensagem_id):
        for m in reversed(self.msgs):
            if m.id == mensagem_id:
                return m
        return None
    def mensagens(self, conta_id, conversa_id, limite=100):
        return self.msgs[-limite:]
conta = Conta("t", "signal", "")
p = ProvedorSignal(conta, FakeBus(), FakeBanco(), pasta_sessoes="tmp-aud4")
p._meu_uuid = "meu-uuid"
class FS:
    def write(self, x): return len(x)
    def flush(self): pass
p._proc = type("P", (), {"poll": lambda s: None, "stdin": FS()})()

print("=== 1. mensagem de OUTRA pessoa em grupo (tempo real) ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 1700000000000,
                  "body": "oi galera do grupo", "group_key_hex": "a"*64, "is_sync": False})
mn = recebido.get("MensagemNova", [])[-1]
assert mn.mensagem.texto == "oi galera do grupo" and not mn.mensagem.minha
print("  OK: publica, minha=", mn.mensagem.minha)

print("=== 2. mensagem minha enviada DO CELULAR (sync com body) ===")
p._tratar_evento({"event": "message", "sender": "meu-uuid", "timestamp": 1700000005000,
                  "body": "manda eu do celular", "is_sync": True})
mn = recebido.get("MensagemNova", [])[-1]
assert mn.mensagem.texto == "manda eu do celular" and mn.mensagem.minha
print("  OK: salva como minha")

print("=== 3. mesmo sync de novo (dedup contra a msg recem-salva) ===")
antes = len(recebido.get("MensagemNova", []))
p._tratar_evento({"event": "message", "sender": "meu-uuid", "timestamp": 1700000005000,
                  "body": "manda eu do celular", "is_sync": True})
depois = len(recebido.get("MensagemNova", []))
assert antes == depois, "duplicou!"
print("  OK: dedup funcionou, sem duplicata")

print("=== 4. sync meu de volta p/ o sent local (texto igual, 5s depois) ===")
antes = len(recebido.get("MensagemNova", []))
p._tratar_evento({"event": "message", "sender": "meu-uuid", "timestamp": 1700000010000,
                  "body": "manda eu do celular", "is_sync": True})
depois = len(recebido.get("MensagemNova", []))
assert antes == depois, "duplicou!"
print("  OK: dedup 90s funcionou")

print("=== 5. sync de protocolo sem body (receipt) = ignora ===")
antes = len(recebido.get("MensagemNova", []))
p._tratar_evento({"event": "message", "sender": "meu-uuid", "timestamp": 1700000020000,
                  "body": None, "is_sync": True})
depois = len(recebido.get("MensagemNova", []))
assert antes == depois
print("  OK: ignorado")

print("=== 6. baixar_arquivo: comando certo pro bridge ===")
comandos = []
class FS2:
    def write(self, x):
        comandos.append(x.strip()); return len(x)
    def flush(self): pass
p._proc = type("P", (), {"poll": lambda s: None, "stdin": FS2()})()
from aurora_social.provedores.base import ErroMidia
from aurora_social.nucleo.modelos import Mensagem
m = Mensagem(conta_id="t", conversa_id="c", id="1", tipo="audio",
             nome_arquivo="voz.ogg",
             extras=json.dumps({"cdn_id": 3, "cdn_number": 2, "key_hex": "abcd",
                                "digest_hex": "ef01", "size": 1234,
                                "content_type": "audio/aac"}))
def baixa():
    try:
        p.baixar_arquivo(m, "C:/Users/azure/Downloads/signal/Aurora Social/tmp-aud4/teste",
                         lambda x: None, lambda: False)
    except ErroMidia as e:
        print("  ErroMidia esperado (sem bridge de verdade):", str(e)[:50])
threading.Thread(target=baixa).start()
time.sleep(0.3)
assert comandos, "comando nao foi enviado"
cmd = json.loads(comandos[0])
assert cmd["cmd"] == "get_attachment", cmd
assert cmd["cdn_id"] == 3 and cmd["key_hex"] == "abcd"
print("  OK: comando get_attachment:", {k: cmd[k] for k in ("cmd","cdn_id","cdn_number","size")})
# responder com attachment_saved
p._tratar_evento({"event": "attachment_saved", "path": "C:/nonexistent/x.ogg", "bytes": 1234})
time.sleep(0.2)
print("\n=== TODOS OS TESTES PASSARAM ===")
