//! The groups, each with the nodes the plan has for it. A node that is dialed
//! through a group is one too: a group of that group alone, whose exit the
//! node is (proxy-chains D3).

use std::collections::HashMap;

use super::{
    entry::Entry,
    section::{Section, call, quoted},
};
use crate::{
    model::Policy,
    plan::{Choice, Choosing, Plan, Planned},
    word::Word,
};

/// The section of the plan's groups, then of the nodes dialed through one.
pub(super) fn section(plan: &Plan<'_, Entry>) -> Section {
    let exits: HashMap<&Entry, &str> = plan
        .nodes
        .iter()
        .filter(|node| node.via.is_none())
        .map(|node| (&node.dialed, node.name.as_str()))
        .collect();
    let groups = plan.groups.iter().map(one);
    let relays = plan.nodes.iter().filter_map(|node| relay(node, &exits));
    Section::new("group").with_sections(groups.chain(relays))
}

/// One group.
fn one(
    Choosing {
        group,
        choices,
        default,
    }: &Choosing<'_>,
) -> Section {
    let named = call("name", choices.iter().filter_map(as_node));
    let grouped = call("group", choices.iter().filter_map(as_group));
    // Without a filter a group has every node.
    let nothing = choices.is_empty().then_some("group()");
    Section::new(&group.name)
        .with("filter", named)
        .with("filter", grouped)
        .with("filter", nothing)
        .with("policy", [group.policy.as_str()])
        .with("tolerance", group.tolerance)
        .with("default", default.as_ref().map(quoted))
        // A group that has nothing to choose stands for its fallback, or
        // drops its traffic (block): honk drops a dead group's new flows
        // without one.
        .with("final", group.fallback.as_ref())
}

/// The group for `node`, if it is dialed through one: `exits` has the names
/// of the nodes the router dials, this one among them.
fn relay(node: &Planned<'_, Entry>, exits: &HashMap<&Entry, &str>) -> Option<Section> {
    let exit = exits.get(&node.dialed)?;
    let section = Section::new(&node.name)
        .with("filter", call("group", [quoted(node.via?)]))
        .with("policy", [Policy::Selector.as_str()])
        .with("exit", [quoted(exit)]);
    Some(section)
}

/// The choice as a filter by name has it, if honk has it for a node.
fn as_node(choice: &Choice<'_>) -> Option<String> {
    match choice {
        Choice::Node(name) => Some(quoted(name)),
        Choice::Member(target) if target.group().is_none() => Some(target.to_string()),
        Choice::Relay(_) | Choice::Member(_) => None,
    }
}

/// The choice as a filter by group has it, if honk has it for a group.
fn as_group(choice: &Choice<'_>) -> Option<String> {
    match choice {
        Choice::Relay(name) => Some(quoted(name)),
        Choice::Member(target) => target.group().map(quoted),
        Choice::Node(_) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        honk::Honk,
        nodes,
        testing::{self, DNS},
    };

    #[test]
    fn groups_name_their_nodes_one_by_one() {
        let model = format!(
            r#"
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
            fallback = "block"

            [[group]]
            name = "proxy"
            members = ["hk", "direct"]
            {DNS}"#
        );
        let model = testing::model(&model);
        let nodes = nodes::assemble(
            &model,
            &[(
                "a",
                vec![
                    "trojan://x@1.example:1#HK 01".to_owned(),
                    "hy2://x@2.example:1#HK 02".to_owned(),
                    "ssr://x#HK 03".to_owned(),
                ],
            )],
        );
        assert_eq!(
            section(&Plan::new::<Honk>(&model, &nodes)).unindented(),
            [
                "hk {",
                "filter: name('HK 01', 'HK 02')",
                "policy: urltest",
                "tolerance: 80",
                "final: direct",
                "}",
                "jp {",
                "filter: group()",
                "policy: selector",
                "final: block",
                "}",
                "proxy {",
                "filter: name(direct)",
                "filter: group('hk')",
                "policy: selector",
                "default: 'hk'",
                "}",
            ]
        );
    }

    #[test]
    fn a_node_through_a_group_is_that_group_s_exit() {
        let model = format!(
            r#"
            [[node]]
            link = "trojan://pw@land.example:443#Traffic left"

            [[node]]
            link = "trojan://pw@land.example:443?sni=#Land #1"

            [[node]]
            link = "ss://YWVzLTI1Ni1nY206cHc@us.example:8388#US 01"

            [[group]]
            name = "us"
            nodes = [{{ name = "^US" }}]

            [[group]]
            name = "relay"
            nodes = [{{ name = "left$|^Land" }}]
            via = "us"
            {DNS}"#
        );
        let model = testing::model(&model);
        let nodes = nodes::assemble(&model, &[]);
        assert_eq!(
            section(&Plan::new::<Honk>(&model, &nodes)).unindented(),
            [
                "us {",
                "filter: name('US 01')",
                "policy: selector",
                "default: 'US 01'",
                "}",
                "relay {",
                "filter: group('Land 1 via us')",
                "policy: selector",
                "default: 'Land 1 via us'",
                "}",
                "Land 1 via us {",
                "filter: group('us')",
                "policy: selector",
                "exit: 'Land #1'",
                "}",
            ]
        );
    }
}
