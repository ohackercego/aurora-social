p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
lines = open(p, encoding='utf-8').read().split('\n')
for i, l in enumerate(lines):
    if 'FramesReader::new(&mbk, factory).await' in l and 'map_err' in l and '\\n' in l:
        # dividir a linha quebrada em duas
        parts = l.split('.await')
        lines[i] = parts[0] + '.await'
        lines.insert(i+1, '                .map_err(|e| format!("archive invalido: {e}"))?;')
        break
open(p, 'w', encoding='utf-8').write('\n'.join(lines))
print('linha corrigida')
