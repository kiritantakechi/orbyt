//! What a group reaches through its members, its fallback and its nodes' way
//! (proxy-chains D5): no group again, no chain longer and no nesting deeper
//! than every backend follows.

use std::collections::HashMap;

use super::read::invalid;
use crate::model::{Group, ModelError, Target};

/// The most nodes one after the other that every backend dials: honk's four.
const LONGEST_CHAIN: usize = 4;
/// The most groups one inside the other that every backend chooses through:
/// honk's eight, one more of which it has for a chain's every node but the
/// first.
const DEEPEST_NESTING: usize = 8;

/// The farthest a group reaches.
#[derive(Debug, Clone, Copy)]
struct Reach {
    /// The most nodes its traffic goes through.
    nodes: usize,
    /// The most groups that choose one of them, itself among them.
    groups: usize,
}

/// Fails naming the groups of a cycle, along which a backend would choose
/// nothing, or the group whose chains are too long or that nests too deep.
pub(super) fn check(groups: &[Group]) -> Result<(), ModelError> {
    let mut known = HashMap::new();
    groups
        .iter()
        .try_for_each(|group| walk(group, groups, &mut Vec::new(), &mut known).map(drop))
}

/// How far `group` reaches, which `path` led to; `known` has the groups that
/// were walked before.
fn walk<'a>(
    group: &'a Group,
    groups: &'a [Group],
    path: &mut Vec<&'a str>,
    known: &mut HashMap<&'a str, Reach>,
) -> Result<Reach, ModelError> {
    let name = group.name.as_str();
    if let Some(start) = path.iter().position(|&on| on == name) {
        let cycle = path.get(start..).unwrap_or_default().join(" → ");
        return Err(invalid(&format!("groups {cycle} → {name}"), "a cycle"));
    }
    if let Some(reach) = known.get(name) {
        return Ok(*reach);
    }
    path.push(name);
    let mut reach = Reach {
        nodes: 1,
        groups: 1,
    };
    let inside = group.members.iter().chain(&group.fallback);
    for (target, behind) in inside
        .map(|target| (target, 0))
        .chain([(&group.via, 1)])
        .filter_map(|(target, behind)| Some((named(target, groups)?, behind)))
    {
        let further = walk(target, groups, path, known)?;
        reach = Reach {
            nodes: reach.nodes.max(further.nodes + behind),
            groups: reach.groups.max(further.groups + behind + 1),
        };
    }
    path.pop();
    let too_far = |what: &str, most: usize| {
        let place = format!("group {name:?}");
        Err(invalid(&place, format_args!("{what}, more than {most}")))
    };
    if reach.nodes > LONGEST_CHAIN {
        return too_far(&format!("a chain of {} nodes", reach.nodes), LONGEST_CHAIN);
    }
    if reach.groups > DEEPEST_NESTING {
        let what = format!("groups {} deep, a via as two", reach.groups);
        return too_far(&what, DEEPEST_NESTING);
    }
    known.insert(name, reach);
    Ok(reach)
}

/// The group `target` names, if it names one.
fn named<'a>(target: &Target, groups: &'a [Group]) -> Option<&'a Group> {
    let name = target.group()?;
    groups.iter().find(|group| group.name == name)
}

#[cfg(test)]
mod tests {
    use crate::testing::{self, DNS, assert_refused, refused};

    /// Groups `g0`, `g1` and on, `count` of them, each of which names the next
    /// as `setting` has it, a line with `NEXT` in it.
    fn row(count: usize, setting: &str) -> String {
        let group = |index: usize| {
            let next = format!("g{}", index + 1);
            let setting = if index + 1 < count { setting } else { "" };
            format!(
                "[[group]]\nname = \"g{index}\"\nnodes = [{{}}]\n{}\n",
                setting.replace("NEXT", &next)
            )
        };
        (0..count).map(group).collect()
    }

    #[test]
    fn cycles_are_refused() {
        let error = refused(
            r#"
            [[group]]
            name = "a"
            members = ["b"]

            [[group]]
            name = "b"
            fallback = "c"

            [[group]]
            name = "c"
            nodes = [{}]
            via = "a"
            "#,
        );
        assert_eq!(error, "groups a → b → c → a: a cycle");
        assert_refused(&[
            (
                "[[group]]\nname = \"a\"\nmembers = [\"a\"]\n",
                "groups a → a: a cycle",
            ),
            (
                "[[group]]\nname = \"a\"\nnodes = [{}]\nvia = \"a\"\n",
                "groups a → a: a cycle",
            ),
        ]);
    }

    #[test]
    fn chains_and_nestings_end_where_a_backend_stops_following() {
        for (setting, most, said) in [
            (
                "via = \"NEXT\"",
                4,
                "group \"g0\": a chain of 5 nodes, more than 4",
            ),
            (
                "members = [\"NEXT\"]",
                8,
                "group \"g0\": groups 9 deep, a via as two, more than 8",
            ),
            (
                "fallback = \"NEXT\"",
                8,
                "group \"g0\": groups 9 deep, a via as two, more than 8",
            ),
        ] {
            testing::model(&format!("{}{DNS}", row(most, setting)));
            assert_eq!(refused(&row(most + 1, setting)), said, "{setting}");
        }
    }
}
