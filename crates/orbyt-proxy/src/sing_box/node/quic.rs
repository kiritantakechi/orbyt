//! The protocols over QUIC, always on TLS: Hysteria 2, Hysteria and TUIC.

use serde_json::json;

use super::{Unsupported, lacking, list, one_of, server, to};
use crate::{model::Ports, sing_box::object::Object, uri::Uri};

/// Hysteria 2, with its hopping ports and its obfuscation.
pub(super) fn hysteria2(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    // Hopping ports are in the authority, `443,20000-30000`, or in `mport`.
    let ports = uri.port_text().ok_or(Unsupported::Malformed("no port"))?;
    let port = uri.port();
    let hopping = uri.query("mport").or(port.is_none().then_some(ports));
    let obfs = one_of("Hysteria 2 obfs", &["salamander"], uri.query("obfs"))?
        .map(|kind| {
            uri.query("obfs-password")
                .map(|password| json!({ "type": kind, "password": password }))
                .ok_or(Unsupported::Malformed("salamander without its password"))
        })
        .transpose()?;
    Ok(to("hysteria2", uri.host())?
        .with("server_port", port)
        .with("server_ports", hopping.map(hops).transpose()?)
        .with("password", uri.user())
        .with("obfs", obfs)
        .with("tls", tls(uri, &["sni", "peer"])?))
}

/// Hysteria, whose link names both bandwidths.
pub(super) fn hysteria(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    one_of("Hysteria over", &["udp"], uri.query("protocol"))?;
    let mbps = |name: &str| {
        uri.query(name)
            .and_then(|mbps| mbps.parse::<u32>().ok())
            .ok_or(Unsupported::Malformed("no upmbps and downmbps"))
    };
    let is_obfuscated = uri.query("obfs").is_none_or(|obfs| obfs == "xplus");
    Ok(server("hysteria", uri)?
        .with("up_mbps", mbps("upmbps")?)
        .with("down_mbps", mbps("downmbps")?)
        .with("auth_str", uri.query("auth"))
        .with("obfs", uri.query("obfsParam").filter(|_| is_obfuscated))
        .with("tls", tls(uri, &["peer", "sni"])?))
}

/// TUIC, its user information `uuid:password`.
pub(super) fn tuic(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let (uuid, password) = uri
        .user_pair()
        .ok_or(Unsupported::Malformed("no uuid:password"))?;
    let congestion_control = one_of(
        "TUIC congestion control",
        &["cubic", "new_reno", "bbr"],
        uri.query("congestion_control"),
    )?;
    let udp_relay_mode = one_of(
        "TUIC UDP relay",
        &["native", "quic"],
        uri.query("udp_relay_mode"),
    )?;
    Ok(server("tuic", uri)?
        .with("uuid", uuid)
        .with("password", password)
        .with("congestion_control", congestion_control)
        .with("udp_relay_mode", udp_relay_mode)
        .with("tls", tls(uri, &["sni", "peer"])?))
}

/// Hysteria's hopping ports, `443,20000-30000`, as sing-box's ranges.
fn hops(ports: &str) -> Result<Vec<String>, Unsupported> {
    list(ports)
        .iter()
        .map(|range| {
            Ports::parse(range)
                .map(|ports| format!("{}:{}", ports.first, ports.last))
                .ok_or(Unsupported::Malformed("a port range that cannot be read"))
        })
        .collect()
}

/// TLS as the QUIC protocols' links give it, always on; the server's name is
/// the first of `sni_names` in the query.
fn tls(uri: &Uri<'_>, sni_names: &[&str]) -> Result<Object, Unsupported> {
    if uri.query("pinSHA256").is_some() {
        return lacking("certificate pinning by the certificate's hash");
    }
    let is_insecure = ["insecure", "allowInsecure", "allow_insecure"]
        .iter()
        .any(|name| uri.flag(name));
    let server_name = sni_names.iter().find_map(|name| uri.query(name));
    Ok(Object::default()
        .with("enabled", true)
        .with("server_name", server_name)
        .with("insecure", is_insecure.then_some(true))
        .with("disable_sni", uri.flag("disable_sni").then_some(true))
        .with("alpn", uri.query("alpn").map(list)))
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::super::tests::{refused, rendered};

    #[test]
    fn quic_protocols_are_tls_always() {
        assert_eq!(
            rendered(
                "hysteria2://a%3Ab@h.example:443/?sni=s.example&insecure=1&obfs=salamander&obfs-password=o#n"
            ),
            json!({
                "type": "hysteria2", "tag": "n", "server": "h.example", "server_port": 443,
                "password": "a:b",
                "obfs": { "type": "salamander", "password": "o" },
                "tls": { "enabled": true, "server_name": "s.example", "insecure": true },
            })
        );
        let hopping = rendered("hy2://pw@h.example:443,20000-30000");
        assert_eq!(
            hopping.get("server_ports").unwrap(),
            &json!(["443:443", "20000:30000"])
        );
        assert!(hopping.get("server_port").is_none());
        let mport = rendered("hy2://pw@h.example:443?mport=1000-2000");
        assert_eq!(mport.get("server_port").unwrap(), 443);
        assert_eq!(mport.get("server_ports").unwrap(), &json!(["1000:2000"]));
        assert_eq!(
            refused("hy2://pw@h.example:443?pinSHA256=AB"),
            "sing-box has no certificate pinning by the certificate's hash"
        );
        assert_eq!(
            rendered(
                "tuic://u:p@t.example:443?congestion_control=bbr&udp_relay_mode=native&alpn=h3&sni=s.example&allow_insecure=1"
            ),
            json!({
                "type": "tuic", "tag": "n", "server": "t.example", "server_port": 443,
                "uuid": "u", "password": "p", "congestion_control": "bbr",
                "udp_relay_mode": "native",
                "tls": { "enabled": true, "server_name": "s.example", "insecure": true, "alpn": ["h3"] },
            })
        );
        assert_eq!(
            rendered(
                "hysteria://h.example:443?protocol=udp&auth=a&peer=s.example&upmbps=50&downmbps=100&obfsParam=o"
            ),
            json!({
                "type": "hysteria", "tag": "n", "server": "h.example", "server_port": 443,
                "up_mbps": 50, "down_mbps": 100, "auth_str": "a", "obfs": "o",
                "tls": { "enabled": true, "server_name": "s.example" },
            })
        );
        assert_eq!(
            refused("hysteria://h.example:443?protocol=faketcp&upmbps=1&downmbps=1"),
            "sing-box has no Hysteria over faketcp"
        );
    }
}
