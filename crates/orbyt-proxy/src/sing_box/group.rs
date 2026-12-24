//! The groups, each an outbound that chooses among the nodes the engine
//! selected for it and its other members.

use std::time::Duration;

use serde_json::{Value, json};

use super::object::Object;
use crate::{
    model::{General, Group, Policy, Target},
    nodes::{self, Node},
    word::Word,
};

/// How long a group goes unused before sing-box stops testing its nodes, unless
/// it is told otherwise. It refuses to start when that is less than the time
/// between two tests.
const IDLE_TIMEOUT: Duration = Duration::from_mins(30);

/// The outbounds of `groups`, whose nodes are among the `dialed` ones, then
/// sing-box's `block` if a group chooses it.
pub(super) fn outbounds(
    groups: &[Group],
    general: &General,
    dialed: &[(&Node, Value)],
) -> Vec<Value> {
    let groups: Vec<(&Group, Vec<String>)> = groups
        .iter()
        .map(|group| (group, choices(group, dialed.iter().map(|(node, _)| *node))))
        .collect();
    let is_block_chosen = groups
        .iter()
        .flat_map(|(_, choices)| choices)
        .any(|choice| choice == "block");
    groups
        .into_iter()
        .map(|(group, choices)| one(group, choices, general).into())
        .chain(is_block_chosen.then(|| json!({ "type": "block", "tag": "block" })))
        .collect()
}

/// What `group` chooses among: the nodes it takes of the ones sing-box
/// dials, then its other members. With none it stands for its fallback,
/// `block` unless it has one.
fn choices<'a>(group: &Group, nodes: impl Iterator<Item = &'a Node>) -> Vec<String> {
    let choices: Vec<String> = nodes::members(group, nodes)
        .into_iter()
        .map(str::to_owned)
        .chain(group.members.iter().map(ToString::to_string))
        .collect();
    if choices.is_empty() {
        vec![
            group
                .fallback
                .as_ref()
                .unwrap_or(&Target::Block)
                .to_string(),
        ]
    } else {
        choices
    }
}

/// The outbound of `group`, which chooses among `choices`.
fn one(group: &Group, choices: Vec<String>, general: &General) -> Object {
    let outbound = Object::of(group.policy.as_str()).with("tag", group.name.as_str());
    let interval = general.check_interval;
    let seconds = |time: Duration| format!("{}s", time.as_secs());
    let outbound = match group.policy {
        Policy::UrlTest => outbound
            .with("url", general.check_url.as_deref())
            .with("interval", interval.map(seconds))
            .with(
                "idle_timeout",
                interval
                    .filter(|&interval| interval > IDLE_TIMEOUT)
                    .map(seconds),
            )
            .with("tolerance", group.tolerance),
        // A default that names no member now, a node of a subscription that
        // dropped it, is left to sing-box.
        Policy::Selector => outbound.with(
            "default",
            group.default.clone().filter(|name| choices.contains(name)),
        ),
    };
    outbound.with("outbounds", choices)
}

#[cfg(test)]
mod tests {
    use super::{super::node, *};
    use crate::testing::{self, DNS};

    #[test]
    fn groups_name_their_nodes_and_stand_for_their_fallback() {
        let model = format!(
            r#"
            [general]
            check_url = "https://cp.example/generate_204"
            check_interval = "30s"

            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [[group]]
            name = "hk"
            policy = "urltest"
            tolerance = 80
            nodes = [{{ name = "HK" }}]
            fallback = "direct"

            [[group]]
            name = "jp"
            nodes = [{{ name = "JP" }}]

            [[group]]
            name = "us"
            nodes = [{{ name = "US" }}]
            fallback = "direct"

            [[group]]
            name = "proxy"
            members = ["hk", "jp", "direct"]
            default = "hk"
            {DNS}"#
        );
        let model = testing::model(&model);
        let nodes = nodes::assemble(
            &model,
            &[(
                "a",
                vec![
                    "trojan://pw@1.example:443#HK 01".to_owned(),
                    "juicity://u:p@2.example:443#HK 02".to_owned(),
                ],
            )],
        );
        let (dialed, _) = nodes::dialed(&nodes, |node| node::outbound(&node.name, &node.link));
        assert_eq!(
            Value::from(outbounds(&model.groups, &model.general, &dialed)),
            json!([
                {
                    "type": "urltest", "tag": "hk", "outbounds": ["HK 01"],
                    "url": "https://cp.example/generate_204", "interval": "30s", "tolerance": 80,
                },
                { "type": "selector", "tag": "jp", "outbounds": ["block"] },
                { "type": "selector", "tag": "us", "outbounds": ["direct"] },
                {
                    "type": "selector", "tag": "proxy", "outbounds": ["hk", "jp", "direct"],
                    "default": "hk",
                },
                { "type": "block", "tag": "block" },
            ])
        );
    }

    #[test]
    fn long_intervals_keep_a_group_tested() {
        let timeout = |interval: &str| {
            let model = format!(
                r#"
                [general]
                check_interval = "{interval}"

                [[group]]
                name = "g"
                policy = "urltest"
                {DNS}"#
            );
            let model = testing::model(&model);
            let outbound = outbounds(&model.groups, &model.general, &[]).remove(0);
            outbound.get("idle_timeout").cloned()
        };
        assert_eq!(timeout("30m"), None);
        assert_eq!(timeout("1h"), Some(json!("3600s")));
    }
}
