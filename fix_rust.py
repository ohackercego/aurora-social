import re
p = r"C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs"
s = open(p, encoding="utf-8").read()

# 1. size: u64 -> Option<u32>
s = s.replace("size: a.size,", "size: a.size.unwrap_or(0) as u64,")

# 2. restaurar derive Serialize no GroupItem se perdido
idx = s.find("struct GroupItem")
antes = s[max(0, idx-80):idx]
print("antes de GroupItem:", repr(antes[-70:]))
if "derive" not in antes:
    s = s[:idx] + "#[derive(Serialize)]\n" + s[idx:]
    print("derive restaurado")

open(p, "w", encoding="utf-8").write(s)
print("fix rust ok")
