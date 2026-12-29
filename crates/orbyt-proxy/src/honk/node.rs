//! The nodes honk dials, and their links as it takes them. honk itself leaves
//! out a node that it cannot read, with a line in its log: what links commonly
//! ask for and its nodes reference does not have is looked for here, so that
//! such a node is named with the others left out.

use orbyt_daemon::Base64;

use super::{
    entry::Entry,
    section::{Section, quoted},
};
use crate::{
    model::Ports,
    nodes::{Unsupported, lacking, one_of},
    plan::Plan,
    reality::Reality,
    shadowsocks::Shadowsocks,
    stream::Stream,
    text,
    uri::{INSECURE, Uri, percent_encode},
    vmess::Payload,
};

/// The transports a link may name.
const TRANSPORTS: [&str; 4] = ["tcp", "ws", "grpc", "xhttp"];
/// The Shadowsocks ciphers: honk checks one, and its key, as it first dials.
const CIPHERS: [&str; 6] = [
    "aes-128-gcm",
    "aes-256-gcm",
    "chacha20-ietf-poly1305",
    "2022-blake3-aes-128-gcm",
    "2022-blake3-aes-256-gcm",
    "2022-blake3-chacha20-poly1305",
];
/// VLESS's flows.
const FLOWS: [&str; 2] = ["xtls-rprx-vision", "xtls-rprx-vision-udp443"];
/// How VLESS carries UDP packets.
const PACKET_ENCODINGS: [&str; 4] = ["auto", "none", "xudp", "uot-v2"];
/// What VLESS's encryption starts with, before its settings and its keys.
const ENCRYPTION: &str = "mlkem768x25519plus.";

/// The section of the nodes, each by its name with its link. One that is
/// dialed through a group is a group (`group::section`).
pub(super) fn section(plan: &Plan<'_, Entry>) -> Section {
    let nodes = plan.nodes.iter().filter(|node| node.via.is_none());
    Section::new("node").with_lines(
        nodes.map(|node| format!("{}: {}", quoted(&node.name), quoted(node.dialed.link()))),
    )
}

/// The link as honk takes it: without the name, which the node's line has,
/// and without the settings that have no value, some of which honk takes for
/// claims; its credentials, its transport and whether the server's certificate
/// is checked in the one form that honk has for each. A VLESS link that says
/// nothing of TLS says that it has none, which honk would not suppose.
///
/// # Errors
///
/// When honk does not have what the link asks for, or cannot read it.
pub(super) fn dialable(link: &str) -> Result<String, Unsupported> {
    let uri = Uri::parse(link).ok_or(Unsupported::Malformed("no scheme"))?;
    if let Some(payload) = Payload::of(&uri) {
        let network = vmess(&payload)?;
        return Ok(format!("vmess://{}", payload.nameless(&network)));
    }
    let scheme = uri.scheme();
    let body = match scheme {
        "ss" => shadowsocks(&uri)?,
        "tuic" | "juicity" => quic_user(&uri)?,
        _ => {
            check(&uri)?;
            uri.body().to_owned()
        }
    };
    let is_plain = scheme == "vless" && !is_over_tls(&uri);
    let network = Stream::of(&uri).network;
    let settings: Vec<String> = uri
        .settings()
        .filter(|setting| !setting.is_empty())
        .zip(uri.pairs())
        .filter_map(|(setting, (name, value))| {
            let _ = setting.split_once('=')?;
            match (name, value) {
                (_, "") => None,
                (name, _) if INSECURE.contains(&name) => None,
                // UDP has one form in the other protocols.
                ("packetEncoding", _) if scheme != "vless" => None,
                ("type", _) => Some(format!("type={network}")),
                ("tls", value) if scheme == "vless" => {
                    let bit = if value == "1" || value.eq_ignore_ascii_case("true") {
                        "1"
                    } else {
                        "0"
                    };
                    Some(format!("tls={bit}"))
                }
                _ => Some(setting.to_owned()),
            }
        })
        .chain(uri.is_insecure().then(|| "insecure=1".to_owned()))
        .chain(is_plain.then(|| "security=none".to_owned()))
        .collect();
    let link = if settings.is_empty() {
        format!("{scheme}://{body}")
    } else {
        format!("{scheme}://{body}?{}", settings.join("&"))
    };
    if link.contains("->") {
        return Err(Unsupported::Malformed(
            "a ->, past which honk reads nothing",
        ));
    }
    Ok(link)
}

