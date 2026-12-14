import re

# 1) presage/linking.rs: adiciona capabilities=backup5 no URL do QR
p = r"C:\Users\azure\Downloads\signal\presage\presage\src\manager\linking.rs"
s = open(p, encoding="utf-8").read()
old = '''                if let Some(SecondaryDeviceProvisioning::Url(url)) = rx.next().await {
                    debug!("generating qrcode from provisioning link: {}", &url);
                    if provisioning_link_channel.send(url).is_err() {
                        return Err(Error::LinkingError);
                    }
                } else {'''
new = '''                if let Some(SecondaryDeviceProvisioning::Url(mut url)) = rx.next().await {
                    // Me Protect/Aurora Social: anuncia suporte a link-and-sync
                    // (transferencia de historico no pareamento). O celular le a
                    // capability no proprio QR e oferta o archive criptografado.
                    url.query_pairs_mut().append_pair("capabilities", "backup3,backup5");
                    debug!("generating qrcode from provisioning link: {}", &url);
                    if provisioning_link_channel.send(url).is_err() {
                        return Err(Error::LinkingError);
                    }
                } else {'''
assert old in s, "linking anchor"
s = s.replace(old, new, 1)
open(p, "w", encoding="utf-8").write(s)
print("1. linking.rs: capability backup3,backup5 no QR")
