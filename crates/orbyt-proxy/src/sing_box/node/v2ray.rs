//! The links of the V2Ray family: VMess, VLESS and Trojan, and AnyTLS, whose TLS
//! is written as theirs is.

use super::{Unsupported, credential, lacking, one_of, server, stream::Stream, to};
use crate::{sing_box::object::Object, uri::Uri, vmess::Payload};

/// VMess: v2rayN's payload, or a URI as VLESS's.
pub(super) fn vmess(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let Some(payload) = Payload::of(uri) else {
        let outbound = server("vmess", uri)?
            .with("uuid", credential(uri)?)
            .with("security", uri.query("encryption").unwrap_or("auto"));
        return Stream::of(uri).apply(outbound, "none");
    };
    let field = |key: &str| payload.field(key);
    let port = field("port")
        .and_then(|port| port.parse::<u16>().ok())
        .ok_or(Unsupported::Malformed("no port"))?;
    let uuid = field("id").ok_or(Unsupported::Malformed("no credential"))?;
    let alter_id = field("aid")
        .map(|aid| aid.parse::<u16>())
        .transpose()
        .map_err(|_| Unsupported::Malformed("an alterId that is no number"))?;
    let outbound = to("vmess", &field("add").unwrap_or_default())?
        .with("server_port", port)
        .with("uuid", uuid)
        .with(
            "security",
            field("scy").unwrap_or_else(|| "auto".to_owned()),
        )
        .with("alter_id", alter_id.filter(|&alter_id| alter_id != 0));
    Stream::from(&payload).apply(outbound, "none")
}

/// VLESS, without its encryption, which sing-box lacks.
pub(super) fn vless(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    // Its value is the server's public key: the reason leaves it out.
    if uri.query("encryption").is_some_and(|name| name != "none") {
        return lacking("VLESS encryption");
    }
    let flow = one_of("VLESS flow", &["xtls-rprx-vision"], uri.query("flow"))?;
    let outbound = server("vless", uri)?
        .with("uuid", credential(uri)?)
        .with("flow", flow);
    Stream::of(uri).apply(outbound, "none")
}

/// Trojan, over TLS unless the link says otherwise.
pub(super) fn trojan(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let outbound = server("trojan", uri)?.with("password", credential(uri)?);
    Stream::of(uri).apply(outbound, "tls")
}

/// AnyTLS, over TLS alone: it has no transport and no REALITY.
pub(super) fn anytls(uri: &Uri<'_>) -> Result<Object, Unsupported> {
    let outbound = server("anytls", uri)?.with("password", credential(uri)?);
    Stream::tls_of(uri).apply(outbound, "tls")
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::super::tests::{refused, rendered};

    #[test]
    fn vless_carries_reality_and_vision() {
        assert_eq!(
            rendered(
                "vless://id@hk.example:443?encryption=none&flow=xtls-rprx-vision&security=reality&sni=www.example.com&fp=firefox&pbk=KEY&sid=ab&type=tcp&headerType=none#n"
            ),
            json!({
                "type": "vless", "tag": "n", "server": "hk.example", "server_port": 443,
                "uuid": "id", "flow": "xtls-rprx-vision",
                "tls": {
                    "enabled": true, "server_name": "www.example.com",
                    "utls": { "enabled": true, "fingerprint": "firefox" },
                    "reality": { "enabled": true, "public_key": "KEY", "short_id": "ab" },
                },
            })
        );
        let tls = rendered("vless://id@h.example:443?security=reality&pbk=K");
        assert_eq!(
            tls.pointer("/tls/utls/fingerprint").unwrap(),
            "chrome",
            "REALITY needs uTLS"
        );
    }

    #[test]
    fn vless_left_out_where_sing_box_lacks() {
        assert_eq!(
            refused("vless://id@h.example:443?encryption=mlkem768x25519plus.native.0rtt.x"),
            "sing-box has no VLESS encryption"
        );
        assert_eq!(
            refused("vless://id@h.example:443?type=xhttp&security=tls"),
            "sing-box has no XHTTP transport"
        );
        assert_eq!(
            refused("vless://id@h.example:443?type=kcp"),
            "sing-box has no mKCP transport"
        );
        assert_eq!(
            refused("vless://id@h.example:443?security=tls&fp=unsafe"),
            "sing-box has no uTLS fingerprint unsafe"
        );
        assert_eq!(
            refused("vless://id@h.example:443?security=reality"),
            "the link has REALITY without its public key"
        );
        assert_eq!(refused("vless://id@h.example"), "the link has no port");
    }

    #[test]
    fn vmess_reads_v2rayn_s_payload() {
        // {"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,
        //  "scy":"auto","net":"ws","type":"none","host":"cdn.example",
        //  "path":"/v","tls":"tls","sni":"cdn.example"}
        let payload = base64_encode(
            r#"{"v":"2","ps":"US 01","add":"us.example","port":"443","id":"x","aid":0,"scy":"auto","net":"ws","type":"none","host":"cdn.example","path":"/v","tls":"tls","sni":"cdn.example"}"#,
        );
        assert_eq!(
            rendered(&format!("vmess://{payload}")),
            json!({
                "type": "vmess", "tag": "n", "server": "us.example", "server_port": 443,
                "uuid": "x", "security": "auto",
                "transport": { "type": "ws", "path": "/v", "headers": { "Host": "cdn.example" } },
                "tls": { "enabled": true, "server_name": "cdn.example" },
            })
        );
        let grpc = base64_encode(
            r#"{"add":"g.example","port":8443,"id":"x","aid":"2","net":"grpc","type":"gun","path":"svc","tls":"tls"}"#,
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

    /// `text` in standard base64, padded.
    fn base64_encode(text: &str) -> String {
        const ALPHABET: &[u8; 64] =
            b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        text.as_bytes()
            .chunks(3)
            .flat_map(|chunk| {
                let bits = chunk
                    .iter()
                    .fold(0_u32, |bits, &byte| (bits << 8) | u32::from(byte))
                    << (8 * (3 - chunk.len()));
                (0..4).map(move |index| {
                    if index > chunk.len() {
                        '='
                    } else {
                        let sextet = (bits >> (18 - 6 * index)) & 0x3f;
                        char::from(*ALPHABET.get(sextet as usize).unwrap())
                    }
                })
            })
            .collect()
    }
}
