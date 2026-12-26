//! sing-box's configuration, rendered from the model and the nodes
//! (sing-box-backend D6).
//!
//! The groups name their nodes one by one, as the plan has them, as honk's
//! do. The firmware's part of the configuration, the TUN, the DNS
//! listener, the lifelines, the log's form and the cache, is a file of its own
//! that sing-box's service puts first (D4): what is here comes after it.

mod dns;
mod group;
mod node;
mod object;
mod route;
mod rule_set;

use std::iter;

use serde_json::{Value, json};

use self::{object::Object, rule_set::RuleSets};
use crate::{
    backend::Rendering,
    model::{Api, Model},
    nodes::{Node, Unsupported},
    plan::{Dialer, Front, Plan},
    word::Word,
};

/// How sing-box dials: by an outbound, which it has take its way through a
/// group whatever the two are (proxy-chains D3).
#[derive(Debug)]
struct SingBox;

impl Dialer for SingBox {
    /// The outbound, without its tag.
    type Dialed = Object;

    fn most_relays(_: usize) -> usize {
        usize::MAX
    }

    fn dial(link: &str) -> Result<Object, Unsupported> {
        node::outbound(link)
    }

    fn relay(_: &Object, _: &[Front<'_, Object>]) -> Result<(), Unsupported> {
        Ok(())
    }
}

/// sing-box's configuration of `model`, with `nodes`.
pub(crate) fn render(model: &Model, nodes: &[Node]) -> Rendering {
    let Plan {
        nodes,
        groups,
        left_out,
    } = Plan::new::<SingBox>(model, nodes);
    let nodes = nodes.into_iter().map(|node| {
        let outbound = node.dialed.with("tag", node.name).with("detour", node.via);
        Value::from(outbound)
    });
    let outbounds: Vec<Value> = iter::once(json!({ "type": "direct", "tag": "direct" }))
        .chain(nodes)
        .chain(group::outbounds(&groups, &model.general))
        .collect();
    let mut sets = RuleSets::default();
    let dns = dns::object(&model.dns, &model.general, &mut sets);
    let route = route::object(&model.route, &mut sets);
    let config = Object::default()
        .with("log", json!({ "level": model.general.log_level.as_str() }))
        .with("dns", dns)
        .with("outbounds", outbounds)
        .with("route", route.with("rule_set", sets.definitions()))
        .with(
            "http_clients",
            Vec::from_iter(sets.client(&model.geodata.via)),
        )
        .with(
            "services",
            Vec::from_iter(model.api.as_ref().map(api_service)),
        );
    Rendering {
        text: format!("{:#}\n", Value::from(config)),
        left_out,
    }
}

/// sing-box's own API (D8), gRPC and gRPC-Web, at the model's address and
/// with its token. Pages call it from the origins honk takes calls from: its
/// listener's, and each allowed host's through its TLS proxy; never from none,
/// which sing-box takes for every origin. Its dashboard is the firmware's copy
/// (D10), when the model asks for a web UI.
fn api_service(api: &Api) -> Value {
    let origins: Vec<String> = iter::once(format!("http://{}", api.listen))
        .chain(api.proxied_origins())
        .collect();
    json!({
        "type": "api",
        "listen": api.listen.ip().to_string(),
        "listen_port": api.listen.port(),
        "secret": api.secret,
        "access_control_allow_origin": origins,
        "dashboard": api.ui,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        nodes::{self, LeftOut},
        testing::{self, DNS},
    };

    /// The configuration of the model of `text`, and the nodes left out.
    fn rendered(text: &str) -> (Value, Vec<LeftOut>) {
        let model = testing::model(text);
        let nodes = nodes::assemble(&model, &[]);
        let rendering = render(&model, &nodes);
        (
            serde_json::from_str(&rendering.text).unwrap(),
            rendering.left_out,
        )
    }

    #[test]
    fn outbounds_are_direct_then_the_nodes_then_the_groups() {
        let model = format!(
            r#"
            [[node]]
            link = "trojan://pw@1.example:443#a"

            [[node]]
            link = "juicity://u:p@2.example:443#b"

            [[group]]
            name = "proxy"
            nodes = [{{ from = ["own"] }}]
            members = ["block"]
            {DNS}"#
        );
        let (config, left_out) = rendered(&model);
        let outbounds = config.get("outbounds").unwrap().as_array().unwrap();
        let tags: Vec<&str> = outbounds
            .iter()
            .map(|outbound| outbound.get("tag").unwrap().as_str().unwrap())
            .collect();
        assert_eq!(tags, ["direct", "a", "proxy", "block"]);
        assert_eq!(
            left_out,
            [LeftOut {
                node: "b".to_owned(),
                reason: "no juicity:// links".to_owned()
            }]
        );
    }

    #[test]
    fn a_node_through_a_group_takes_its_way() {
        let model = format!(
            r#"
            [[node]]
            link = "vless://00000000-0000-4000-8000-000000000001@land.example:443?security=tls&flow=xtls-rprx-vision#Land"

            [[node]]
            link = "socks5://us.example:1080#US 01"

            [[group]]
            name = "us"
            nodes = [{{ name = "^US" }}]

            [[group]]
            name = "relay"
            policy = "urltest"
            nodes = [{{ name = "^Land" }}]
            via = "us"
            {DNS}"#
        );
        let (config, left_out) = rendered(&model);
        assert_eq!(left_out, []);
        assert_eq!(
            config.get("outbounds").unwrap(),
            &json!([
                { "type": "direct", "tag": "direct" },
                {
                    "type": "vless", "tag": "Land", "server": "land.example",
                    "server_port": 443, "uuid": "00000000-0000-4000-8000-000000000001",
                    "flow": "xtls-rprx-vision",
                    "tls": { "enabled": true },
                },
                {
                    "type": "socks", "tag": "US 01", "server": "us.example",
                    "server_port": 1080, "version": "5",
                },
                {
                    "type": "vless", "tag": "Land via us", "server": "land.example",
                    "server_port": 443, "uuid": "00000000-0000-4000-8000-000000000001",
                    "flow": "xtls-rprx-vision",
                    "tls": { "enabled": true },
                    "detour": "us",
                },
                { "type": "selector", "tag": "us", "outbounds": ["US 01"], "default": "US 01" },
                { "type": "urltest", "tag": "relay", "outbounds": ["Land via us"] },
            ])
        );
    }

    #[test]
    fn api_is_sing_box_s_own_with_its_token() {
        let model = format!(
            r#"
            [api]
            listen = "127.0.0.1:9527"
            secret = "orbyt-test-native-api-token-0123456789"
            ui = true
            allowed_hosts = ["proxy.example"]
            {DNS}"#
        );
        let (config, _) = rendered(&model);
        assert_eq!(
            config.get("services").unwrap(),
            &json!([{
                "type": "api",
                "listen": "127.0.0.1",
                "listen_port": 9527,
                "secret": "orbyt-test-native-api-token-0123456789",
                "access_control_allow_origin": ["http://127.0.0.1:9527", "https://proxy.example"],
                "dashboard": true,
            }])
        );
        assert!(config.get("experimental").is_none());
        let (config, _) = rendered(DNS);
        assert!(config.get("services").is_none());
        assert_eq!(config.pointer("/log/level").unwrap(), "info");
    }
}
