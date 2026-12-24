//! The groups, and the targets that name them.

use std::collections::HashSet;

use super::read::{each, invalid, read, read_all, read_expression, read_node_name, read_word};
use crate::model::{
    Filter, Group, ModelError, Policy, Source, Subscription, Target,
    raw::{RawFilter, RawGroup},
};

/// The target `text` names, if it does: `direct`, `block` or one of the
/// groups.
fn target(text: &str, groups: &HashSet<String>) -> Option<Target> {
    match text {
        "direct" => Some(Target::Direct),
        "block" => Some(Target::Block),
        group => groups
            .contains(group)
            .then(|| Target::Group(group.to_owned())),
    }
}

/// `text` as a target.
pub(super) fn read_target(
    place: &str,
    text: &str,
    groups: &HashSet<String>,
) -> Result<Target, ModelError> {
    read(place, "group, direct or block", text, |text| {
        target(text, groups)
    })
}

/// `via` as the way the backend's own connections go, `direct` unless the
/// model says: any target but `block`, which would let none through.
pub(super) fn read_way(
    place: &str,
    via: Option<&str>,
    groups: &HashSet<String>,
) -> Result<Target, ModelError> {
    match read_target(place, via.unwrap_or("direct"), groups)? {
        Target::Block => Err(invalid(place, "block lets nothing through")),
        way @ (Target::Direct | Target::Group(_)) => Ok(way),
    }
}

/// One group, of nodes of the `subscriptions` and other `groups`.
pub(super) fn check(
    raw: RawGroup,
    groups: &HashSet<String>,
    subscriptions: &[Subscription],
) -> Result<Group, ModelError> {
    let RawGroup {
        name,
        policy,
        nodes,
        members,
        default,
        fallback,
        tolerance,
    } = raw;
    let place = |key: &str| format!("group {name:?}: {key}");
    let policy = read_word(&place("policy"), policy.as_deref().unwrap_or("selector"))?;
    let filters = each(nodes, |filter| {
        check_filter(&place("nodes"), filter, subscriptions)
    })?;
    let another = |key: &str, text: &str| {
        let target = read_target(&place(key), text, groups)?;
        if target.group() == Some(&name) {
            return Err(invalid(&place(key), "the group itself"));
        }
        Ok(target)
    };
    let members = each(members, |member| another("members", &member))?;
    let mut named = HashSet::new();
    if let Some(twice) = members.iter().find(|member| !named.insert(*member)) {
        return Err(invalid(
            &place("members"),
            format_args!("{:?} is named twice", twice.to_string()),
        ));
    }
    let fallback = fallback
        .map(|fallback| another("fallback", &fallback))
        .transpose()?;
    // A default that is no target is a node's name, which only a rendering
    // knows.
    if let Some(default) = &default
        && let Some(target) = target(default, groups)
        && !members.contains(&target)
    {
        return Err(invalid(
            &place("default"),
            format_args!("{default:?} is none of its members"),
        ));
    }
    let default = default
        .map(|default| read_node_name(&place("default"), &default))
        .transpose()?;
    if tolerance.is_some() && policy != Policy::UrlTest {
        return Err(invalid(&place("tolerance"), "goes with urltest"));
    }
    Ok(Group {
        name,
        policy,
        filters,
        members,
        default,
        fallback,
        tolerance,
    })
}

fn check_filter(
    place: &str,
    raw: RawFilter,
    subscriptions: &[Subscription],
) -> Result<Filter, ModelError> {
    let RawFilter {
        from,
        name,
        exclude,
    } = raw;
    let source = |text: &str| {
        if text == "own" {
            return Some(Source::Own);
        }
        subscriptions
            .iter()
            .any(|subscription| subscription.name == text)
            .then(|| Source::Subscription(text.to_owned()))
    };
    let expression = |key: &str, pattern: Option<String>| {
        pattern
            .map(|pattern| read_expression(&format!("{place}: {key}"), &pattern))
            .transpose()
    };
    Ok(Filter {
        from: from
            .map(|names| {
                read_all(
                    &format!("{place}: from"),
                    "subscription, nor own",
                    names,
                    source,
                )
            })
            .transpose()?,
        name: expression("name", name)?,
        exclude: expression("exclude", exclude)?,
    })
}

