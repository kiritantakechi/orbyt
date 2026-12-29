//! Backend-independent rendering plan: direct nodes, chained relay nodes
//! dialed via another group, resolved group choices, and omitted nodes.

use std::{
    collections::{BTreeSet, HashMap, HashSet},
    fmt,
    hash::Hash,
};

use crate::{
    model::{Group, Model, Policy, Target},
    nodes::{LeftOut, Node, Taken, Unsupported, lacking},
    text,
};

/// How a backend dials.
pub(crate) trait Dialer {
    /// What a link is in the backend's configuration. Nodes of one are one
    /// node to the backend.
    type Dialed: Clone + Eq + Hash;

    /// The most nodes the backend dials through groups, beside `groups`
    /// groups of the model's.
    fn most_relays(groups: usize) -> usize;

    /// The link as the backend's configuration has it.
    ///
    /// # Errors
    ///
    /// When the backend cannot dial the link as it is written.
    fn dial(link: &str) -> Result<Self::Dialed, Unsupported>;

    /// Nothing, when the backend dials the node, which it dials from the
    /// router, behind each of `fronts` too.
    ///
    /// # Errors
    ///
    /// When it does not.
    fn relay(node: &Self::Dialed, fronts: &[Front<'_, Self::Dialed>]) -> Result<(), Unsupported>;
}

/// A node that may be before another in a chain.
#[derive(Debug, Clone, Copy)]
pub(crate) struct Front<'a, T> {
    pub(crate) dialed: &'a T,
    /// Whether it is the chain's first, which the router dials.
    pub(crate) is_first: bool,
}

/// The plan of a rendering, `T` being what the backend makes of a link.
#[derive(Debug)]
pub(crate) struct Plan<'a, T> {
    /// The nodes the router dials, then those dialed through a group, one for
    /// each group on the way.
    pub(crate) nodes: Vec<Planned<'a, T>>,
    pub(crate) groups: Vec<Choosing<'a>>,
    /// The nodes the backend cannot dial, or not through the group on the
    /// way.
    pub(crate) left_out: Vec<LeftOut>,
}

/// A node, dialed one way.
#[derive(Debug)]
pub(crate) struct Planned<'a, T> {
    /// The name of the node dialed this way.
    pub(crate) name: String,
    pub(crate) dialed: T,
    /// The group it is dialed through; `None` when the router dials it.
    pub(crate) via: Option<&'a str>,
}

/// A group, and what it chooses among: its nodes, then its other members.
#[derive(Debug)]
pub(crate) struct Choosing<'a> {
    pub(crate) group: &'a Group,
    pub(crate) choices: Vec<Choice<'a>>,
    /// What a selector chooses until someone does: the model's default, or
    /// else its first choice, as when a subscription dropped the default.
    pub(crate) default: Option<Choice<'a>>,
}

/// What a group may choose.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Choice<'a> {
    /// A node the router dials, by its name.
    Node(&'a str),
    /// A node dialed through a group, by its name.
    Relay(String),
    /// Another group, `direct` or `block`.
    Member(&'a Target),
}

/// The choice as the configurations name it.
impl fmt::Display for Choice<'_> {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Node(name) => formatter.write_str(name),
            Self::Relay(name) => formatter.write_str(name),
            Self::Member(target) => target.fmt(formatter),
        }
    }
}

/// The nodes a backend dials from the router, in the order they are listed.
struct Dialed<'a, T> {
    nodes: Vec<(&'a Node, T)>,
    /// For each of `nodes`, the place of the one that stands for it: the last
    /// of those that are one to the backend. A provider's notes, which copy
    /// the link of a node, come before the nodes.
    standing: Vec<usize>,
}

/// A node that a group has dialed through another.
struct Relay<'a, T> {
    /// The node's place among those the router dials.
    place: usize,
    /// The group on the way.
    via: &'a str,
    /// What the node is called when it is dialed this way.
    name: String,
    dialed: Result<T, Unsupported>,
}

