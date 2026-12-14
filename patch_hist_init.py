p = r'C:\Users\azure\Downloads\signal\Aurora Social\aurora_social\provedores\signal.py'
s = open(p, encoding='utf-8').read()
old = '''        elif tipo == "history_recipient":
            # mapa recipient_id -> dados (usado pelos history_item)
            self._hist_recipientes[evento.get("id")] = {'''
new = '''        elif tipo == "history_recipient":
            # mapa recipient_id -> dados (usado pelos history_item)
            if not hasattr(self, "_hist_recipientes"):
                self._hist_recipientes = {}
                self._hist_chats = {}
            self._hist_recipientes[evento.get("id")] = {'''
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('init lazy ok')