/// Fails naming a cycle of groups through their members and fallbacks: a
/// backend would choose nothing along one.
pub(super) fn check_cycles(groups: &[Group]) -> Result<(), ModelError> {
    /// Walks from `name`, along `path`, failing on a group already on it.
    fn walk<'a>(
        name: &'a str,
        groups: &'a [Group],
        path: &mut Vec<&'a str>,
        done: &mut HashSet<&'a str>,
    ) -> Result<(), ModelError> {
        if let Some(start) = path.iter().position(|&on| on == name) {
            let cycle = path.get(start..).unwrap_or_default().join(" → ");
            return Err(invalid(&format!("groups {cycle} → {name}"), "a cycle"));
        }
        if !done.insert(name) {
            return Ok(());
        }
        path.push(name);
        for following in groups
            .iter()
            .filter(|group| group.name == name)
            .flat_map(|group| group.members.iter().chain(&group.fallback))
            .filter_map(Target::group)
        {
            walk(following, groups, path, done)?;
        }
        path.pop();
        Ok(())
    }
    let mut done = HashSet::new();
    groups
        .iter()
        .try_for_each(|group| walk(&group.name, groups, &mut Vec::new(), &mut done))
}

#[cfg(test)]
mod tests {
    use crate::testing::{assert_refused, refused};

    #[test]
    fn targets_must_exist() {
        assert_refused(&[
            (
                "[route]\nfinal = \"proxy\"\n",
                "route.final: \"proxy\" is no group",
            ),
            (
                "[[route.rule]]\ngeoip = [\"cn\"]\nto = \"nowhere\"\n",
                "route.rule 1: to: \"nowhere\" is no group",
            ),
            ("[geodata]\nvia = \"auto\"\n", "geodata.via"),
            (
                "[[group]]\nname = \"g\"\nmembers = [\"h\"]\n",
                "group \"g\": members",
            ),
            (
                "[[group]]\nname = \"g\"\nmembers = [\"direct\"]\ndefault = \"block\"\n",
                "none of its members",
            ),
            (
                "[[group]]\nname = \"g\"\nmembers = [\"direct\", \"direct\"]\n",
                "members: \"direct\" is named twice",
            ),
            (
                "[[group]]\nname = \"g\"\nnodes = [{ from = [\"x\"] }]\n",
                "no subscription, nor own",
            ),
            (
                "[[dns.rule]]\ngeosite = [\"cn\"]\nto = \"nowhere\"\n",
                "no DNS server",
            ),
        ]);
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
            members = ["a"]
            "#,
        );
        assert_eq!(error, "groups a → b → c → a: a cycle");
        assert_refused(&[
            (
                "[[group]]\nname = \"a\"\nmembers = [\"a\"]\n",
                "members: the group itself",
            ),
            (
                "[[group]]\nname = \"a\"\nfallback = \"a\"\n",
                "fallback: the group itself",
            ),
        ]);
    }

    #[test]
    fn settings_are_checked() {
        assert_refused(&[
            (
                "[[group]]\nname = \"g\"\nnodes = [{ name = \"(\" }]\n",
                "nodes: name",
            ),
            (
                "[[group]]\nname = \"g\"\npolicy = \"fastest\"\n",
                "none of urltest, selector",
            ),
            (
                "[[group]]\nname = \"g\"\ntolerance = 50\n",
                "tolerance: goes with urltest",
            ),
            (
                "[[group]]\nname = \"g\"\npolicy = \"urltest\"\ntolerance = 70000\n",
                "0.toml is no part of a model",
            ),
        ]);
    }
}
