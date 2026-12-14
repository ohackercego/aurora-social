p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()

# 1. drenar stderr numa thread (evita pipe cheio que trava/mata o bridge)
old_thread = '        self._thread_leitura.start()\n'
new_thread = '''        self._thread_leitura.start()
        if proc and proc.stderr:
            threading.Thread(target=self._loop_stderr, daemon=True).start()\n'''
assert old_thread in s, 'thread anchor'
s = s.replace(old_thread, new_thread, 1)

# 2. _loop_stderr + log do stderr no fim da leitura
old_loop = '    def _loop_leitura(self):\n'
new_loop = '''    def _loop_stderr(self):
        proc = self._proc
        if not proc or not proc.stderr:
            return
        try:
            for linha in proc.stderr:
                if linha.strip():
                    log.info("bridge stderr: %s", linha.strip()[:300])
        except Exception:
            pass

    def _loop_leitura(self):\n'''
assert old_loop in s, 'loop anchor'
s = s.replace(old_loop, new_loop, 1)
open(p, 'w', encoding='utf-8').write(s)
print('stderr drenado + logado')
