//! The nodes a rendering has: the model's own, then each subscription's,
//! named one by one; the groups' members among them (proxy-engine D3), and
//! the ones a backend dials.

use std::{collections::HashSet, fmt};

use serde::Serialize;

use crate::{
    link::Link,
    model::{Group, Model, Source},
    text,
};

/// A node, by the name the rendering gives it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Node {
    pub(crate) name: String,
    pub(crate) link: String,
    pub(crate) source: Source,
}

/// A node a backend cannot dial, and why.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub(crate) struct LeftOut {
    pub(crate) node: String,
    pub(crate) reason: String,
}

/// The names given already, whatever their case.
#[derive(Debug)]
struct Taken(HashSet<String>);

/// The nodes of `model` and of `cached`, each subscription's links by its
/// name, in the model's order: the model's own first. A link listed already
/// is left out. Every node's name is the one the model or its link gives,
/// without the characters a backend cannot quote, then made unique: a name
/// taken already, by a node or a group or as `direct` or `block`, gets ` 2`,
/// ` 3` and so on. The names are the same whichever backend renders.
pub(crate) fn assemble(model: &Model, cached: &[(&str, Vec<String>)]) -> Vec<Node> {
    let mut taken = Taken::new(
        model
            .groups
            .iter()
            .map(|group| group.name.as_str())
            .chain(["direct", "block"]),
    );
    let mut links = HashSet::new();
    let own = model
        .nodes
        .iter()
        .map(|node| (Source::Own, node.name.clone(), &node.link));
    let subscribed = cached.iter().flat_map(|(name, links)| {
        links
            .iter()
            .map(|link| (Source::Subscription((*name).to_owned()), None, link))
    });
    own.chain(subscribed)
        .filter_map(|(source, name, link)| {
            let link = Link::parse(link)?;
            if !links.insert(link.as_str()) {
                log::debug!("a link listed twice: the later copy is left out");
                return None;
            }
            let name = name
                .or_else(|| link.name())
                .map(|name| name.replace(text::breaks_quotes, "").trim().to_owned())
                .filter(|name| !name.is_empty())
                .unwrap_or_else(|| format!("{}-node", link.scheme()));
            Some(Node {
                name: taken.claim(&name),
                link: link.as_str().to_owned(),
                source,
            })
        })
        .collect()
}

/// The names of the nodes of `nodes` that `group` takes, in their order.
pub(crate) fn members<'a>(
    group: &Group,
    nodes: impl IntoIterator<Item = &'a Node>,
) -> Vec<&'a str> {
    nodes
        .into_iter()
        .filter(|node| {
            group
                .filters
                .iter()
                .any(|filter| filter.takes(&node.source, &node.name))
        })
        .map(|node| node.name.as_str())
        .collect()
}

/// The nodes of `nodes` a backend dials, each with what `dial` makes of it
/// for the backend's configuration, and the others, with `dial`'s reason.
pub(crate) fn dialed<T, E: fmt::Display>(
    nodes: &[Node],
    dial: impl Fn(&Node) -> Result<T, E>,
) -> (Vec<(&Node, T)>, Vec<LeftOut>) {
    let mut dialed = Vec::with_capacity(nodes.len());
    let mut left_out = Vec::new();
    for node in nodes {
        match dial(node) {
            Ok(made) => dialed.push((node, made)),
            Err(reason) => left_out.push(LeftOut {
                node: node.name.clone(),
                reason: reason.to_string(),
            }),
        }
    }
    (dialed, left_out)
}

impl fmt::Display for LeftOut {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "{} ({})", self.node, self.reason)
    }
}