/// VMess, by v2rayN's payload: its transport.
fn vmess(payload: &Payload) -> Result<String, Unsupported> {
    if payload.field("add").is_none() {
        return Err(Unsupported::Malformed("no server"));
    }
    if payload.port().is_none() {
        return Err(Unsupported::Malformed("no port"));
    }
    let cipher = payload
        .field("scy")
        .map(|cipher| cipher.to_ascii_lowercase());
    one_of("VMess cipher", &["auto", "aes-128-gcm"], cipher.as_deref())?;
    let stream = Stream::from(payload);
    transport(&stream)?;
    if stream.insecure {
        return lacking("VMess with its certificate unchecked");
    }
    identity(payload.field("id").as_deref())?;
    Ok(stream.network)
}

/// Shadowsocks, as SIP002 writes it, without a plugin: honk would dial one's
/// server as if it had none.
fn shadowsocks(uri: &Uri<'_>) -> Result<String, Unsupported> {
    let Shadowsocks {
        method,
        password,
        host,
        port,
    } = Shadowsocks::of(uri)?;
    one_of("Shadowsocks cipher", &CIPHERS, Some(&method))?;
    if uri.query("plugin").is_some() {
        return lacking("Shadowsocks plugins");
    }
    let user = text::url_safe(format!("{method}:{password}").as_bytes());
    Ok(format!("{user}@{}", address(&host, Some(port))))
}

/// TUIC and Juicity, whose links may have the user's ID and password in one
/// piece, the `:` between them escaped or both in base64: honk reads the two
/// each by itself.
fn quic_user(uri: &Uri<'_>) -> Result<String, Unsupported> {
    if uri.scheme() == "tuic" {
        one_of("TUIC UDP relay", &["native"], uri.query("udp_relay_mode"))?;
    }
    server(uri)?;
    tls(uri)?;
    let user = uri.user_pair();
    identity(user.as_ref().map(|(id, _)| id.as_str()))?;
    let (id, password) = user.unwrap_or_default();
    let password = percent_encode(&password);
    Ok(format!(
        "{id}:{password}@{}",
        address(uri.host(), uri.port())
    ))
}

/// A server as a link has it, an IPv6 address in brackets.
fn address(host: &str, port: Option<u16>) -> String {
    let host = if host.contains(':') {
        format!("[{host}]")
    } else {
        host.to_owned()
    };
    match port {
        Some(port) => format!("{host}:{port}"),
        None => host,
    }
}

/// Fails when honk does not have what the link asks for. A link whose address
/// is in base64 as a whole, as Shadowrocket writes them, is honk's to read.
fn check(uri: &Uri<'_>) -> Result<(), Unsupported> {
    match uri.scheme() {
        "vmess" if uri.encoded_body().is_some() => Ok(()),
        "vless" if uri.encoded_body().is_some() => vless_tls(uri),
        "vmess" => lacking("VMess links of VLESS's form"),
        "socks5" => server(uri),
        "vless" => vless(uri),
        "trojan" => {
            transport(&Stream::of(uri))?;
            reality(uri)?;
            over_tls(uri)
        }
        "anytls" => {
            if is_over_reality(uri) {
                return lacking("REALITY for anytls://");
            }
            over_tls(uri)
        }
        "hysteria2" | "hy2" => hysteria2(uri),
        other => lacking(format!("{other}:// links")),
    }
}

fn vless(uri: &Uri<'_>) -> Result<(), Unsupported> {
    // honk refuses the whole configuration for one, whatever its value.
    if uri.query("vless_mode").is_some() {
        return lacking("vless_mode");
    }
    vless_tls(uri)?;
    let stream = Stream::of(uri);
    transport(&stream)?;
    one_of(
        "VLESS packet encoding",
        &PACKET_ENCODINGS,
        uri.query("packetEncoding"),
    )?;
    let encryption = uri.query("encryption").filter(|name| *name != "none");
    // Its value is the server's public key: the reason leaves it out.
    if encryption.is_some_and(|name| !name.starts_with(ENCRYPTION)) {
        return lacking("VLESS encryption but ML-KEM's");
    }
    let flow = one_of("VLESS flow", &FLOWS, uri.query("flow"))?;
    let is_bare_tls = stream.is_bare() && is_over_tls(uri);
    if flow.is_some() && encryption.is_none() && !is_bare_tls {
        return lacking("VLESS flow but over TLS alone");
    }
    reality(uri)?;
    tls(uri)?;
    server(uri)?;
    identity(uri.user().as_deref())
}

