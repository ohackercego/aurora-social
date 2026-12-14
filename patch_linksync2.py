# Adiciona o comando ImportHistory (link-and-sync) ao presage-bridge:
# 1. Command enum: ImportHistory { timeout_secs }
# 2. dispatch: spawna a task de import
# 3. modulo no fim do arquivo: poll transfer_archive -> CDN -> FramesReader ->
#    frames -> eventos history_* pro Python
p = r"C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs"
s = open(p, encoding="utf-8").read()

# 1. Command enum
old = "    LookupUsername {"
new = """    ImportHistory {
        timeout_secs: Option<u64>,
    },
    LookupUsername {"""
assert old in s
s = s.replace(old, new, 1)

# 2. Event enum: history
old = """    AttachmentSaved {
        path: String,
        bytes: u64,
    },"""
new = """    AttachmentSaved {
        path: String,
        bytes: u64,
    },
    HistoryStatus {
        fase: String,
        detalhe: Option<String>,
    },
    HistoryRecipient {
        id: u64,
        aci: Option<String>,
        e164: Option<u64>,
        grupo_master_key_hex: Option<String>,
        nome: Option<String>,
    },
    HistoryChat {
        id: u64,
        recipient_id: u64,
    },
    HistoryItem {
        chat_id: u64,
        author_id: Option<u64>,
        date_sent: u64,
        outgoing: bool,
        texto: Option<String>,
        anexos: Vec<AttachmentInfo>,
    },
    HistoryDone {
        itens: u64,
        erro: Option<String>,
    },"""
assert old in s
s = s.replace(old, new, 1)

