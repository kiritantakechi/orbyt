//! Compatibility checks for chaining `honk` exit nodes behind upstream groups.
//! `honk` rejects an entire configuration if any chained exit cannot be dialed
//! over every candidate front node.

use super::entry::Entry;
use crate::{
    nodes::{Unsupported, lacking},
    plan::Front,
    stream::Stream,
    uri::Uri,
    vmess::Payload,
};

/// Nothing, when honk dials `node` behind each of `fronts`.
///
/// # Errors
///
/// When it does not.
pub(super) fn check(node: &Entry, fronts: &[Front<'_, Entry>]) -> Result<(), Unsupported> {
    let uri = Uri::parse(node.link()).ok_or(Unsupported::Malformed("no scheme"))?;
    // honk asks DNS for them past the node before.
    if uri.flag("ech") {
        return behind_another("ECH without its configurations");
    }
    match uri.scheme() {
        "ss" | "socks5" => Ok(()),
        "trojan" => transport(&Stream::of(&uri)),
        "vmess" => match Payload::of(&uri) {
            Some(payload) => transport(&Stream::from(&payload)),
            None => encoded(&uri),
        },
        "vless" if uri.encoded_body().is_some() => encoded(&uri),
        "vless" => {
            transport(&Stream::of(&uri))?;
            vless(&uri)
        }
        "hysteria2" | "hy2" | "tuic" | "juicity" => {
            let hops = is_hopping(&uri);
            if fronts.iter().all(|front| carries_quic(front, hops)) {
                Ok(())
            } else {
                lacking("QUIC behind nodes that do not all carry it")
            }
        }
        other => behind_another(&format!("{other}:// links")),
    }
}

/// That honk has the `feature` for a node the router dials alone.
fn behind_another(feature: &str) -> Result<(), Unsupported> {
    lacking(format!("{feature} behind another node"))
}

/// A link whose address is in base64 as a whole says in ways of its own what
/// honk would refuse it for.
fn encoded(uri: &Uri<'_>) -> Result<(), Unsupported> {
    behind_another(&format!("{}:// links all in base64", uri.scheme()))
}

/// XHTTP makes connections of its own, where the other transports go over
/// the one to the node.
fn transport(stream: &Stream) -> Result<(), Unsupported> {
    if stream.network == "xhttp" {
        return behind_another("XHTTP");
    }
    Ok(())
}

/// VLESS in its plain form: a flow, encryption and multiplexing each take the
/// connection to the node over.
fn vless(uri: &Uri<'_>) -> Result<(), Unsupported> {
    if uri.query("flow").is_some() || uri.query("xtls").is_some_and(|xtls| xtls != "0") {
        return behind_another("VLESS flow");
    }
    if uri.query("encryption").is_some_and(|name| name != "none") {
        return behind_another("VLESS encryption");
    }
    if is_multiplexed(uri) {
        return behind_another("VLESS multiplexing");
    }
    Ok(())
}

fn is_multiplexed(uri: &Uri<'_>) -> bool {
    let positive = |name| {
        uri.query(name)
            .and_then(|value| value.parse::<i32>().ok())
            .is_some_and(|count| count >= 1)
    };
    uri.query("mux")
        .is_some_and(|mux| !mux.eq_ignore_ascii_case("off"))
        || positive("concurrency")
        || positive("xudpConcurrency")
}

/// Whether a Hysteria 2 link hops from port to port.
fn is_hopping(uri: &Uri<'_>) -> bool {
    uri.port_text()
        .into_iter()
        .chain(uri.query("mport"))
        .any(|ports| ports.contains(['-', ',']))
}

/// Whether the node before carries QUIC's packets: to one port or, for a
/// server that `hops`, to several.
fn carries_quic(front: &Front<'_, Entry>, hops: bool) -> bool {
    let Some(uri) = Uri::parse(front.dialed.link()) else {
        return false;
    };
    let tcp_network = || {
        uri.query("network")
            .is_none_or(|network| network.eq_ignore_ascii_case("tcp"))
    };
    match uri.scheme() {
        "hysteria2" | "hy2" | "tuic" | "juicity" => true,
        "trojan" => tcp_network(),
        "anytls" => front.is_first && tcp_network(),
        "ss" | "socks5" => front.is_first,
        "vless" => {
            let allows_udp_443 = !uri
                .query("xudpProxyUDP443")
                .is_some_and(|policy| policy.eq_ignore_ascii_case("reject"));
            let is_native = matches!(uri.query("packetEncoding"), None | Some("auto" | "none"));
            let has_packets = uri.query("udp").is_none() || uri.flag("udp");
            tcp_network()
                && allows_udp_443
                && has_packets
                && !hops
                && !is_multiplexed(&uri)
                && (front.is_first || (is_native && vless(&uri).is_ok()))
        }
        // VMess has packets of its own within a stream alone.
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use orbyt_daemon::Base64;

    use super::*;

    const ID: &str = "00000000-0000-4000-8000-000000000001";

    /// Why honk does not dial `link` behind `fronts`, all but the first of
    /// which are behind another themselves; `None` when it does.
    fn reason(link: &str, fronts: &[&str]) -> Option<String> {
        let fronts: Vec<Entry> = fronts
            .iter()
            .map(|front| Entry::new(front).unwrap())
            .collect();
        let fronts: Vec<_> = fronts
            .iter()
            .enumerate()
            .map(|(index, dialed)| Front {
                dialed,
                is_first: index == 0,
            })
            .collect();
        check(&Entry::new(link).unwrap(), &fronts)
            .err()
            .map(|error| error.to_string())
    }

    fn vmess(network: &str) -> String {
        let payload = format!(r#"{{"add":"l.example","port":443,"id":"{ID}","net":"{network}"}}"#);
        format!("vmess://{}", Base64::encode(payload.as_bytes()))
    }

    #[test]
    fn a_node_over_one_connection_goes_behind_any() {
        let vless = |settings: &str| format!("vless://{ID}@l.example:443?{settings}");
        for (link, said) in [
            ("ss://aes-256-gcm:pw@l.example:8388".to_owned(), None),
            ("socks5://l.example:1080".to_owned(), None),
            ("trojan://pw@l.example:443?type=ws".to_owned(), None),
            (
                "trojan://pw@l.example:443?type=xhttp".to_owned(),
                Some("no XHTTP behind another node"),
            ),
            (
                "trojan://pw@l.example:443?ech=1".to_owned(),
                Some("no ECH without its configurations behind another node"),
            ),
            (vmess("ws"), None),
            (vmess("splithttp"), Some("no XHTTP behind another node")),
            (vless("security=tls&type=grpc&encryption=none"), None),
            (
                vless("security=tls&type=xhttp"),
                Some("no XHTTP behind another node"),
            ),
            (
                vless("security=tls&flow=xtls-rprx-vision"),
                Some("no VLESS flow behind another node"),
            ),
            (
                vless("tls=1&xtls=2"),
                Some("no VLESS flow behind another node"),
            ),
            (
                vless("encryption=mlkem768x25519plus.native.0rtt.x"),
                Some("no VLESS encryption behind another node"),
            ),
            (
                vless("security=tls&mux=h2mux"),
                Some("no VLESS multiplexing behind another node"),
            ),
            (
                vless("security=tls&concurrency=8"),
                Some("no VLESS multiplexing behind another node"),
            ),
            (
                vless("security=tls&xudpConcurrency=4"),
                Some("no VLESS multiplexing behind another node"),
            ),
            (vless("security=tls&concurrency=-1"), None),
            (
                format!(
                    "vless://{}?tls=1",
                    Base64::encode(format!("auto:{ID}@l.example:443").as_bytes())
                ),
                Some("no vless:// links all in base64 behind another node"),
            ),
            (
                "anytls://pw@l.example:443".to_owned(),
                Some("no anytls:// links behind another node"),
            ),
        ] {
            assert_eq!(
                reason(&link, &["anytls://pw@f.example:443"]).as_deref(),
                said,
                "{link}"
            );
        }
    }

    #[test]
    fn quic_goes_behind_what_carries_packets() {
        let vless = format!("vless://{ID}@f.example:443?security=tls");
        let tcp_alone = format!("{vless}&udp=0");
        let vless_tcp_net = format!("{vless}&network=TCP");
        let vless_ws_net = format!("{vless}&network=ws");
        let vless_mux_conc = format!("{vless}&concurrency=4");
        let vless_xudp_conc = format!("{vless}&xudpConcurrency=2");
        let vless_reject_443 = format!("{vless}&xudpProxyUDP443=reject");
        let vless_allow_443 = format!("{vless}&xudpProxyUDP443=allow");
        let vless_vision = format!("{vless}&flow=xtls-rprx-vision");
        let hy2 = "hysteria2://pw@l.example:443";
        let hopping = "hysteria2://pw@l.example:443,5000-6000";
        for (link, fronts, is_dialed) in [
            (hy2, vec![], true),
            (hy2, vec!["ss://aes-256-gcm:pw@f.example:1"], true),
            (
                hy2,
                vec![
                    "ss://aes-256-gcm:pw@f.example:1",
                    "ss://aes-256-gcm:pw@g.example:1",
                ],
                false,
            ),
            (
                hy2,
                vec!["anytls://pw@f.example:1", "trojan://pw@g.example:1"],
                true,
            ),
            (hy2, vec!["anytls://pw@f.example:1?network=tcp"], true),
            (hy2, vec!["anytls://pw@f.example:1?network=ws"], false),
            (hy2, vec!["trojan://pw@f.example:1?network=tcp"], true),
            (hy2, vec!["trojan://pw@f.example:1?network=ws"], false),
            (hy2, vec![tcp_alone.as_str()], false),
            (hy2, vec![vless_tcp_net.as_str()], true),
            (hy2, vec![vless_ws_net.as_str()], false),
            (hy2, vec![vless_mux_conc.as_str()], false),
            (hy2, vec![vless_xudp_conc.as_str()], false),
            (hy2, vec![vless_reject_443.as_str()], false),
            (hy2, vec![vless_allow_443.as_str()], true),
            (hy2, vec![vless_vision.as_str()], true),
            (hy2, vec![vless.as_str(), vless_vision.as_str()], false),
            (hy2, vec![vless.as_str(), vless.as_str()], true),
            (hopping, vec![vless.as_str()], false),
            (hopping, vec!["trojan://pw@f.example:1"], true),
            (hy2, vec![vmess("tcp").as_str()], false),
        ] {
            let said = reason(link, &fronts);
            let expected = (!is_dialed).then_some("no QUIC behind nodes that do not all carry it");
            assert_eq!(said.as_deref(), expected, "{link} behind {fronts:?}");
        }
        let xudp = format!("{vless}&packetEncoding=xudp");
        assert_eq!(reason(hy2, &[xudp.as_str()]), None);
        assert!(reason(hy2, &[vless.as_str(), xudp.as_str()]).is_some());
    }
}
