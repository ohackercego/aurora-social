p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()

# 1. imports de ErroMidia/DownloadCancelado/armazem
if 'from aurora_social.provedores.base import Provedor' in s and 'ErroMidia' not in s.split('def baixar_arquivo')[0]:
    s = s.replace('from aurora_social.provedores.base import Provedor',
                  'from aurora_social.midia import armazem\nfrom aurora_social.provedores.base import ErroMidia, DownloadCancelado, Provedor', 1)

# 2. _comando_bloqueante + init do estado
old = '    def baixar_arquivo(self, msg, base, progresso, cancelado):'
new = '''    def _comando_bloqueante(self, payload, timeout=180):
        """Manda um comando ao bridge e espera o evento de resposta dele.
        O reply (attachment_saved/error) chega pelo _tratar_evento, que
        grava em self._resposta_download e seta o Event daqui."""
        ev = threading.Event()
        self._resposta_download = {"ev": ev, "payload": None}
        if not self._enviar_cmd(payload):
            return None
        ev.wait(timeout)
        return self._resposta_download.get("payload")

    def baixar_arquivo(self, msg, base, progresso, cancelado):'''
assert old in s, 'anchor baixar'
s = s.replace(old, new, 1)

# 3. init do _resposta_download (antes do _enviar_cmd, um por instancia)
old2 = '    def _enviar_cmd(self, payload):'
assert old2 in s, 'anchor enviar_cmd'
s = s.replace(old2, '    def _enviar_cmd(self, payload):' , 1)  # noop p/ garantir
# inserir a inicializacao no __init__: procurar 'self._meu_uuid =' que e setado no init
import re
m = re.search(r'^        self\._meu_uuid', s, re.M)
if m:
    s = s[:m.start()] + '        self._resposta_download = {"ev": None, "payload": None}\n' + s[m.start():]
else:
    # sem init claro: lazy em _comando_bloqueante (getattr) - garantir via property
    s = s.replace('        ev = threading.Event()',
                  '        if getattr(self, "_resposta_download", None) is None:\n'
                  '            self._resposta_download = {"ev": None, "payload": None}\n'
                  '        ev = threading.Event()', 1)

# 4. captura no _tratar_evento (anchor: 'tipo = evento.get("event")')
old3 = '        tipo = evento.get("event")\n'
new3 = '''        tipo = evento.get("event")
        pend = getattr(self, "_resposta_download", None)
        if tipo in ("attachment_saved", "error") and pend and pend.get("ev") \\
                and not pend["ev"].is_set():
            pend["payload"] = evento
            pend["ev"].set()
            return
'''
assert old3 in s, 'anchor tratar'
s = s.replace(old3, new3, 1)
open(p, 'w', encoding='utf-8').write(s)
print('patch 3 aplicado: imports + bloqueante + captura')