impl Taken {
    fn new<'a>(names: impl Iterator<Item = &'a str>) -> Self {
        Self(names.map(str::to_ascii_lowercase).collect())
    }

    /// `name`, or the first of `name 2`, `name 3` and so on that is free,
    /// which is taken from now on.
    fn claim(&mut self, name: &str) -> String {
        let mut free = name.to_owned();
        let mut count = 1_u32;
        while !self.0.insert(free.to_ascii_lowercase()) {
            count += 1;
            free = format!("{name} {count}");
        }
        free
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing;

    const MODEL: &str = r#"
        [[subscription]]
        name = "a"
        url = "https://a.example/s"

        [[subscription]]
        name = "b"
        url = "https://b.example/s"

        [[node]]
        name = "US-ISP-01"
        link = "vless://id@us.example:443?security=reality#ignored"

        [[group]]
        name = "hk"
        policy = "urltest"
        nodes = [{ from = ["a", "b"], name = "HK|香港", exclude = "过期" }]

        [[group]]
        name = "us-isp"
        nodes = [{ from = ["own"], name = "^US-ISP-" }, { from = ["b"], name = "(?i)residential" }]

        [[dns.server]]
        name = "isp"
        address = "udp://203.0.113.53:53"
    "#;

    fn names(nodes: &[Node]) -> Vec<&str> {
        nodes.iter().map(|node| node.name.as_str()).collect()
    }

    #[test]
    fn own_nodes_come_first_then_each_subscription() {
        let model = testing::model(MODEL);
        let nodes = assemble(
            &model,
            &[
                (
                    "a",
                    vec![
                        "ss://x@a1.example:1#HK 01".to_owned(),
                        "ss://x@a2.example:1#hk".to_owned(),
                    ],
                ),
                ("b", vec!["trojan://pw@b1.example:443#HK 01".to_owned()]),
            ],
        );
        assert_eq!(names(&nodes), ["US-ISP-01", "HK 01", "hk 2", "HK 01 2"]);
        assert_eq!(nodes.first().unwrap().source, Source::Own);
        assert_eq!(
            nodes.get(1).unwrap().source,
            Source::Subscription("a".to_owned())
        );
    }

    #[test]
    fn filters_select_by_source_and_name() {
        let model = testing::model(MODEL);
        let nodes = assemble(
            &model,
            &[
                (
                    "a",
                    vec![
                        "ss://x@1.example:1#香港 01".to_owned(),
                        "ss://x@2.example:1#香港 过期".to_owned(),
                        "ss://x@3.example:1#JP Residential".to_owned(),
                    ],
                ),
                ("b", vec!["ss://x@4.example:1#US Residential".to_owned()]),
            ],
        );
        let groups = &model.groups;
        let hk = groups.first().unwrap();
        let isp = groups.get(1).unwrap();
        assert_eq!(members(hk, &nodes), ["香港 01"]);
        assert_eq!(members(isp, &nodes), ["US-ISP-01", "US Residential"]);
    }

    #[test]
    fn names_are_sanitized_and_kept_apart_from_groups() {
        let model = testing::model(MODEL);
        let nodes = assemble(
            &model,
            &[(
                "a",
                vec![
                    "ss://x@1.example:1#it%27s%22%5C".to_owned(),
                    "ss://x@2.example:1#HK".to_owned(),
                    "ss://x@3.example:1#%27".to_owned(),
                    "ss://x@1.example:1#it%27s%22%5C".to_owned(),
                ],
            )],
        );
        assert_eq!(names(&nodes), ["US-ISP-01", "its", "HK 2", "ss-node"]);
    }

    #[test]
    fn nodes_a_backend_cannot_dial_are_left_out_with_the_reason() {
        let nodes = assemble(
            &testing::model(MODEL),
            &[(
                "a",
                vec!["ssr://x#HK 01".to_owned(), "ss://x@y:1#HK 02".to_owned()],
            )],
        );
        let (dialed, left_out) = dialed(&nodes, |node| {
            node.link
                .strip_prefix("ss://")
                .map(str::to_owned)
                .ok_or("only Shadowsocks here")
        });
        let made: Vec<_> = dialed
            .iter()
            .map(|(node, made)| (node.name.as_str(), made.as_str()))
            .collect();
        assert_eq!(made, [("HK 02", "x@y:1#HK 02")]);
        let reasons: Vec<_> = left_out.iter().map(ToString::to_string).collect();
        assert_eq!(
            reasons,
            [
                "US-ISP-01 (only Shadowsocks here)",
                "HK 01 (only Shadowsocks here)"
            ]
        );
    }
}
