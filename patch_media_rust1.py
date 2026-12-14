import re

p = r"C:\Users\azure\Downloads\signal\presage\presage-bridge\src\main.rs"
s = open(p, encoding="utf-8").read()

# 1. AttachmentInfo ganha os campos do pointer (p/ baixar depois)
old = """#[derive(Serialize)]
struct AttachmentInfo {
    file_name: Option<String>,
    content_type: String,
    size: u64,
}"""
new = """#[derive(Serialize)]
struct AttachmentInfo {
    file_name: Option<String>,
    content_type: String,
    size: u64,
    cdn_id: Option<u64>,
    cdn_key: Option<String>,
    cdn_number: Option<u32>,
    key_b64: String,
    digest_b64: String,
    voice: bool,
}"""
assert old in s, "struct AttachmentInfo"
s = s.replace(old, new)

# 2. helper de serializacao dos pointers (2 lugares: receive normal + sync)
helper = """

fn pointer_to_info(a: &presage::proto::AttachmentPointer) -> AttachmentInfo {
    use std::fmt::Write as _;
    let (cdn_id, cdn_key) = match &a.attachment_identifier {
        Some(presage::proto::attachment_pointer::AttachmentIdentifier::CdnId(v)) => {
            (Some(*v), None)
        }
        Some(presage::proto::attachment_pointer::AttachmentIdentifier::CdnKey(k)) => {
            (None, Some(k.clone()))
        }
        None => (None, None),
    };
    let mut key_b64 = String::new();
    if let Some(k) = &a.key {
        for b in k {
            write!(key_b64, "{:02x}", b).ok();
        }
    }
    let mut digest_b64 = String::new();
    if let Some(d) = &a.digest {
        for b in d {
            write!(digest_b64, "{:02x}", b).ok();
        }
    }
    AttachmentInfo {
        file_name: a.file_name.clone(),
        content_type: a.content_type.clone().unwrap_or_else(|| "application/octet-stream".to_string()),
        size: a.size.unwrap_or(0) as u64,
        cdn_id,
        cdn_key,
        cdn_number: a.cdn_number,
        key_b64,
        digest_b64,
        voice: a.flags == Some(presage::proto::attachment_pointer::Flags::VoiceMessage as u32),
    }
}
"""
anchor = "fn pointer_to_info"
if anchor not in s:
    # inserir antes de "fn now_ms" ou do primeiro fn
    m = re.search(r"^fn now_ms", s, re.M)
    if m:
        s = s[:m.start()] + helper.strip() + "\n\n" + s[m.start():]
    else:
        # fallback: antes de "fn main"
        m2 = re.search(r"^fn main", s, re.M)
        s = s[:m2.start()] + helper.strip() + "\n\n" + s[m2.start():]

# 3. substituir as 2 montagens do AttachmentInfo pelo helper
old_map = """let attachments: Vec<AttachmentInfo> = dm.attachments.iter().map(|a| AttachmentInfo {
                                                        file_name: a.file_name.clone(),
                                                        content_type: a.content_type.clone().unwrap_or_else(|| "application/octet-stream".to_string()),
                                                        size: a.size.unwrap_or(0) as u64,
                                                    }).collect();"""
if old_map in s:
    s = s.replace(old_map, "let attachments: Vec<AttachmentInfo> = dm.attachments.iter().map(pointer_to_info).collect();")
else:
    # versao com indentacao diferente: regex
    pat = re.compile(
        r"let attachments: Vec<AttachmentInfo> = dm\.attachments\.iter\(\)\.map\(\|a\| AttachmentInfo \{[^}]*\}\)\.collect\(\);",
        re.S)
    n = len(pat.findall(s))
    s = pat.sub("let attachments: Vec<AttachmentInfo> = dm.attachments.iter().map(pointer_to_info).collect();", s)
    print(f"maps substituidos via regex: {n}")

open(p, "w", encoding="utf-8").write(s)
print("passo 1 (AttachmentInfo + helper) ok")
