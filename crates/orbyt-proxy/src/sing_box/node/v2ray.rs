//! The links of the V2Ray family: VMess, VLESS and Trojan, and AnyTLS, whose TLS
//! is written as theirs is.

use super::{credential, server, to};
use crate::{
    nodes::{Unsupported, lacking, one_of},
    sing_box::object::Object,
    stream::Stream,
    uri::Uri,
    vmess::Payload,
};

/// The VMess ciphers sing-box has.
const CIPHERS: [&str; 6] = [
    "auto",
    "none",
    "zero",
    "aes-128-gcm",
    "chacha20-poly1305",
    "aes-128-cfb",
];

/// VMess: v2rayN's payload, or a URI as VLESS's.
pub(super) fn vmess(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let Some(payload) = Payload::of(uri) else {
        let outbound = server("vmess", uri)?
            .with("uuid", credential(uri)?)
            .with("security", cipher(uri.query("encryption"))?);
        return Stream::of(uri).apply(outbound, "none");
    };
    let field = |key: &str| payload.field(key);
    let port = payload.port().ok_or(Unsupported::Malformed("no port"))?;
    let uuid = field("id").ok_or(Unsupported::Malformed("no credential"))?;
    let alter_id = field("aid")
        .map(|aid| aid.parse::<u16>())
        .transpose()
        .map_err(|_| Unsupported::Malformed("an alterId that cannot be read"))?;
    let outbound = to("vmess", &field("add").unwrap_or_default())?
        .with("server_port", port)
        .with("uuid", uuid)
        .with("security", cipher(field("scy").as_deref())?)
        .with("alter_id", alter_id.filter(|&alter_id| alter_id != 0));
    Stream::from(&payload).apply(outbound, "none")
}

/// VLESS, without its encryption, which sing-box lacks.
pub(super) fn vless(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    // Its value is the server's public key: the reason leaves it out.
    if uri.query("encryption").is_some_and(|name| name != "none") {
        return lacking("VLESS encryption");
    }
    // `-udp443` is a client's own: it leaves UDP to port 443 to the proxy,
    // as sing-box does.
    let flow = uri
        .query("flow")
        .map(|flow| flow.strip_suffix("-udp443").unwrap_or(flow));
    let flow = one_of("VLESS flow", &["xtls-rprx-vision"], flow)?;
    let stream = Stream::of(uri);
    stream.check_tls_flags(uri)?;
    if flow.is_some() && !(stream.is_bare() && stream.is_over_tls()) {
        return lacking("VLESS flow but over TLS alone");
    }
    let outbound = server("vless", uri)?
        .with("uuid", credential(uri)?)
        .with("flow", flow)
        .with("packet_encoding", packet_encoding(uri)?);
    stream.apply(outbound, "none")
}

/// How a VLESS link has UDP packets carried: XUDP, which is sing-box's own
/// choice, unless it names another.
fn packet_encoding<'a>(uri: &'a Uri<'_>) -> Result<Option<&'a str>, Unsupported> {
    let name = one_of(
        "VLESS packet encoding",
        &["auto", "none", "packetaddr", "xudp"],
        uri.query("packetEncoding"),
    )?;
    Ok(match name {
        Some("auto" | "xudp") => None,
        Some("none") => Some(""),
        other => other,
    })
}

/// Trojan, over TLS unless the link says otherwise.
pub(super) fn trojan(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let outbound = server("trojan", uri)?.with("password", credential(uri)?);
    Stream::of(uri).apply(outbound, "tls")
}

/// AnyTLS, over TLS alone, without a transport.
pub(super) fn anytls(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let stream = Stream::bare_of(uri);
    if stream.security.as_deref() == Some("none") {
        return lacking("anytls:// without TLS");
    }
    let outbound = server("anytls", uri)?.with("password", credential(uri)?);
    stream.apply(outbound, "tls")
}

/// The cipher called `name`, `auto` unless the link names one.
fn cipher(name: Option<&str>) -> Result<String, Unsupported> {
    let name = name.unwrap_or("auto").to_ascii_lowercase();
    one_of("VMess cipher", &CIPHERS, Some(&name))?;
    Ok(name)
}

#[cfg(test)]
mod tests {
    use orbyt_daemon::Base64;
    use serde_json::json;

    use super::super::tests::rendered;

    #[test]
    fn vless_carries_reality_and_vision() {
        assert_eq!(
            rendered(
                "vless://id@hk.example:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=www.example.com&fp=firefox&pbk=jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0&sid=ab&type=tcp&headerType=none#n"
            ),
            json!({
                "type": "vless", "server": "hk.example", "server_port": 443,
                "uuid": "id", "flow": "xtls-rprx-vision",
                "tls": {
                    "enabled": true, "server_name": "www.example.com",
                    "utls": { "enabled": true, "fingerprint": "firefox" },
                    "reality": { "enabled": true, "public_key": "jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0", "short_id": "ab" },
                },
            })
        );
        let tls = rendered(
            "vless://id@h.example:443?security=reality&pbk=jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0",
        );
        assert_eq!(
            tls.pointer("/tls/utls/fingerprint").unwrap(),
            "chrome",
            "REALITY needs uTLS"
        );
    }

    #[test]
    fn vless_is_plain_only_when_the_link_says_nothing_of_tls() {
        let tls = |settings: &str| {
            rendered(&format!("vless://id@h.example:443?{settings}"))
                .get("tls")
                .cloned()
        };
        for settings in ["", "security=none", "tls=0"] {
            assert_eq!(tls(settings), None, "{settings:?}");
        }
        assert_eq!(tls("tls=1"), Some(json!({ "enabled": true })));
        assert_eq!(
            tls("pbk=jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0"),
            tls("security=reality&pbk=jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0")
        );
    }

    #[test]
    fn vmess_reads_v2rayn_s_payload() {
        // {"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,
        //  "scy":"auto","net":"ws","type":"none","host":"cdn.example",
        //  "path":"/v","tls":"tls","sni":"cdn.example"}
        let payload = Base64::encode(
            br#"{"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,"scy":"auto","net":"ws","type":"none","host":"cdn.example","path":"/v","tls":"tls","sni":"cdn.example"}"#,
        );
        assert_eq!(
            rendered(&format!("vmess://{payload}")),
            json!({
                "type": "vmess", "server": "us.example", "server_port": 443,
                "uuid": "x", "security": "auto",
                "transport": { "type": "ws", "path": "/v", "headers": { "Host": "cdn.example" } },
                "tls": { "enabled": true, "server_name": "cdn.example" },
            })
        );
        let grpc = Base64::encode(
            br#"{"add":"g.example","port":8443,"id":"x","aid":"2","net":"grpc","type":"gun","path":"svc","tls":"tls"}"#,
        );
        let grpc = rendered(&format!("vmess://{grpc}"));
        assert_eq!(grpc.get("alter_id").unwrap(), 2);
        assert_eq!(
            grpc.get("transport").unwrap(),
            &json!({ "type": "grpc", "service_name": "svc" })
        );
        assert_eq!(
            rendered("vmess://x@v.example:1?encryption=aes-128-gcm")
                .get("security")
                .unwrap(),
            "aes-128-gcm"
        );
    }
}
