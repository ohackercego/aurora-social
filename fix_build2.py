p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()

# (1) .or() com &mut
s = s.replace('*nome = grupo_title.or(nome);',
              '*nome = grupo_title.or_else(|| nome.take());')

# (2) o parse (FramesReader+Varint) roda block_on (nao-Send ok inline)
s = s.replace('''        let factory = CursorFactory::new(&bytes);
        let frames_reader = match FramesReader::new(&mbk, factory).await {
            Ok(f) => f,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("archive invalido: {e}")) });
                return;
            }
        };
        let mut reader = VarintDelimitedReader::new(frames_reader);''',
'''        let factory = CursorFactory::new(&bytes);
        // FramesReader usa Rc por dentro (single-thread): roda com block_on
        // na propria task (o future nunca atravessa threads).
        let leitura = futures::executor::block_on(async {
            let frames_reader = FramesReader::new(&mbk, factory).await?;
            let mut reader = VarintDelimitedReader::new(frames_reader);
            let mut frames: Vec<Vec<u8>> = Vec::new();
            loop {
                match reader.read_next().await {
                    Ok(Some(b)) => frames.push(b.to_vec()),
                    Ok(None) => break,
                    Err(e) => return Err(format!("leitura: {e}")),
                }
            }
            Ok(frames)
        });
        let frames = match leitura {
            Ok(f) => f,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(e) });
                return;
            }
        };''')

# o loop de frames depois: iterar o vec (sem read_next)
old_loop = '''        let mut itens: u64 = 0;
        let mut primeiro = true;
        loop {
            let frame_bytes = match reader.read_next().await {
                Ok(Some(b)) => b,
                Ok(None) => break,
                Err(e) => {
                    emit(&Event::HistoryDone { itens, erro: Some(format!("leitura: {e}")) });
                    return;
                }
            };
            if primeiro {
                primeiro = false; // BackupInfo
                continue;
            }
            match parse_frame(&frame_bytes) {'''
new_loop = '''        let mut itens: u64 = 0;
        for (i, frame_bytes) in frames.iter().enumerate() {
            if i == 0 {
                continue; // BackupInfo
            }
            match parse_frame(frame_bytes) {'''
assert old_loop in s, 'loop anchor'
s = s.replace(old_loop, new_loop, 1)
open(p, 'w', encoding='utf-8').write(s)
print('fixes 2 ok')
