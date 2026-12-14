p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
s = s.replace('''static EPHEMERAL_KEY: std::sync::OnceLock<[u8; 32]> = std::sync::OnceLock::new();

mod import_history {''', '''mod import_history {
    static EPHEMERAL_KEY: std::sync::OnceLock<[u8; 32]> = std::sync::OnceLock::new();''')
open(p, 'w', encoding='utf-8').write(s)
print('static movido para dentro do mod')