impl<'a, T: Clone + Eq + Hash> Plan<'a, T> {
    /// The plan of `model`, with `nodes`, for a backend that dials as `D`
    /// does.
    pub(crate) fn new<D: Dialer<Dialed = T>>(model: &'a Model, nodes: &'a [Node]) -> Self {
        let mut left_out = Vec::new();
        let mut dialed = Vec::with_capacity(nodes.len());
        for node in nodes {
            match D::dial(&node.link) {
                Ok(link) => dialed.push((node, link)),
                Err(reason) => left_out.push(LeftOut::new(&node.name, &reason)),
            }
        }
        let dialed = Dialed::new(dialed);
        let relays = dialed.relays::<D>(model, Taken::new(model, nodes));
        let groups = model
            .groups
            .iter()
            .map(|group| Choosing::new(group, &dialed, &relays))
            .collect();
        let mut nodes = dialed.planned();
        for Relay {
            via, name, dialed, ..
        } in relays
        {
            match dialed {
                Ok(dialed) => nodes.push(Planned {
                    name,
                    dialed,
                    via: Some(via),
                }),
                Err(reason) => left_out.push(LeftOut::new(&name, &reason)),
            }
        }
        Self {
            nodes,
            groups,
            left_out,
        }
    }
}

impl<'a, T: Clone + Eq + Hash> Dialed<'a, T> {
    fn new(nodes: Vec<(&'a Node, T)>) -> Self {
        let last: HashMap<&T, usize> = (0..)
            .zip(&nodes)
            .map(|(place, (_, link))| (link, place))
            .collect();
        let standing = nodes
            .iter()
            .filter_map(|(_, link)| last.get(link).copied())
            .collect();
        Self { nodes, standing }
    }

    /// The nodes the router dials, one of those that are one.
    fn planned(self) -> Vec<Planned<'a, T>> {
        let standing: HashSet<usize> = self.standing.into_iter().collect();
        (0..)
            .zip(self.nodes)
            .filter(|(place, _)| standing.contains(place))
            .map(|(_, (node, dialed))| Planned {
                name: node.name.clone(),
                dialed,
                via: None,
            })
            .collect()
    }

    /// The nodes that `group` takes, each by its name and the place of the
    /// one that stands for it.
    fn of(&self, group: &Group) -> impl Iterator<Item = (&'a str, usize)> {
        self.nodes
            .iter()
            .zip(&self.standing)
            .filter(|((node, _), _)| group.takes(&node.source, &node.name))
            .map(|((node, _), &place)| (node.name.as_str(), place))
    }

    /// The nodes that the groups of `model` have dialed through another, each
    /// once for every such group on the way, with a name that is none of
    /// those `taken`.
    fn relays<D: Dialer<Dialed = T>>(
        &self,
        model: &'a Model,
        mut taken: Taken,
    ) -> Vec<Relay<'a, T>> {
        let most = D::most_relays(model.groups.len());
        let mut left = most;
        let mut ways = HashSet::new();
        let mut admitted: HashSet<(usize, &'a str)> = HashSet::new();
        let mut relays = Vec::new();
        for group in topological_groups(model) {
            let Some(via) = group.via.group() else {
                continue;
            };
            let fronts = self.fronts(via, model, &admitted, &mut HashSet::new());
            for (_, place) in self.of(group) {
                let Some((node, link)) = self.nodes.get(place) else {
                    continue;
                };
                if !ways.insert((place, via)) {
                    continue;
                }
                let own = node.name.replace(text::breaks_group_names, "");
                let dialed = D::relay(link, &fronts).and_then(|()| match left.checked_sub(1) {
                    None => lacking(format!("more than {most} nodes behind others")),
                    Some(fewer) => {
                        left = fewer;
                        Ok(link.clone())
                    }
                });
                if dialed.is_ok() {
                    admitted.insert((place, via));
                }
                relays.push(Relay {
                    place,
                    via,
                    name: taken.claim(format!("{own} via {via}").trim()),
                    dialed,
                });
            }
        }
        relays
    }

