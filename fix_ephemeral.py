# ROOT CAUSE achado: ephemeral_backup_key tem #[serde(skip)] no presage — NAO
# persiste no sqlite. O import_history recarregava o Manager do store -> None.
# Fix: capturar a key na MEMORIA no momento do link (OnceLock) e usar no import.
p = r"C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs"
s = open(p, encoding="utf-8").read()

# 1. OnceLock global (apos os structs no topico, antes do import_history mod)
old = "mod import_history {"
new = """static EPHEMERAL_KEY: std::sync::OnceLock<[u8; 32]> = std::sync::OnceLock::new();

mod import_history {"""
assert old in s
s = s.replace(old, new, 1)

# 2. capturar no LinkDevice handler
old = """                match Manager::link_secondary_device(s, SignalServers::Production, name, tx).await {
                    Ok(mgr) => {
                        let uuid = mgr.registration_data().service_ids.aci.to_string();
                        emit(&Event::Linked { uuid });
                    }"""
new = """                match Manager::link_secondary_device(s, SignalServers::Production, name, tx).await {
                    Ok(mgr) => {
                        let uuid = mgr.registration_data().service_ids.aci.to_string();
                        // a ephemeral_backup_key nao persiste no store (serde skip):
                        // capturar AGORA, em memoria, para o import_history
                        if let Some(k) = mgr.registration_data().ephemeral_backup_key() {
                            let _ = EPHEMERAL_KEY.set(k);
                        }
                        emit(&Event::Linked { uuid });
                    }"""
assert old in s, "link handler anchor"
s = s.replace(old, new, 1)

# 3. load_creds: preferir a key da memoria
old = """        let data = mgr.registration_data();
        Ok(Creds {
            uuid: uuid::Uuid::parse_str(&data.service_ids.aci.to_string())
                .unwrap_or_default(),
            password: data.password().to_string(),
            ephemeral: data.ephemeral_backup_key(),
        })"""
new = """        let data = mgr.registration_data();
        // a key nao persiste (serde skip): usar a capturada no link (memoria)
        let ephemeral = EPHEMERAL_KEY.get().copied().or_else(|| data.ephemeral_backup_key());
        Ok(Creds {
            uuid: uuid::Uuid::parse_str(&data.service_ids.aci.to_string())
                .unwrap_or_default(),
            password: data.password().to_string(),
            ephemeral,
        })"""
assert old in s, "load_creds anchor"
s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8").write(s)
print("OnceLock fix aplicado")
