
p = r"C:\Users\azure\AppData\Local\hermes\skills\aurora_social-dev\SKILL.md"
s = open(p, encoding="utf-8").read()
marcador = "invisible everywhere)."
idx = s.find(marcador)
assert idx > 0, "marcador nao achado"
fim = s.find("row).", idx)
assert fim > 0, "fim nao achado"
s = s[:idx + len(marcador)] + s[fim + len("row)."):]
open(p, "w", encoding="utf-8").write(s)
print("corrigido")