    /// The admitted nodes that the group called `name` may choose, those of the
    /// groups in it and of its fallback among them.
    fn fronts<'m>(
        &self,
        name: &'m str,
        model: &'m Model,
        admitted: &HashSet<(usize, &'a str)>,
        visited: &mut HashSet<&'m str>,
    ) -> Vec<Front<'_, T>> {
        if !visited.insert(name) {
            return Vec::new();
        }
        let Some(group) = model.groups.iter().find(|group| group.name == name) else {
            visited.remove(name);
            return Vec::new();
        };
        let group_via = group.via.group();
        let is_first = group_via.is_none();
        let own = self
            .of(group)
            .filter(|&(_, place)| group_via.is_none_or(|via| admitted.contains(&(place, via))))
            .filter_map(|(_, place)| self.nodes.get(place))
            .map(|(_, dialed)| Front { dialed, is_first });
        let inside = group.members.iter().chain(&group.fallback);
        let result = own
            .chain(
                inside
                    .filter_map(Target::group)
                    .flat_map(|member| self.fronts(member, model, admitted, visited)),
            )
            .collect();
        visited.remove(name);
        result
    }
}

/// Depth-first traversal state while ordering groups topologically.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Visit {
    Visiting,
    Valid,
    Invalid,
}

/// Orders `model.groups` so every upstream `via`, `members`, and `fallback`
/// dependency precedes the group referencing it, omitting groups with cyclic or
/// unresolved references.
fn topological_groups(model: &Model) -> Vec<&Group> {
    let by_name: HashMap<&str, usize> = model
        .groups
        .iter()
        .enumerate()
        .map(|(index, group)| (group.name.as_str(), index))
        .collect();
    let mut states = HashMap::with_capacity(model.groups.len());
    let mut order = Vec::with_capacity(model.groups.len());
    for index in 0..model.groups.len() {
        visit_group(index, &model.groups, &by_name, &mut states, &mut order);
    }
    order
}

fn visit_group<'a>(
    index: usize,
    groups: &'a [Group],
    by_name: &HashMap<&'a str, usize>,
    states: &mut HashMap<usize, Visit>,
    order: &mut Vec<&'a Group>,
) -> bool {
    match states.get(&index).copied() {
        Some(Visit::Valid) => return true,
        Some(Visit::Visiting | Visit::Invalid) => return false,
        None => {}
    }
    let Some(group) = groups.get(index) else {
        return false;
    };
    states.insert(index, Visit::Visiting);
    if let Some(via) = group.via.group() {
        let valid_via = by_name
            .get(via)
            .is_some_and(|&via_index| visit_group(via_index, groups, by_name, states, order));
        if !valid_via {
            states.insert(index, Visit::Invalid);
            return false;
        }
    }
    for member in group
        .members
        .iter()
        .chain(&group.fallback)
        .filter_map(Target::group)
    {
        let valid_member = by_name
            .get(member)
            .is_some_and(|&member_index| visit_group(member_index, groups, by_name, states, order));
        if !valid_member {
            states.insert(index, Visit::Invalid);
            return false;
        }
    }
    states.insert(index, Visit::Valid);
    order.push(group);
    true
}

