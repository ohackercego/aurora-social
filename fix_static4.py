p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
s = s.replace('let _ = EPHEMERAL_KEY.set(k);',
              'let _ = import_history::EPHEMERAL_KEY.set(k);')
open(p, 'w', encoding='utf-8').write(s)
print('path completo ok')
