//! The groups, each with the nodes the engine selected for it.

use super::{
    dialed::Dialed,
    section::{Section, call, quoted},
};
use crate::{
    model::{Group, Target},
    word::Word,
};

/// The section of `groups`, whose nodes are among the `dialed` ones.
pub(super) fn section(groups: &[Group], dialed: &Dialed<'_>) -> Section {
    Section::new("group").with_sections(groups.iter().map(|group| one(group, dialed)))
}

/// One group, with those of its nodes that are among the `dialed` ones.
fn one(group: &Group, dialed: &Dialed<'_>) -> Section {
    let nodes = dialed.members(group);
    let (groups, outbounds): (Vec<&Target>, Vec<&Target>) = group
        .members
        .iter()
        .partition(|member| member.group().is_some());
    let named = nodes
        .iter()
        .map(quoted)
        .chain(outbounds.into_iter().map(ToString::to_string));
    let named = call("name", named);
    let grouped = call("group", groups.into_iter().map(quoted));
    // Without a filter a group has every node.
    let nothing = (named.is_none() && grouped.is_none()).then_some("group()");
    // A default that names no member now, a node of a subscription that
    // dropped it, is left to the policy.
    let default = group.default.as_deref().and_then(|default| {
        let is_member = |member: &Target| member.to_string() == default;
        dialed
            .name(default)
            .filter(|name| nodes.contains(name))
            .or_else(|| group.members.iter().any(is_member).then_some(default))
    });
    Section::new(&group.name)
        .with("filter", named)
        .with("filter", grouped)
        .with("filter", nothing)
        .with("policy", [group.policy.as_str()])
        .with("tolerance", group.tolerance)
        .with("default", default.map(quoted))
        // A group that has nothing to choose stands for its fallback, or
        // drops its traffic (block): honk drops a dead group's new flows
        // without one.
        .with("final", group.fallback.as_ref())
}

#[cfg(test)]
mod tests {
    use super::{super::node, *};
    use crate::{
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
            default = "hk"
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
        let (dialed, _) = nodes::dialed(&nodes, |node| node::dialable(&node.link));
        assert_eq!(
            section(&model.groups, &Dialed::new(&dialed)).unindented(),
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
}
