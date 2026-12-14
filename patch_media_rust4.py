p = r'C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs'
s = open(p, encoding='utf-8').read()

anchor = '            Command::SendText {'
bloco = '''            Command::GetAttachment {
                cdn_id,
                cdn_key,
                cdn_number,
                key_hex,
                digest_hex,
                size,
                file_name,
                destino,
            } => {
                let s = store.lock().await.clone();
                match Manager::load_registered(s).await {
                    Ok(mgr) => {
                        let key_bytes: Vec<u8> = (0..key_hex.len())
                            .step_by(2)
                            .map(|i| u8::from_str_radix(&key_hex[i..i + 2], 16).unwrap_or(0))
                            .collect();
                        let digest_bytes: Vec<u8> = (0..digest_hex.len())
                            .step_by(2)
                            .map(|i| u8::from_str_radix(&digest_hex[i..i + 2], 16).unwrap_or(0))
                            .collect();
                        let attachment_identifier = match (cdn_id, cdn_key) {
                            (Some(id), _) => Some(presage::proto::attachment_pointer::
                                AttachmentIdentifier::CdnId(id)),
                            (None, Some(k)) => Some(presage::proto::attachment_pointer::
                                AttachmentIdentifier::CdnKey(k)),
                            _ => None,
                        };
                        let pointer = presage::proto::AttachmentPointer {
                            content_type: Some("application/octet-stream".to_string()),
                            key: Some(key_bytes),
                            size: size.map(|v| v as u32),
                            digest: Some(digest_bytes),
                            cdn_number,
                            attachment_identifier,
                            ..Default::default()
                        };
                        match mgr.get_attachment(&pointer).await {
                            Ok(data) => {
                                let nome = file_name.unwrap_or_else(|| {
                                    format!("attachment-{}", now_ms())
                                });
                                let caminho = std::path::PathBuf::from(&destino).join(&nome);
                                match std::fs::write(&caminho, &data) {
                                    Ok(_) => emit(&Event::AttachmentSaved {
                                        path: caminho.to_string_lossy().to_string(),
                                        bytes: data.len() as u64,
                                    }),
                                    Err(e) => emit(&Event::Error {
                                        message: format!("falha ao salvar: {e}"),
                                    }),
                                }
                            }
                            Err(e) => emit(&Event::Error {
                                message: format!("download falhou: {e}"),
                            }),
                        }
                    }
                    Err(e) => emit(&Event::Error {
                        message: format!("manager: {e}"),
                    }),
                }
            }
'''
assert anchor in s, 'dispatch anchor'
s = s.replace(anchor, bloco + anchor, 1)
open(p, 'w', encoding='utf-8').write(s)
print('dispatch GetAttachment ok')
