p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()

# 1. comando novo no enum (antes do ListContacts)
old_cmd = '    ListContacts,'
new_cmd = '''    GetAttachment {
        cdn_id: Option<u64>,
        cdn_key: Option<String>,
        cdn_number: Option<u32>,
        key_hex: String,
        digest_hex: String,
        size: Option<u64>,
        file_name: Option<String>,
        destino: String,
    },
    ListContacts,'''
assert old_cmd in s, 'enum anchor'
s = s.replace(old_cmd, new_cmd, 1)

# 2. Event::AttachmentSaved (antes do fechamento do enum, depois de Sent)
old_ev = '''    Sent {
        timestamp: u64,
    },'''
new_ev = '''    Sent {
        timestamp: u64,
    },
    AttachmentSaved {
        path: String,
        bytes: u64,
    },'''
assert old_ev in s, 'event anchor'
s = s.replace(old_ev, new_ev, 1)
open(p, 'w', encoding='utf-8').write(s)
print('enum Command + Event ok')
