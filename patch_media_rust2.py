import re
p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
pat = re.compile(r'let attachments: Vec<AttachmentInfo> = dm\.attachments\.iter\(\)\.map\(\|a\| AttachmentInfo \{[^}]*?\}\)\.collect\(\);', re.S)
n = len(pat.findall(s))
s = pat.sub('let attachments: Vec<AttachmentInfo> = dm.attachments.iter().map(pointer_to_info).collect();', s)
open(p, 'w', encoding='utf-8').write(s)
print('substituidos:', n)