impl<'a> Choosing<'a> {
    /// What `group` chooses among: the ones it takes of the nodes `dialed`,
    /// or of the `relays` through the group on their way, and its members.
    fn new<T: Clone + Eq + Hash>(
        group: &'a Group,
        dialed: &Dialed<'a, T>,
        relays: &[Relay<'a, T>],
    ) -> Self {
        let choice = |place: usize| match group.via.group() {
            None => {
                let (node, _) = dialed.nodes.get(place)?;
                Some(Choice::Node(&node.name))
            }
            Some(via) => relays
                .iter()
                .find(|relay| relay.place == place && relay.via == via && relay.dialed.is_ok())
                .map(|relay| Choice::Relay(relay.name.clone())),
        };
        let places: BTreeSet<usize> = dialed.of(group).map(|(_, place)| place).collect();
        let choices: Vec<Choice<'a>> = places
            .into_iter()
            .filter_map(choice)
            .chain(group.members.iter().map(Choice::Member))
            .collect();
        let named = |name: &str| {
            let place = dialed
                .of(group)
                .find_map(|(node, place)| (node == name).then_some(place));
            let member = || {
                let mut members = group.members.iter();
                members.find(|member| member.to_string() == name)
            };
            place
                .and_then(choice)
                .or_else(|| member().map(Choice::Member))
        };
        let default = match group.policy {
            Policy::UrlTest => None,
            Policy::Selector => {
                let chosen = group.default.as_deref().and_then(named);
                chosen.or_else(|| choices.first().cloned())
            }
        };
        Self {
            group,
            choices,
            default,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        nodes,
        testing::{self, DNS},
    };

    /// A backend of the tests' own: it dials `ss://`, one node more through
    /// groups than it has groups, and none of those behind `slow.example`.
    struct Fake;

    impl Dialer for Fake {
        type Dialed = String;

        fn most_relays(groups: usize) -> usize {
            groups + 1
        }

        fn dial(link: &str) -> Result<String, Unsupported> {
            match link.split_once('#') {
                Some((address, _)) if address.starts_with("ss://") => Ok(address.to_owned()),
                _ => lacking("protocol but one"),
            }
        }

        fn relay(_: &String, fronts: &[Front<'_, String>]) -> Result<(), Unsupported> {
            if fronts.iter().any(|front| front.dialed.contains("slow")) {
                return lacking("way behind a slow node");
            }
            Ok(())
        }
    }

    /// The nodes of a subscription, each of a host and a name.
    fn listed(nodes: &[(&str, &str)]) -> Vec<String> {
        nodes
            .iter()
            .map(|(host, name)| format!("ss://x@{host}.example:1#{name}"))
            .collect()
    }

    /// The model of `groups`, a subscription `a` and a DNS server.
    fn model(groups: &str) -> Model {
        testing::model(&format!(
            "[[subscription]]\nname = \"a\"\nurl = \"https://a.example/s\"\n{groups}{DNS}"
        ))
    }

    /// What each group of the plan chooses among, as the configurations name
    /// it, and its default.
    fn choices(plan: &Plan<'_, String>) -> Vec<(Vec<String>, Option<String>)> {
        plan.groups
            .iter()
            .map(|choosing| {
                let choices = choosing.choices.iter().map(ToString::to_string).collect();
                (choices, choosing.default.as_ref().map(ToString::to_string))
            })
            .collect()
    }

    /// What `choices` says of one group.
    fn choosing(choices: &[&str], default: Option<&str>) -> (Vec<String>, Option<String>) {
        (
            choices.iter().map(|&choice| choice.to_owned()).collect(),
            default.map(str::to_owned),
        )
    }

    /// The nodes of the plan, each with the group it is dialed through.
    fn ways<'p>(plan: &'p Plan<'_, String>) -> Vec<(&'p str, Option<&'p str>)> {
        plan.nodes
            .iter()
            .map(|node| (node.name.as_str(), node.via))
            .collect()
    }

    fn reasons(plan: &Plan<'_, String>) -> Vec<String> {
        plan.left_out.iter().map(ToString::to_string).collect()
    }

    #[test]
    fn groups_take_nodes_by_source_and_name() {
        let model = model(
            r#"
            [[node]]
            link = "ss://x@own.example:1#US-ISP-01"

            [[group]]
            name = "hk"
            policy = "urltest"
            nodes = [{ from = ["a"], name = "HK|香港", exclude = "过期" }]

            [[group]]
            name = "isp"
            nodes = [{ from = ["own"] }, { name = "(?i)residential" }]
            members = ["hk", "direct"]
            default = "US Residential"
            "#,
        );
        let links = listed(&[
            ("1", "香港 01"),
            ("2", "香港 过期"),
            ("3", "US Residential"),
        ]);
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Fake>(&model, &nodes);
        assert_eq!(
            choices(&plan),
            [
                choosing(&["香港 01"], None),
                choosing(
                    &["US-ISP-01", "US Residential", "hk", "direct"],
                    Some("US Residential")
                ),
            ]
        );
    }

    #[test]
    fn a_selector_without_its_default_has_its_first_choice() {
        let model = model(
            r#"
            [[group]]
            name = "gone"
            nodes = [{ name = "HK" }]
            default = "HK 09"

            [[group]]
            name = "member"
            nodes = [{ name = "HK" }]
            members = ["direct"]
            default = "direct"

            [[group]]
            name = "nothing"
            nodes = [{ name = "JP" }]
            "#,
        );
        let nodes = nodes::assemble(&model, &[("a", listed(&[("1", "HK 01"), ("2", "HK 02")]))]);
        assert_eq!(
            choices(&Plan::new::<Fake>(&model, &nodes)),
            [
                choosing(&["HK 01", "HK 02"], Some("HK 01")),
                choosing(&["HK 01", "HK 02", "direct"], Some("direct")),
                choosing(&[], None),
            ]
        );
    }

    #[test]
    fn nodes_that_are_one_to_the_backend_are_one() {
        let model = model(
            r#"
            [[group]]
            name = "all"
            nodes = [{}]
            default = "Traffic left"

            [[group]]
            name = "relay"
            nodes = [{ name = "left$" }]
            via = "all"
            "#,
        );
        let links = listed(&[("1", "Traffic left"), ("2", "HK 02"), ("1", "HK 01")]);
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Fake>(&model, &nodes);
        assert_eq!(
            ways(&plan),
            [
                ("HK 02", None),
                ("HK 01", None),
                ("HK 01 via all", Some("all")),
            ]
        );
        assert_eq!(
            choices(&plan),
            [
                choosing(&["HK 02", "HK 01"], Some("HK 01")),
                choosing(&["HK 01 via all"], Some("HK 01 via all")),
            ]
        );
    }

    #[test]
    fn a_node_is_dialed_once_for_each_group_on_the_way() {
        let model = model(
            r#"
            [[group]]
            name = "hk"
            nodes = [{ name = "^HK" }]

            [[group]]
            name = "jp"
            nodes = [{ name = "^JP" }]

            [[group]]
            name = "through-hk"
            nodes = [{ name = "^US" }]
            via = "hk"
            default = "US #1, {a|b}"

            [[group]]
            name = "again"
            nodes = [{ name = "^US" }]
            via = "hk"

            [[group]]
            name = "through-jp"
            nodes = [{ name = "^US" }]
            via = "jp"
            "#,
        );
        let links = listed(&[
            ("1", "HK 01"),
            ("2", "US #1, {a|b}"),
            ("3", "US 1 ab via hk"),
        ]);
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Fake>(&model, &nodes);
        assert_eq!(
            ways(&plan).get(3..).unwrap(),
            [
                ("US 1 ab via hk 2", Some("hk")),
                ("US 1 ab via hk via hk", Some("hk")),
                ("US 1 ab via jp", Some("jp")),
                ("US 1 ab via hk via jp", Some("jp")),
            ]
        );
        let through_hk = choosing(
            &["US 1 ab via hk 2", "US 1 ab via hk via hk"],
            Some("US 1 ab via hk 2"),
        );
        assert_eq!(
            choices(&plan).get(2..4).unwrap(),
            [through_hk.clone(), through_hk]
        );
    }

    #[test]
    fn nodes_a_backend_cannot_dial_are_left_out_with_the_reason() {
        let model = model(
            r#"
            [[group]]
            name = "front"
            nodes = [{ name = "^HK" }]

            [[group]]
            name = "slow"
            nodes = [{ name = "^slow" }]

            [[group]]
            name = "outer"
            members = ["direct"]
            fallback = "slow"

            [[group]]
            name = "slowed"
            nodes = [{ name = "^US 1" }]
            via = "outer"

            [[group]]
            name = "relay"
            nodes = [{ name = "^US" }]
            via = "front"
            "#,
        );
        let mut links = listed(&[
            ("1", "HK"),
            ("slow", "slow 1"),
            ("11", "US 1"),
            ("12", "US 2"),
            ("13", "US 3"),
            ("14", "US 4"),
            ("15", "US 5"),
            ("16", "US 6"),
            ("17", "US 7"),
        ]);
        links.push("ssr://x#US 8".to_owned());
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Fake>(&model, &nodes);
        assert_eq!(
            reasons(&plan),
            [
                "US 8 (no protocol but one)",
                "US 1 via outer (no way behind a slow node)",
                "US 7 via front (no more than 6 nodes behind others)",
            ]
        );
    }

    struct Strict;

    impl Dialer for Strict {
        type Dialed = String;

        fn most_relays(_: usize) -> usize {
            usize::MAX
        }

        fn dial(link: &str) -> Result<String, Unsupported> {
            Fake::dial(link)
        }

        fn relay(node: &String, fronts: &[Front<'_, String>]) -> Result<(), Unsupported> {
            if node.contains("entry-only") {
                return lacking("entry-only node behind another");
            }
            if fronts
                .iter()
                .any(|front| !front.is_first && front.dialed.contains("entry-only"))
            {
                return lacking("way behind an unadmitted intermediate node");
            }
            Ok(())
        }
    }

    #[test]
    fn multi_hop_relays_follow_via_order_and_admitted_fronts_only() {
        let model = model(
            r#"
            [[group]]
            name = "exit"
            nodes = [{ name = "^Exit" }]
            via = "mid"

            [[group]]
            name = "mid"
            nodes = [{ name = "^Mid" }]
            via = "entry"

            [[group]]
            name = "entry"
            nodes = [{ name = "^Entry" }]
            "#,
        );
        let links = listed(&[
            ("1", "Entry 01"),
            ("entry-only", "Mid EntryOnly"),
            ("2", "Mid Relay"),
            ("3", "Exit 01"),
        ]);
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Strict>(&model, &nodes);
        assert_eq!(
            choices(&plan),
            [
                choosing(&["Exit 01 via mid"], Some("Exit 01 via mid")),
                choosing(&["Mid Relay via entry"], Some("Mid Relay via entry")),
                choosing(&["Entry 01"], Some("Entry 01")),
            ]
        );
        assert_eq!(
            reasons(&plan),
            ["Mid EntryOnly via entry (no entry-only node behind another)"]
        );
    }

    #[test]
    fn cyclic_or_unresolved_via_is_skipped_without_admitting_relays() {
        let mut model = model(
            r#"
            [[group]]
            name = "good-front"
            nodes = [{ name = "^HK" }]

            [[group]]
            name = "good-relay"
            nodes = [{ name = "^US" }]
            via = "good-front"

            [[group]]
            name = "cycle-a"
            nodes = [{ name = "^US" }]

            [[group]]
            name = "cycle-b"
            nodes = [{ name = "^US" }]

            [[group]]
            name = "orphan"
            nodes = [{ name = "^US" }]
            "#,
        );
        for group in &mut model.groups {
            match group.name.as_str() {
                "cycle-a" => group.via = Target::Group("cycle-b".to_owned()),
                "cycle-b" => group.via = Target::Group("cycle-a".to_owned()),
                "orphan" => group.via = Target::Group("missing".to_owned()),
                _ => {}
            }
        }
        let links = listed(&[("1", "HK 01"), ("2", "US 01")]);
        let nodes = nodes::assemble(&model, &[("a", links)]);
        let plan = Plan::new::<Strict>(&model, &nodes);
        assert_eq!(
            ways(&plan),
            [
                ("HK 01", None),
                ("US 01", None),
                ("US 01 via good-front", Some("good-front")),
            ]
        );
        assert_eq!(
            choices(&plan),
            [
                choosing(&["HK 01"], Some("HK 01")),
                choosing(&["US 01 via good-front"], Some("US 01 via good-front")),
                choosing(&[], None),
                choosing(&[], None),
                choosing(&[], None),
            ]
        );
    }
}