# 3. dispatch (antes do fechamento do match — depois do LookupUsername)
old = """            Command::LookupUsername { username } => {
                let s = store.lock().await.clone();
                if let Ok(mut mgr) = Manager::load_registered(s).await {
                    match mgr.lookup_username(&username).await {
                        Ok(aci) => emit(&Event::UsernameLookup { aci: aci.map(|a| format!("{:?}", a)) }),
                        Err(e) => emit(&Event::Error { message: format!("lookup_username failed: {e}") }),
                    }
                }
            }
        }
    }

    Ok(())
}"""
new = """            Command::LookupUsername { username } => {
                let s = store.lock().await.clone();
                if let Ok(mut mgr) = Manager::load_registered(s).await {
                    match mgr.lookup_username(&username).await {
                        Ok(aci) => emit(&Event::UsernameLookup { aci: aci.map(|a| format!("{:?}", a)) }),
                        Err(e) => emit(&Event::Error { message: format!("lookup_username failed: {e}") }),
                    }
                }
            }
            Command::ImportHistory { timeout_secs } => {
                let s = store.lock().await.clone();
                let timeout = timeout_secs.unwrap_or(600);
                tokio::spawn(async move {
                    import_history::run(s, timeout).await;
                });
            }
        }
    }

    Ok(())
}

mod import_history {
    //! Link-and-sync: baixa o archive criptografado de historico que o celular
    //! prepara no pareamento, decifra com a ephemeral_backup_key e emite os
    //! frames como eventos history_* para o cliente (Aurora Social).
    use super::{emit, AttachmentInfo, Event};
    use base64::Engine as _;
    use futures::AsyncReadExt as _;
    use libsignal_account_keys::BackupKey;
    use libsignal_message_backup::frame::{CursorFactory, FramesReader};
    use libsignal_message_backup::key::MessageBackupKey;
    use libsignal_message_backup::parse::VarintDelimitedReader;
    use presage::Manager;

    const SERVICE: &str = "https://textsecure-service.whispersystems.org";

    pub async fn run(store: std::sync::Arc<tokio::sync::Mutex<presage_store_sqlite::SqliteStore>>, timeout_secs: u64) {
        let aci = match load_creds(&store).await {
            Ok(c) => c,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(e) });
                return;
            }
        };
        if aci.ephemeral.is_none() {
            emit(&Event::HistoryDone {
                itens: 0,
                erro: Some("celular nao ofereceu historico (pareie de novo e escolha Transferir historico)".into()),
            });
            return;
        }
        emit(&Event::HistoryStatus {
            fase: "aguardando_archive".into(),
            detalhe: None,
        });

        // 1. poll GET /v1/devices/transfer_archive (204 = ainda nao pronto)
        let (cdn, cdn_key) = match poll_archive(&aci, timeout_secs).await {
            Ok(v) => v,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(e) });
                return;
            }
        };
        emit(&Event::HistoryStatus {
            fase: "baixando".into(),
            detalhe: Some(format!("cdn{cdn}")),
        });

        // 2. baixa do CDN de midias
        let host = match cdn {
            2 => "https://cdn2.signal.org".to_string(),
            3 => "https://cdn3.signal.org".to_string(),
            other => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("cdn desconhecido: {other}")) });
                return;
            }
        };
        let url = format!("{host}/attachments/{cdn_key}");
        let client = match reqwest::Client::builder().user_agent("Aurora Social").build() {
            Ok(c) => c,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("http client: {e}")) });
                return;
            }
        };
        let bytes = match client.get(&url).send().await {
            Ok(r) if r.status().is_success() => match r.bytes().await {
                Ok(b) => b.to_vec(),
                Err(e) => {
                    emit(&Event::HistoryDone { itens: 0, erro: Some(format!("download: {e}")) });
                    return;
                }
            },
            Ok(r) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("CDN {}: {}", r.status(), url)) });
                return;
            }
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("download: {e}")) });
                return;
            }
        };
        emit(&Event::HistoryStatus {
            fase: "processando".into(),
            detalhe: Some(format!("{} bytes", bytes.len())),
        });

        // 3. decifra + valida (FramesReader: HMAC + AES-CBC + gzip)
        let backup_key = BackupKey(aci.ephemeral.unwrap());
        let backup_id = backup_key.derive_backup_id(&presage::libsignal_service::protocol::Aci::from(aci.uuid));
        let mbk = MessageBackupKey::derive::<{ BackupKey::VERSION }>(&backup_key, &backup_id, None);
        let factory = CursorFactory::new(&bytes);
        let frames_reader = match FramesReader::new(&mbk, factory).await {
            Ok(f) => f,
            Err(e) => {
                emit(&Event::HistoryDone { itens: 0, erro: Some(format!("archive invalido: {e}")) });
                return;
            }
        };
        let mut reader = VarintDelimitedReader::new(frames_reader);

        // 4. frames: BackupInfo primeiro (skip), depois Frame
        let mut itens: u64 = 0;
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
            match parse_frame(&frame_bytes) {
                Ok(Eventos::Recipient(ev)) => emit(&ev),
                Ok(Eventos::Chat(ev)) => emit(&ev),
                Ok(Eventos::Item(ev)) => {
                    itens += 1;
                    emit(&ev);
                }
                Err(_) => {} // frame ignoravel (account, stickers, updates)
            }
        }
        emit(&Event::HistoryDone { itens, erro: None });
    }

    struct Creds {
        uuid: uuid::Uuid,
        password: String,
        ephemeral: Option<[u8; 32]>,
    }

    async fn load_creds(
        store: &std::sync::Arc<tokio::sync::Mutex<presage_store_sqlite::SqliteStore>>,
    ) -> Result<Creds, String> {
        let s = store.lock().await.clone();
        let mgr = Manager::load_registered(s)
            .await
            .map_err(|e| format!("nao registrado: {e}"))?;
        let data = mgr.registration_data();
        Ok(Creds {
            uuid: *data.service_ids.aci.service_id_uuid(),
            password: data.password.clone(),
            ephemeral: data.ephemeral_backup_key(),
        })
    }

    async fn poll_archive(creds: &Creds, timeout_secs: u64) -> Result<(u32, String), String> {
        let auth = format!(
            "Basic {}",
            base64::engine::general_purpose::STANDARD
                .encode(format!("{}:{}", creds.uuid, creds.password))
        );
        let client = reqwest::Client::builder()
            .user_agent("Aurora Social")
            .timeout(std::time::Duration::from_secs(timeout_secs.min(900) + 30))
            .build()
            .map_err(|e| format!("http client: {e}"))?;
        let prazo = std::time::Instant::now() + std::time::Duration::from_secs(timeout_secs);
        loop {
            if std::time::Instant::now() >= prazo {
                return Err("tempo esgotado aguardando o celular preparar o archive".into());
            }
            let chunk = 300u64.min((prazo - std::time::Instant::now()).as_secs()).max(1);
            let resp = client
                .get(format!("{SERVICE}/v1/devices/transfer_archive"))
                .query(&[("timeout", chunk.to_string())])
                .header("Authorization", &auth)
                .header("X-Signal-Agent", "Aurora Social")
                .send()
                .await
                .map_err(|e| format!("poll: {e}"))?;
            match resp.status().as_u16() {
                204 => continue, // ainda preparando
                200 => {
                    let body: serde_json::Value = resp.json().await.map_err(|e| format!("json: {e}"))?;
                    if let Some(err) = body.get("error").and_then(|v| v.as_str()) {
                        return Err(format!("celular reportou: {err}"));
                    }
                    let cdn = body.get("cdn").and_then(|v| v.as_u64()).unwrap_or(3) as u32;
                    let key = body
                        .get("key")
                        .and_then(|v| v.as_str())
                        .ok_or("resposta sem key")?
                        .to_string();
                    return Ok((cdn, key));
                }
                s => return Err(format!("transfer_archive HTTP {s}")),
            }
        }
    }

    // ---- protobuf manual (prost) do backup v2 — so os frames que uso ----

    #[derive(Clone, PartialEq, prost::Message)]
    struct Frame {
        #[prost(message, optional, tag = "2")]
        pub recipient: Option<Recipient>,
        #[prost(message, optional, tag = "3")]
        pub chat: Option<Chat>,
        #[prost(message, optional, tag = "4")]
        pub chat_item: Option<ChatItem>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct Recipient {
        #[prost(uint64, tag = "1")]
        pub id: u64,
        #[prost(message, optional, tag = "2")]
        pub contact: Option<Contact>,
        #[prost(message, optional, tag = "3")]
        pub group: Option<Group>,
        #[prost(message, optional, tag = "5")]
        pub r#self: Option<SelfUser>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct Contact {
        #[prost(bytes = "vec", optional, tag = "1")]
        pub aci: Option<Vec<u8>>,
        #[prost(uint64, optional, tag = "4")]
        pub e164: Option<u64>,
        #[prost(string, optional, tag = "11")]
        pub profile_given_name: Option<String>,
        #[prost(string, optional, tag = "12")]
        pub profile_family_name: Option<String>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct Group {
        #[prost(bytes = "vec", tag = "1")]
        pub master_key: Vec<u8>,
        #[prost(message, optional, tag = "5")]
        pub snapshot: Option<GroupSnapshot>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct GroupSnapshot {
        #[prost(message, optional, tag = "2")]
        pub title: Option<GroupAttributeBlob>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct GroupAttributeBlob {
        #[prost(string, optional, tag = "1")]
        pub title: Option<String>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct SelfUser {}

    #[derive(Clone, PartialEq, prost::Message)]
    struct Chat {
        #[prost(uint64, tag = "1")]
        pub id: u64,
        #[prost(uint64, tag = "2")]
        pub recipient_id: u64,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct ChatItem {
        #[prost(uint64, tag = "1")]
        pub chat_id: u64,
        #[prost(uint64, tag = "2")]
        pub author_id: u64,
        #[prost(uint64, tag = "3")]
        pub date_sent: u64,
        #[prost(message, optional, tag = "8")]
        pub incoming: Option<IncomingMessageDetails>,
        #[prost(message, optional, tag = "9")]
        pub outgoing: Option<OutgoingMessageDetails>,
        #[prost(message, optional, tag = "11")]
        pub standard_message: Option<StandardMessage>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct IncomingMessageDetails {
        #[prost(uint64, tag = "1")]
        pub date_received: u64,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct OutgoingMessageDetails {
        #[prost(uint64, tag = "2")]
        pub date_received: u64,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct StandardMessage {
        #[prost(message, optional, tag = "2")]
        pub text: Option<Text>,
        #[prost(message, repeated, tag = "3")]
        pub attachments: Vec<MessageAttachment>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct Text {
        #[prost(string, tag = "1")]
        pub body: String,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct MessageAttachment {
        #[prost(message, optional, tag = "1")]
        pub pointer: Option<FilePointer>,
        #[prost(enumeration = "AttachmentFlag", tag = "2")]
        pub flag: i32,
    }

    #[derive(Clone, Copy, Debug, PartialEq, Eq, prost::Enumeration)]
    enum AttachmentFlag {
        None = 0,
        VoiceMessage = 1,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct FilePointer {
        #[prost(string, optional, tag = "4")]
        pub content_type: Option<String>,
        #[prost(string, optional, tag = "7")]
        pub file_name: Option<String>,
        #[prost(message, optional, tag = "13")]
        pub locator_info: Option<LocatorInfo>,
    }

    #[derive(Clone, PartialEq, prost::Message)]
    struct LocatorInfo {
        #[prost(bytes = "vec", optional, tag = "1")]
        pub key: Option<Vec<u8>>,
        #[prost(uint32, optional, tag = "3")]
        pub size: Option<u32>,
        #[prost(string, optional, tag = "4")]
        pub transit_cdn_key: Option<String>,
        #[prost(uint32, optional, tag = "5")]
        pub transit_cdn_number: Option<u32>,
        #[prost(bytes = "vec", optional, tag = "11")]
        pub encrypted_digest: Option<Vec<u8>>,
    }

    enum Eventos {
        Recipient(Event),
        Chat(Event),
        Item(Event),
    }

    fn parse_frame(bytes: &[u8]) -> Result<Eventos, ()> {
        let frame = Frame::decode(bytes).map_err(|_| ())?;
        if let Some(r) = frame.recipient {
            let (aci, e164, grupo, nome) = (
                r.contact.as_ref().and_then(|c| c.aci.clone()),
                r.contact.as_ref().and_then(|c| c.e164),
                r.group.as_ref().map(|g| hex::encode(&g.master_key)),
                r.contact.as_ref().map(|c| {
                    let mut n = c.profile_given_name.clone().unwrap_or_default();
                    if let Some(f) = &c.profile_family_name {
                        if !f.is_empty() {
                            if !n.is_empty() {
                                n.push(' ');
                            }
                            n.push_str(f);
                        }
                    }
                    n
                }),
            );
            if aci.is_none() && e164.is_none() && grupo.is_none() {
                return Err(()); // self/releaseNotes/callLink: sem utilidade
            }
            let grupo_title = r.group.as_ref().and_then(|g| {
                g.snapshot.as_ref().and_then(|s| s.title.as_ref()).and_then(|t| t.title.clone())
            });
            let mut ev = Event::HistoryRecipient {
                id: r.id,
                aci: aci.map(|b| bytes_to_uuid(&b)),
                e164,
                grupo_master_key_hex: grupo,
                nome: None,
            };
            // nome: para grupo usa o titulo; para contato, o nome do perfil
            if let Event::HistoryRecipient { nome, .. } = &mut ev {
                *nome = grupo_title.or(nome);
            }
            let _ = nome;
            return Ok(Eventos::Recipient(ev));
        }
        if let Some(c) = frame.chat {
            return Ok(Eventos::Chat(Event::HistoryChat {
                id: c.id,
                recipient_id: c.recipient_id,
            }));
        }
        if let Some(item) = frame.chat_item {
            let sm = match item.standard_message {
                Some(sm) => sm,
                None => return Err(()), // stickers/updates/polls: fora do v1
            };
            let texto = sm.text.as_ref().map(|t| t.body.clone());
            let anexos: Vec<AttachmentInfo> = sm
                .attachments
                .iter()
                .filter_map(|a| {
                    let p = a.pointer.as_ref()?;
                    let loc = p.locator_info.as_ref()?;
                    // sem transit info = midia expirada/so local: nao da p/ baixar
                    let cdn_key = loc.transit_cdn_key.clone()?;
                    Some(AttachmentInfo {
                        file_name: p.file_name.clone(),
                        content_type: p
                            .content_type
                            .clone()
                            .unwrap_or_else(|| "application/octet-stream".into()),
                        size: loc.size.unwrap_or(0) as u64,
                        cdn_id: None,
                        cdn_key: Some(cdn_key),
                        cdn_number: loc.transit_cdn_number,
                        key_b64: loc.key.clone().map(hex::encode).unwrap_or_default(),
                        digest_b64: loc.encrypted_digest.clone().map(hex::encode).unwrap_or_default(),
                        voice: a.flag == AttachmentFlag::VoiceMessage as i32,
                    })
                })
                .collect();
            return Ok(Eventos::Item(Event::HistoryItem {
                chat_id: item.chat_id,
                author_id: Some(item.author_id),
                date_sent: item.date_sent,
                outgoing: item.outgoing.is_some(),
                texto,
                anexos,
            }));
        }
        Err(())
    }

    fn bytes_to_uuid(b: &[u8]) -> String {
        if b.len() == 16 {
            uuid::Uuid::from_slice(b).map(|u| u.to_string()).unwrap_or_default()
        } else {
            hex::encode(b)
        }
    }
}"""
assert old in s, "dispatch anchor"
s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8").write(s)
print("ImportHistory implementado no main.rs")
