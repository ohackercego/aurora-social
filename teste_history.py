
import sys, os, json
sys.path.insert(0, r"C:\Users\azure\Downloads\signal\Aurora Social")
os.chdir(r"C:\Users\azure\Downloads\signal\Aurora Social")
from aurora_social.nucleo.contas import Conta
from aurora_social.provedores.signal import ProvedorSignal

salvas = []
conversas = []
class FakeBanco:
    def salvar_conversas(self, cs): conversas.extend(cs)
    def salvar_mensagens(self, ms): salvas.extend(ms)
    def mensagem(self, *a): return None
    def mensagens(self, *a, **k): return []
class FakeBus:
    def publicar(self, e): pass
conta = Conta("t", "signal", "")
p = ProvedorSignal(conta, FakeBus(), FakeBanco(), pasta_sessoes="tmp-hist")
class FS:
    def write(self, x): return len(x)
    def flush(self): pass
p._proc = type("P", (), {"poll": lambda s: None, "stdin": FS()})()

p._tratar_evento({"event": "history_recipient", "id": 1, "aci": "11111111-2222-3333-4444-555555555555",
                  "e164": None, "grupo_master_key_hex": None, "nome": "DukPT"})
p._tratar_evento({"event": "history_recipient", "id": 2, "aci": None, "e164": None,
                  "grupo_master_key_hex": "a"*64, "nome": "Grupo dos Amigos"})
p._tratar_evento({"event": "history_recipient", "id": 3, "aci": None, "e164": None,
                  "grupo_master_key_hex": None, "nome": None})  # self: ignoravel
p._tratar_evento({"event": "history_chat", "id": 10, "recipient_id": 1})
p._tratar_evento({"event": "history_chat", "id": 11, "recipient_id": 2})

# item texto privado recebido
p._tratar_evento({"event": "history_item", "chat_id": 10, "author_id": 1,
                  "date_sent": 1700000000000, "outgoing": False,
                  "texto": "mensagem antiga do historico", "anexos": []})
assert len(salvas) == 1 and salvas[0].conversa_id == "11111111-2222-3333-4444-555555555555"
assert salvas[0].autor == "11111111-2222-3333-4444-555555555555" and not salvas[0].minha
assert conversas[0].nome == "DukPT"
print("1. texto privado OK:", salvas[0].conversa_id[:8], "de", conversas[0].nome)

# item de grupo com audio (voice) + pointer p/ download
p._tratar_evento({"event": "history_item", "chat_id": 11, "author_id": 1,
                  "date_sent": 1700000100000, "outgoing": False,
                  "texto": "", "anexos": [{
                      "file_name": "audio-antigo.ogg", "content_type": "audio/aac",
                      "size": 4321, "cdn_id": None, "cdn_key": "AAABBB-KEY",
                      "cdn_number": 3, "key_b64": "deadbeef", "digest_b64": "cafe",
                      "voice": True}]})
assert len(salvas) == 2
m = salvas[1]
assert m.tipo == "voz" and m.conversa_id == "a"*64, (m.tipo, m.conversa_id[:8])
ex = json.loads(m.extras)
assert ex["cdn_key"] == "AAABBB-KEY" and ex["cdn_number"] == 3 and ex["key_hex"] == "deadbeef"
assert conversas[1].nome == "Grupo dos Amigos" and conversas[1].tipo == "grupo"
print("2. audio em grupo OK: tipo", m.tipo, "extras cdn", ex["cdn_number"])

# minha mensagem enviada do celular (outgoing)
p._tratar_evento({"event": "history_item", "chat_id": 10, "author_id": 3,
                  "date_sent": 1700000200000, "outgoing": True,
                  "texto": "eu mandei isso no celular", "anexos": []})
assert salvas[2].minha is True
print("3. outgoing OK (minha=True)")

# done
p._tratar_evento({"event": "history_done", "itens": 3, "erro": None})
print("\n=== HISTORY HANDLERS OK ===")
