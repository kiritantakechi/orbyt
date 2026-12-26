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
        via,
        default,
        fallback,
        tolerance,
    } = raw;
    let place = |key: &str| format!("group {name:?}: {key}");
    let policy = read_word(&place("policy"), policy.as_deref().unwrap_or("selector"))?;
    let filters = each(nodes, |filter| {
        check_filter(&place("nodes"), filter, subscriptions)
    })?;
    if via.is_some() && filters.is_empty() {
        return Err(invalid(
            &place("via"),
            "goes with nodes; a member that is a group has its own",
        ));
    }
    let via = read_way(&place("via"), via.as_deref(), groups)?;
    let members = each(members, |member| {
        read_target(&place("members"), &member, groups)
    })?;
    let mut named = HashSet::new();
    if let Some(twice) = members.iter().find(|member| !named.insert(*member)) {
        return Err(invalid(
            &place("members"),
            format_args!("{:?} is named twice", twice.to_string()),
        ));
    }
    let fallback = fallback
        .map(|fallback| read_target(&place("fallback"), &fallback, groups))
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
        via,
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

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn targets_must_exist() {
        assert_refused(&[
            (
                "[route]\nfinal = \"proxy\"\n",
                "route.final: \"proxy\" is no group",
            ),
            (
                "[[route.rule]]\ngeoip = [\"cn\"]\nto = \"nowhere\"\n",
                "0.toml:1: route.rule: to: \"nowhere\" is no group",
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
                "[[group]]\nname = \"g\"\nmembers = [\"direct\"]\nvia = \"direct\"\n",
                "via: goes with nodes",
            ),
            (
                "[[group]]\nname = \"g\"\nnodes = [{}]\nvia = \"block\"\n",
                "via: block lets nothing through",
            ),
            (
                "[[group]]\nname = \"g\"\npolicy = \"urltest\"\ntolerance = 70000\n",
                "0.toml is no part of a model",
            ),
        ]);
    }
}