/// Validates explicit `tls=` flags on a VLESS link and ensures they agree with
/// `security=` and REALITY parameters.
fn vless_tls(uri: &Uri<'_>) -> Result<(), Unsupported> {
    let mut explicit = None;
    for (name, value) in uri.pairs() {
        if name != "tls" || value.is_empty() {
            continue;
        }
        let enabled = if value == "1" || value.eq_ignore_ascii_case("true") {
            true
        } else if value == "0" || value.eq_ignore_ascii_case("false") {
            false
        } else {
            return Err(Unsupported::Malformed("a TLS setting that cannot be read"));
        };
        if explicit.is_some_and(|previous| previous != enabled) {
            return Err(Unsupported::Malformed("conflicting TLS settings"));
        }
        explicit = Some(enabled);
    }
    let conflicts = match explicit {
        Some(true) => uri.query("security") == Some("none"),
        Some(false) => {
            uri.query("security").is_some_and(|name| name != "none") || is_over_reality(uri)
        }
        None => false,
    };
    if conflicts {
        return Err(Unsupported::Malformed("conflicting TLS settings"));
    }
    Ok(())
}

/// Trojan and AnyTLS, which honk has over TLS alone.
fn over_tls(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if uri.query("security") == Some("none") {
        return lacking(format!("{}:// without TLS", uri.scheme()));
    }
    tls(uri)?;
    server(uri)
}

/// Hysteria 2, with its hopping ports, in the address or in `mport`.
fn hysteria2(uri: &Uri<'_>) -> Result<(), Unsupported> {
    one_of("Hysteria 2 obfs", &["salamander"], uri.query("obfs"))?;
    let is_malformed = [uri.port_text(), uri.query("mport")]
        .into_iter()
        .flatten()
        .any(|ports| Ports::parse_list(ports).is_none());
    if is_malformed {
        return Err(Unsupported::Malformed("a port range that cannot be read"));
    }
    tls(uri)
}

/// Whether a VLESS link asks for TLS, REALITY's or not.
fn is_over_tls(uri: &Uri<'_>) -> bool {
    uri.query("security").map_or_else(
        || uri.flag("tls") || is_over_reality(uri),
        |security| security != "none",
    )
}

/// Whether a link asks for REALITY.
fn is_over_reality(uri: &Uri<'_>) -> bool {
    uri.query("security") == Some("reality")
        || ["pbk", "sid", "spx"]
            .iter()
            .any(|name| uri.query(name).is_some())
}

/// Fails when a link asks for REALITY without what it needs: honk checks the
/// key and the short ID as it first dials.
fn reality(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if is_over_reality(uri) {
        if uri.query("security").is_some_and(|name| name != "reality") {
            return Err(Unsupported::Malformed(
                "REALITY's settings and another security",
            ));
        }
        Reality::parse(uri.query("pbk"), uri.query("sid"))?;
    }
    Ok(())
}

/// Fails when honk cannot read what a link says of TLS: the hash of the
/// server's certificate, or ECH, for which honk takes a list of configurations
/// and asks no DNS server.
fn tls(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if !uri.query("pinSHA256").is_none_or(is_hash) {
        return Err(Unsupported::Malformed(
            "a certificate's hash that cannot be read",
        ));
    }
    if !uri.query("ech").is_none_or(is_ech) {
        return lacking("ECH but with its configurations");
    }
    Ok(())
}

/// Whether `text` is a SHA-256 hash: 32 bytes in hexadecimal, in one piece or
/// divided by colons.
fn is_hash(text: &str) -> bool {
    let digits = text.replace(':', "");
    digits.len() == 64 && digits.bytes().all(|byte| byte.is_ascii_hexdigit())
}

/// Whether `text` switches ECH on or off, or is an `ECHConfigList` in base64:
/// its length in two bytes, then as many.
fn is_ech(text: &str) -> bool {
    ["0", "1", "false", "true"].contains(&text)
        || Base64::decode(text).is_some_and(|list| {
            list.split_first_chunk().is_some_and(|(length, configs)| {
                !configs.is_empty() && usize::from(u16::from_be_bytes(*length)) == configs.len()
            })
        })
}

/// Fails when honk does not have the stream's transport: XHTTP goes over
/// HTTP/2 alone.
fn transport(stream: &Stream) -> Result<(), Unsupported> {
    stream.check_header()?;
    match (stream.network.as_str(), stream.alpn.as_deref()) {
        (name, _) if !TRANSPORTS.contains(&name) => lacking(format!("{name} transport")),
        ("xhttp", Some(alpn)) if alpn != "h2" => lacking(format!("xhttp with ALPN {alpn}")),
        _ => Ok(()),
    }
}

