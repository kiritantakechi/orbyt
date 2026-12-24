//! The nodes a rendering has: the model's own, then each subscription's,
//! named one by one; the groups' members among them (proxy-engine D3), and
//! the ones a backend dials.

use std::{
    collections::{HashMap, HashSet},
    fmt,
};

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

/// Why a backend cannot dial a node.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub(crate) enum Unsupported {
    /// The link asks for something the backend does not have.
    #[error("no {0}")]
    Lacking(String),
    /// The link lacks a part, or has one that cannot be read.
    #[error("the link has {0}")]
    Malformed(&'static str),
}

/// The names given already, whatever their case, each with the last number
/// that told a node of the name from the one before.
#[derive(Debug)]
struct Taken(HashMap<String, u32>);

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
pub(crate) fn dialed<T>(
    nodes: &[Node],
    dial: impl Fn(&Node) -> Result<T, Unsupported>,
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

/// Something a link asks for that the backend does not have.
pub(crate) fn lacking<T>(feature: impl Into<String>) -> Result<T, Unsupported> {
    Err(Unsupported::Lacking(feature.into()))
}

/// `value`, when there is one: one of `known`, or else a `feature` the
/// backend does not have.
pub(crate) fn one_of<'a>(
    feature: &str,
    known: &[&str],
    value: Option<&'a str>,
) -> Result<Option<&'a str>, Unsupported> {
    match value {
        Some(value) if !known.contains(&value) => lacking(format!("{feature} {value}")),
        value => Ok(value),
    }
}

impl fmt::Display for LeftOut {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "{} ({})", self.node, self.reason)
    }
}

impl Taken {
    fn new<'a>(names: impl Iterator<Item = &'a str>) -> Self {
        Self(names.map(|name| (name.to_ascii_lowercase(), 1)).collect())
    }

    /// `name`, or the first of `name 2`, `name 3` and so on that is free,
    /// which is taken from now on.
    fn claim(&mut self, name: &str) -> String {
        let Self(taken) = self;
        let key = name.to_ascii_lowercase();
        let Some(mut number) = taken.get(&key).copied() else {
            taken.insert(key, 1);
            return name.to_owned();
        };
        let free = loop {
            number += 1;
            let free = format!("{name} {number}");
            if !taken.contains_key(&free.to_ascii_lowercase()) {
                break free;
            }
        };
        taken.insert(key, number);
        taken.insert(free.to_ascii_lowercase(), 1);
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
                .ok_or_else(|| Unsupported::Lacking("protocol but one".to_owned()))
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
                "US-ISP-01 (no protocol but one)",
                "HK 01 (no protocol but one)"
            ]
        );
    }
}
