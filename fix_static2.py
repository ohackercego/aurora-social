p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
old = '''mod import_history {
    static EPHEMERAL_KEY: std::sync::OnceLock<[u8; 32]> = std::sync::OnceLock::new();
    //! Link-and-sync: baixa o archive criptografado de historico que o celular
    //! prepara no pareamento, decifra com a ephemeral_backup_key e emite os
    //! frames como eventos history_* para o cliente (Aurora Social).'''
new = '''/// Link-and-sync: baixa o archive criptografado de historico que o celular
/// prepara no pareamento, decifra com a ephemeral_backup_key e emite os
/// frames como eventos history_* para o cliente (Aurora Social).
mod import_history {
    static EPHEMERAL_KEY: std::sync::OnceLock<[u8; 32]> = std::sync::OnceLock::new();'''
assert old in s
s = s.replace(old, new, 1)
open(p, 'w', encoding='utf-8').write(s)
print('comentarios corrigidos')
