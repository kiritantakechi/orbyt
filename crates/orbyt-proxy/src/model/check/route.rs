//! The routing rules, in their order, and the target of what none matches.

use std::collections::HashSet;

use super::{
    group::read_target,
    matcher,
    read::{invalid, placed},
};
use crate::model::{
    ModelError, Route, Rule,
    files::Files,
    raw::{RawRoute, RawRule},
};

/// The model's `route`, to the `groups`, `direct` or `block`.
pub(super) fn check(
    raw: RawRoute,
    files: Files<'_>,
    groups: &HashSet<String>,
) -> Result<Route, ModelError> {
    let RawRoute { last, rule } = raw;
    Ok(Route {
        rules: placed(files, "route.rule", rule, |place, rule| {
            check_rule(place, rule, groups)
        })?,
        last: read_target("route.final", last.as_deref().unwrap_or("direct"), groups)?,
    })
}

fn check_rule(place: &str, raw: RawRule, groups: &HashSet<String>) -> Result<Rule, ModelError> {
    let (when, unless, to) = raw.into_parts();
    let when = matcher::check(place, when)?;
    if when.is_empty() {
        return Err(invalid(
            place,
            "matches nothing; route.final takes the rest",
        ));
    }
    Ok(Rule {
        when,
        unless: matcher::check(&format!("{place}: unless"), unless)?,
        to: read_target(&format!("{place}: to"), &to, groups)?,
    })
}

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn a_rule_matches_something() {
        assert_refused(&[("[[route.rule]]\nto = \"direct\"\n", "matches nothing")]);
    }
}
