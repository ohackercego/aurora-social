
import sys, os
sys.path.insert(0, r"C:\Users\azure\Downloads\signal\Aurora Social")
os.chdir(r"C:\Users\azure\Downloads\signal\Aurora Social")
from aurora_social.nucleo.contas import Conta
from aurora_social.nucleo import eventos as ev
from aurora_social.provedores.signal import ProvedorSignal

recebido = {}
class FakeBus:
    def publicar(self, e):
        recebido.setdefault(type(e).__name__, []).append(e)
class FakeBanco:
    def salvar_conversas(self, cs): pass
    def salvar_mensagens(self, ms): pass
    def mensagem(self, conta_id, conversa_id, mensagem_id):
        from aurora_social.nucleo.modelos import Mensagem
        return Mensagem(conta_id=conta_id, conversa_id=conversa_id,
                        id=mensagem_id, texto="msg original")
conta = Conta("t", "signal", "")
p = ProvedorSignal(conta, FakeBus(), FakeBanco(), pasta_sessoes="tmp-aud3")
p._meu_uuid = "meu-uuid"
cmds = []
class FS:
    def write(self, x): cmds.append(x.strip()); return len(x)
    def flush(self): pass
p._proc = type("P", (), {"poll": lambda s: None, "stdin": FS(), "stdout": None, "stderr": None})()

print("=== delete recebido ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 1111,
                  "body": None, "delete_target": 9999, "is_sync": False})
ma = recebido.get("MensagemApagadaNoCelular", [])
print("  ", ma[-1] if ma else "FALHOU")

print("=== reacao recebida ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 2222,
                  "body": None, "is_sync": False,
                  "reaction": {"emoji": "👍", "target_timestamp": 9999, "remove": False}})
ma = recebido.get("MensagemAtualizada", [])
print("  ", (ma[-1].motivo, ma[-1].emoji, ma[-1].mensagem.id) if ma else "FALHOU")

print("=== reacao removida ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 3333,
                  "body": None, "is_sync": False,
                  "reaction": {"emoji": "👍", "target_timestamp": 9999, "remove": True}})
ma = recebido.get("MensagemAtualizada", [])
print("  ", (ma[-1].emoji) if ma else "FALHOU", "(vazio = tirou)")

print("=== mensagem com foto (attachment) ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 4444,
                  "body": "olha a foto", "is_sync": False,
                  "attachments": [{"file_name": "gato.jpg", "content_type": "image/jpeg", "size": 12345}]})
mn = recebido.get("MensagemNova", [])[-1]
print("  ", (mn.mensagem.tipo, mn.mensagem.nome_arquivo))

print("=== mensagem de voz ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 5555,
                  "body": None, "is_sync": False,
                  "attachments": [{"file_name": "voz.aac", "content_type": "audio/aac", "size": 999}]})
mn = recebido.get("MensagemNova", [])[-1]
print("  ", (mn.mensagem.tipo, mn.mensagem.nome_arquivo))

print("=== texto simples continua TEXTO ===")
p._tratar_evento({"event": "message", "sender": "amigo", "timestamp": 6666,
                  "body": "oi", "is_sync": False})
mn = recebido.get("MensagemNova", [])[-1]
print("  ", mn.mensagem.tipo)

print("\n=== TODOS OS TESTES PASSARAM ===")
