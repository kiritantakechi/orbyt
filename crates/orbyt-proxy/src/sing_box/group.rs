//! The groups, each an outbound that chooses among what the plan has for it.

use std::time::Duration;

use serde_json::{Value, json};

use super::object::Object;
use crate::{
    model::{General, Policy, Target},
    plan::{Choice, Choosing},
    word::Word,
};

/// How long a group goes unused before sing-box stops testing its nodes, unless
/// it is told otherwise. It refuses to start when that is less than the time
/// between two tests.
const IDLE_TIMEOUT: Duration = Duration::from_mins(30);

/// The outbounds of `groups`, then sing-box's `block` if a group chooses it.
pub(super) fn outbounds(groups: &[Choosing<'_>], general: &General) -> Vec<Value> {
    let groups: Vec<(&Choosing<'_>, Vec<String>)> = groups
        .iter()
        .map(|choosing| (choosing, choices(choosing)))
        .collect();
    let is_block_chosen = groups
        .iter()
        .flat_map(|(_, choices)| choices)
        .any(|choice| choice == "block");
    groups
        .into_iter()
        .map(|(choosing, choices)| one(choosing, choices, general).into())
        .chain(is_block_chosen.then(|| json!({ "type": "block", "tag": "block" })))
        .collect()
}

/// The tags of what the group chooses among. With nothing it stands for its
/// fallback, `block` unless it has one.
fn choices(Choosing { group, choices, .. }: &Choosing<'_>) -> Vec<String> {
    if choices.is_empty() {
        let fallback = group.fallback.as_ref().unwrap_or(&Target::Block);
        vec![fallback.to_string()]
    } else {
        choices.iter().map(Choice::to_string).collect()
    }
}

/// The outbound of a group, which chooses among `choices`.
fn one(choosing: &Choosing<'_>, choices: Vec<String>, general: &General) -> Object {
    let Choosing { group, default, .. } = choosing;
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
        Policy::Selector => outbound.with("default", default.as_ref().map(Choice::to_string)),
    };
    outbound.with("outbounds", choices)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        nodes,
        plan::Plan,
        sing_box::SingBox,
        testing::{self, DNS},
    };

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
        let plan = Plan::new::<SingBox>(&model, &nodes);
        assert_eq!(
            Value::from(outbounds(&plan.groups, &model.general)),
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
            let plan = Plan::new::<SingBox>(&model, &[]);
            let outbound = outbounds(&plan.groups, &model.general).remove(0);
            outbound.get("idle_timeout").cloned()
        };
        assert_eq!(timeout("30m"), None);
        assert_eq!(timeout("1h"), Some(json!("3600s")));
    }
}
