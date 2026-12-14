p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()

# 1. _comando_bloqueante: manda o cmd e espera o evento de resposta num Event()
old = '    def baixar_arquivo(self, msg, base, progresso, cancelado):'
new = '''    def _comando_bloqueante(self, payload, timeout=180):
        """Manda um comando ao bridge e espera o evento de resposta dele.
        O reply (attachment_saved/error) e entregue pelo _tratar_evento no
        self._resposta_download; aqui so espero o Event ser setado."""
        ev = threading.Event()
        self._resposta_download = {"ev": ev, "payload": None}
        if not self._enviar_cmd(payload):
            return None
        ev.wait(timeout)
        return self._resposta_download.get("payload")

    def baixar_arquivo(self, msg, base, progresso, cancelado):'''
assert old in s
s = s.replace(old, new, 1)

# 2. init do _resposta_download no __init__
old_init = '        self._ultimo_destino = '
if old_init in s:
    s = s.replace(old_init, '        self._resposta_download = {"ev": None, "payload": None}\n' + old_init, 1)
else:
    # procurar __init__ e inserir no fim
    import re
    m = re.search(r'(def __init__\(self[^)]*\):(?:\n        .*)+)', s)
    # fallback: antes de _enviar_cmd
    old2 = '    def _enviar_cmd(self, payload):'
    s = s.replace(old2, '        self._resposta_download = {"ev": None, "payload": None}\n\n' + old2, 1)

# 3. _tratar_evento: capturar attachment_saved e error quando ha download pendente
old_trat = '        if tipo == "error":'
if old_trat not in s:
    old_trat = '        tipo = evento.get("event", "")'
    new_trat = '''        tipo = evento.get("event", "")
        if tipo in ("attachment_saved", "error") and getattr(self, "_resposta_download", None):
            pend = self._resposta_download
            if pend.get("ev") is not None and not pend["ev"].is_set():
                pend["payload"] = evento
                pend["ev"].set()
                if tipo == "attachment_saved":
                    return  # consumido pelo baixar_arquivo
                # error: tambem pode ser do download; consumir se pendente
                return'''
    assert old_trat in s, 'tratar anchor'
    s = s.replace(old_trat, new_trat, 1)
open(p, 'w', encoding='utf-8').write(s)
print('comando bloqueante + captura ok')
