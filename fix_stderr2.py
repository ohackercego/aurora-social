p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()
old = '''        if proc and proc.stderr:
            threading.Thread(target=self._loop_stderr, daemon=True).start()'''
new = '''        if self._proc and self._proc.stderr:
            threading.Thread(target=self._loop_stderr, daemon=True).start()'''
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('corrigido')
