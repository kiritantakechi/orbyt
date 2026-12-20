//! The nodes a rendering has: the model's own, then each subscription's,
//! named one by one, and the groups' members among them (proxy-engine D3).

use std::collections::HashSet;

use crate::{
    link::Link,
    model::{Group, Model, Source},
};

/// A node, by the name the rendering gives it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Node {
    pub(crate) name: String,
    pub(crate) link: String,
    pub(crate) source: Source,
}

/// The nodes of `model` and of `cached`, each subscription's links by its
/// name: the model's own first, then each subscription's in the model's
/// order. A link listed already is left out. Every node's name is the one
/// the model or its link gives, without the characters a backend cannot
/// quote, then made unique: a name taken already, by a node or a group or
/// as `direct` or `block`, gets ` 2`, ` 3` and so on. The names are the same
/// whichever backend renders.
pub(crate) fn assemble(model: &Model, cached: &[(&str, Vec<String>)]) -> Vec<Node> {
    let mut taken: HashSet<String> = model
        .groups
        .iter()
        .map(|group| group.name.clone())
        .chain(["direct".to_owned(), "block".to_owned()])
        .collect();
    let mut links = HashSet::new();
    let own = model
        .nodes
        .iter()
        .map(|node| (Source::Own, node.name.as_deref(), node.link.as_str()));
    let subscribed = model.subscriptions.iter().flat_map(|subscription| {
        cached
            .iter()
            .filter(|(name, _)| *name == subscription.name)
            .flat_map(|(_, links)| links)
            .map(|link| {
                (
                    Source::Subscription(subscription.name.clone()),
                    None,
                    link.as_str(),
                )
            })
    });
    own.chain(subscribed)
        .filter_map(|(source, name, text)| {
            let link = Link::parse(text)?;
            if !links.insert(link.as_str()) {
                log::debug!("a link listed twice: the later copy is left out");
                return None;
            }
            let given = name.map_or_else(|| link.name(), str::to_owned);
            let base = sanitized(&given);
            let base = if base.is_empty() {
                format!("{}-node", link.scheme())
            } else {
                base
            };
            let is_taken = |name: &str| taken.iter().any(|taken| taken.eq_ignore_ascii_case(name));
            let mut name = base.clone();
            let mut count = 1_u32;
            while is_taken(&name) {
                count += 1;
                name = format!("{base} {count}");
            }
            taken.insert(name.clone());
            Some(Node {
                name,
                link: link.as_str().to_owned(),
                source,
            })
        })
        .collect()
}

/// `name` without quotes, backslashes and control characters, its blanks
/// at either end trimmed.
fn sanitized(name: &str) -> String {
    name.chars()
        .filter(|character| !character.is_control() && !"'\"\\".contains(*character))
        .collect::<String>()
        .trim()
        .to_owned()
}

/// The nodes of `nodes` that `group` takes, in their order.
pub(crate) fn members<'a>(group: &Group, nodes: &'a [Node]) -> Vec<&'a Node> {
    nodes
        .iter()
        .filter(|node| {
            group
                .filters
                .iter()
                .any(|filter| filter.takes(&node.source, &node.name))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use std::path::PathBuf;

    use super::*;
    use crate::model;

    fn model(text: &str) -> Model {
        model::parse(&[(PathBuf::from("test.toml"), text.to_owned())]).unwrap()
    }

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

    fn names(nodes: &[&Node]) -> Vec<String> {
        nodes.iter().map(|node| node.name.clone()).collect()
    }

    #[test]
    fn own_nodes_come_first_then_each_subscription() {
        let model = model(MODEL);
        let nodes = assemble(
            &model,
            &[
                ("b", vec!["trojan://pw@b1.example:443#HK 01".to_owned()]),
                (
                    "a",
                    vec![
                        "ss://x@a1.example:1#HK 01".to_owned(),
                        "ss://x@a2.example:1#hk".to_owned(),
                    ],
                ),
            ],
        );
        let all: Vec<&Node> = nodes.iter().collect();
        assert_eq!(names(&all), ["US-ISP-01", "HK 01", "hk 2", "HK 01 2"]);
        assert_eq!(nodes.first().unwrap().source, Source::Own);
        assert_eq!(
            nodes.get(1).unwrap().source,
            Source::Subscription("a".to_owned())
        );
    }

    #[test]
    fn filters_select_by_source_and_name() {
        let model = model(MODEL);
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
        assert_eq!(names(&members(hk, &nodes)), ["香港 01"]);
        assert_eq!(
            names(&members(isp, &nodes)),
            ["US-ISP-01", "US Residential"]
        );
    }

    #[test]
    fn names_are_sanitized_and_kept_apart_from_groups() {
        let model = model(MODEL);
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
        let all: Vec<&Node> = nodes.iter().collect();
        assert_eq!(names(&all), ["US-ISP-01", "its", "HK 2", "ss-node"]);
    }
}
