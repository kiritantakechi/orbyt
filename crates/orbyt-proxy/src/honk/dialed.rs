//! The nodes honk dials, no two of which may dial alike: honk knows a node by
//! what it dials, not by its name.

use std::collections::{HashMap, HashSet};

use crate::{
    model::Group,
    nodes::{self, Node},
};

/// The nodes honk dials, with their links as it takes them. Those of one link
/// are one node to honk, by the last of their names: a provider's notes, which
/// copy the link of a node, come before the nodes.
#[derive(Debug)]
pub(super) struct Dialed<'a> {
    nodes: &'a [(&'a Node, String)],
    /// The name honk has each node by.
    names: HashMap<&'a str, &'a str>,
}

impl<'a> Dialed<'a> {
    pub(super) fn new(nodes: &'a [(&'a Node, String)]) -> Self {
        let links = || {
            nodes
                .iter()
                .map(|(node, link)| (node.name.as_str(), link.as_str()))
        };
        let last: HashMap<&str, &str> = links().map(|(name, link)| (link, name)).collect();
        let names = links()
            .filter_map(|(name, link)| Some((name, *last.get(link)?)))
            .collect();
        Self { nodes, names }
    }

    /// honk's nodes, each by its name and with its link, in the model's order.
    pub(super) fn nodes(&self) -> impl Iterator<Item = (&'a str, &'a str)> {
        self.nodes
            .iter()
            .map(|(node, link)| (node.name.as_str(), link.as_str()))
            .filter(|(name, _)| self.name(name) == Some(name))
    }

    /// The names of the nodes `group` takes, each once, in their order.
    pub(super) fn members(&self, group: &Group) -> Vec<&'a str> {
        let mut listed = HashSet::new();
        nodes::members(group, self.nodes.iter().map(|(node, _)| *node))
            .into_iter()
            .filter_map(|name| self.name(name))
            .filter(|&name| listed.insert(name))
            .collect()
    }

    /// The name honk has the node called `name` by; `None` when it dials none
    /// of the name.
    pub(super) fn name(&self, name: &str) -> Option<&'a str> {
        self.names.get(name).copied()
    }
}

#[cfg(test)]
mod tests {
    use super::{super::node, *};
    use crate::testing::{self, DNS};

    #[test]
    fn nodes_of_one_link_are_one_by_the_last_name() {
        let model = testing::model(&format!(
            r#"
            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [[group]]
            name = "all"
            nodes = [{{}}]

            [[group]]
            name = "hk"
            nodes = [{{ name = "HK" }}]
            {DNS}"#
        ));
        let links = [
            "trojan://pw@hk.example:443?sni=a.example#120 GB left",
            "trojan://pw@jp.example:443#JP 01",
            "trojan://pw@hk.example:443?sni=a.example&fp=#HK 01",
            // {"add":"us.example","port":443,"id":"00000000-0000-4000-8000-000000000001","ps":…}
            "vmess://eyJhZGQiOiJ1cy5leGFtcGxlIiwicG9ydCI6NDQzLCJpZCI6IjAwMDAwMDAwLTAwMDAtNDAwMC04MDAwLTAwMDAwMDAwMDAwMSIsInBzIjoiQSJ9",
            "vmess://eyJwcyI6IkIiLCJhZGQiOiJ1cy5leGFtcGxlIiwicG9ydCI6NDQzLCJpZCI6IjAwMDAwMDAwLTAwMDAtNDAwMC04MDAwLTAwMDAwMDAwMDAwMSJ9",
        ];
        let nodes = nodes::assemble(&model, &[("a", links.map(str::to_owned).to_vec())]);
        let (dialed, left_out) = nodes::dialed(&nodes, |node| node::dialable(&node.link));
        assert_eq!(left_out, []);
        let dialed = Dialed::new(&dialed);
        let names: Vec<&str> = dialed.nodes().map(|(name, _)| name).collect();
        assert_eq!(names, ["JP 01", "HK 01", "B"]);
        let members: Vec<Vec<&str>> = model
            .groups
            .iter()
            .map(|group| dialed.members(group))
            .collect();
        assert_eq!(members, [vec!["HK 01", "JP 01", "B"], vec!["HK 01"]]);
        assert_eq!(dialed.name("120 GB left"), Some("HK 01"));
        assert_eq!(dialed.name("US"), None);
    }
}
