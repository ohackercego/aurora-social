p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()
s = s.replace('let frames_reader = FramesReader::new(&mbk, factory).await?;',
              'let frames_reader = FramesReader::new(&mbk, factory).await\\n                .map_err(|e| format!("archive invalido: {e}"))?;')
open(p, 'w', encoding='utf-8').write(s)
print('ok')