/// The link's server, with a port or without: honk's default is 443.
fn server(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if uri.host().is_empty() {
        Err(Unsupported::Malformed("no server"))
    } else if uri.port_text().is_some() && uri.port().is_none() {
        Err(Unsupported::Malformed("a port that cannot be read"))
    } else {
        Ok(())
    }
}

/// The user's ID, which is a UUID to honk.
fn identity(id: Option<&str>) -> Result<(), Unsupported> {
    match id {
        Some(id) if text::is_uuid(id) => Ok(()),
        Some(_) => Err(Unsupported::Malformed("an ID that is no UUID")),
        None => Err(Unsupported::Malformed("no credential")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "00000000-0000-4000-8000-000000000001";

    #[test]
    fn links_are_taken_as_honk_reads_them() {
        for (link, taken) in [
            (
                "ss://aes-256-gcm:p%3Aw@[2001:db8::1]:1/?plugin=#n",
                "ss://YWVzLTI1Ni1nY206cDp3@[2001:db8::1]:1".to_owned(),
            ),
            ("HY2://x@a.example:1", "hy2://x@a.example:1".to_owned()),
            (
                "trojan://pw@a.example:443?pbk=&sni=s.example&fp#a->b",
                "trojan://pw@a.example:443?sni=s.example".to_owned(),
            ),
            (
                &format!("vless://{ID}@a.example:80?type=ws&security=&path=/x"),
                format!("vless://{ID}@a.example:80?type=ws&path=/x&security=none"),
            ),
            (
                &format!("vless://{ID}@a.example:80"),
                format!("vless://{ID}@a.example:80?security=none"),
            ),
            (
                &format!("vless://{ID}@a.example:443?security=tls"),
                format!("vless://{ID}@a.example:443?security=tls"),
            ),
            (
                &format!("vless://{ID}@a.example:443?security=tls&type=raw&headerType=none"),
                format!("vless://{ID}@a.example:443?security=tls&type=tcp&headerType=none"),
            ),
            // {"add":"a.example","port":443,"id":ID,"net":"raw","ps":"n"}
            (
                "vmess://eyJhZGQiOiJhLmV4YW1wbGUiLCJwb3J0Ijo0NDMsImlkIjoiMDAwMDAwMDAtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDAxIiwibmV0IjoicmF3IiwicHMiOiJuIn0=",
                format!(
                    "vmess://{}",
                    Base64::encode(
                        format!(r#"{{"add":"a.example","id":"{ID}","net":"tcp","port":443}}"#)
                            .as_bytes()
                    )
                ),
            ),
            (
                &format!("tuic://{ID}%3Ap%3Aw@[2001:db8::1]:443?alpn=h3"),
                format!("tuic://{ID}:p%3Aw@[2001:db8::1]:443?alpn=h3"),
            ),
            (
                &format!(
                    "juicity://{}@a.example",
                    text::url_safe(format!("{ID}:p w").as_bytes())
                ),
                format!("juicity://{ID}:p%20w@a.example"),
            ),
            (
                "trojan://pw@a.example:443?allowInsecure=true&insecure=0&sni=b.example",
                "trojan://pw@a.example:443?sni=b.example&insecure=1".to_owned(),
            ),
        ] {
            assert_eq!(dialable(link), Ok(taken), "{link}");
        }
    }

    #[test]
    fn vless_tls_flags_are_normalized_and_invalid_values_refused() {
        assert_eq!(
            dialable(&format!(
                "vless://{ID}@a.example:443?tls=true&sni=a.example"
            )),
            Ok(format!("vless://{ID}@a.example:443?tls=1&sni=a.example"))
        );
        assert_eq!(
            dialable(&format!("vless://{ID}@a.example:443?tls=TRUE")),
            Ok(format!("vless://{ID}@a.example:443?tls=1"))
        );
        assert_eq!(
            dialable(&format!("vless://{ID}@a.example:80?tls=false")),
            Ok(format!("vless://{ID}@a.example:80?tls=0&security=none"))
        );
        assert_eq!(
            dialable(&format!("vless://{ID}@a.example:80?tls=0")),
            Ok(format!("vless://{ID}@a.example:80?tls=0&security=none"))
        );

        for invalid in [
            format!("vless://{ID}@a.example:443?tls=yes"),
            format!("vless://{ID}@a.example:443?tls=2"),
            format!("vless://{ID}@a.example:443?tls=true&tls=false"),
            format!("vless://{ID}@a.example:443?security=none&tls=true"),
            format!("vless://{ID}@a.example:443?security=tls&tls=false"),
        ] {
            assert!(dialable(&invalid).is_err(), "{invalid}");
        }
    }
}
