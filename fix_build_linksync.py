# Fix dos 6 erros de compilacao:
# 1. r#self -> self_user (prost name)
# 2. aci ja e Uuid (remover service_id_uuid)
# 3. password privada -> adicionar pub fn password() no presage (checkout local)
# 4. reqwest 0.13: query inline no URL
# 5. run() recebe Arc<Mutex<SqliteStore>>: embrulhar no dispatch
# 6. prost::Message::decode: import
p1 = r"C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs"
s = open(p1, encoding="utf-8").read()

# 1. r#self
s = s.replace('''    #[derive(Clone, PartialEq, prost::Message)]
    struct Recipient {
        #[prost(uint64, tag = "1")]
        pub id: u64,
        #[prost(message, optional, tag = "2")]
        pub contact: Option<Contact>,
        #[prost(message, optional, tag = "3")]
        pub group: Option<Group>,
        #[prost(message, optional, tag = "5")]
        pub r#self: Option<SelfUser>,
    }''', '''    #[derive(Clone, PartialEq, prost::Message)]
    struct Recipient {
        #[prost(uint64, tag = "1")]
        pub id: u64,
        #[prost(message, optional, tag = "2")]
        pub contact: Option<Contact>,
        #[prost(message, optional, tag = "3")]
        pub group: Option<Group>,
        #[prost(message, optional, tag = "5", name = "self")]
        pub self_user: Option<SelfUser>,
    }''')

# 2. aci e Uuid direto
s = s.replace("uuid: *data.service_ids.aci.service_id_uuid(),",
              "uuid: data.service_ids.aci,")
# o tipo do Creds.uuid: Uuid. Aci::from(aci.uuid) depois — aci.uuid ja e Uuid;
# presage Aci derefs? data.service_ids.aci e Aci. .to_string() dava Uuid string.
# O erro disse que e uuid::Uuid — mas o campo e Aci. Aci implements Into<Uuid>?
# Seguro: parse do to_string(). Usar: uuid: uuid::Uuid::parse_str(
#     &data.service_ids.aci.to_string()).unwrap_or_default()

s = s.replace("uuid: data.service_ids.aci,",
              """uuid: uuid::Uuid::parse_str(&data.service_ids.aci.to_string())
                .unwrap_or_default(),""")

# 3. password: usar novo accessor (ver patch do presage abaixo)
s = s.replace("password: data.password.clone(),",
              "password: mgr_password.clone(),")

# 4. query inline
s = s.replace('''            let resp = client
                .get(format!("{SERVICE}/v1/devices/transfer_archive"))
                .query(&[("timeout", chunk.to_string())])
                .header("Authorization", &auth)''', '''            let resp = client
                .get(format!("{SERVICE}/v1/devices/transfer_archive?timeout={chunk}"))
                .header("Authorization", &auth)''')

# 5. run recebe o store clonado simples (nao Arc)
s = s.replace('''    pub async fn run(store: std::sync::Arc<tokio::sync::Mutex<presage_store_sqlite::SqliteStore>>, timeout_secs: u64) {''',
              '''    pub async fn run(store: presage_store_sqlite::SqliteStore, timeout_secs: u64) {''')
s = s.replace('''                tokio::spawn(async move {
                    import_history::run(s, timeout).await;
                });''', '''                tokio::spawn(async move {
                    import_history::run(s, timeout).await;
                });''')
# dispatch: s ja e SqliteStore clonado — ok agora.

# 6. import do prost::Message no modulo
s = s.replace('''    use presage::Manager;''',
              '''    use presage::Manager;
    use prost::Message as _;''')

# remover import nao usado
s = s.replace('''    use base64::Engine as _;
    use futures::AsyncReadExt as _;
''', '''    use base64::Engine as _;
''')

# mgr_password: no load_creds pegar ANTES de devolver (data pega emprestado do mgr)
s = s.replace('''    async fn load_creds(
        store: &std::sync::Arc<tokio::sync::Mutex<presage_store_sqlite::SqliteStore>>,
    ) -> Result<Creds, String> {
        let s = store.lock().await.clone();
        let mgr = Manager::load_registered(s)
            .await
            .map_err(|e| format!("nao registrado: {e}"))?;
        let data = mgr.registration_data();
        Ok(Creds {
            uuid: uuid::Uuid::parse_str(&data.service_ids.aci.to_string())
                .unwrap_or_default(),
            password: mgr_password.clone(),
            ephemeral: data.ephemeral_backup_key(),
        })
    }''', '''    async fn load_creds(
        store: &presage_store_sqlite::SqliteStore,
    ) -> Result<Creds, String> {
        let mgr = Manager::load_registered(store.clone())
            .await
            .map_err(|e| format!("nao registrado: {e}"))?;
        let data = mgr.registration_data();
        Ok(Creds {
            uuid: uuid::Uuid::parse_str(&data.service_ids.aci.to_string())
                .unwrap_or_default(),
            password: data.password().to_string(),
            ephemeral: data.ephemeral_backup_key(),
        })
    }''')

# chamada load_creds(&store) — store agora e SqliteStore
s = s.replace("let aci = match load_creds(&store).await {",
              "let aci = match load_creds(&store).await {")

open(p1, "w", encoding="utf-8").write(s)
print("main.rs fixes ok")

# 3b. presage: adicionar pub fn password() em RegistrationData
p2 = r"C:\Users\azure\Downloads\signal\presage\presage\src\manager\registered.rs"
s2 = open(p2, encoding="utf-8").read()
old = '''    pub fn ephemeral_backup_key(&self) -> Option<[u8; 32]> {'''
new = '''    pub fn password(&self) -> &str {
        &self.password
    }

    pub fn ephemeral_backup_key(&self) -> Option<[u8; 32]> {'''
assert old in s2
s2 = s2.replace(old, new, 1)
open(p2, "w", encoding="utf-8").write(s2)
print("presage: password() accessor ok")
