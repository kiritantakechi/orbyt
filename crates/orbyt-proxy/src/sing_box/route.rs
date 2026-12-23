//! The routing rules, and the fields that match a destination, which the DNS
//! rules share.

use std::iter;

use serde_json::{Value, json};

use super::{
    dns::BOOTSTRAP,
    object::Object,
    rule_set::{List, RuleSets},
};
use crate::{
    model::{Matcher, Names, Ports, Route, Rule, Target},
    word::Word,
};

/// The model's `route`, its lists noted in `sets`.
pub(super) fn object(route: &Route, sets: &mut RuleSets) -> Object {
    // The destination's name is sniffed before the first rule that needs
    // it, as honk sniffs it. Rules before that decide on a new flow's first
    // packet, in pre-match, where `bypass` keeps a direct flow in the kernel
    // as honk's direct(must) does; later, a UDP flow's is still decided on
    // its first packet, a TCP flow's in sing-box, where `bypass` is `route`.
    let first_named = route.rules.iter().position(Rule::needs_name);
    let rules = route.rules.iter().enumerate().flat_map(|(index, rule)| {
        let sniff = (first_named == Some(index)).then(|| json!({ "action": "sniff" }));
        sniff.into_iter().chain([rule_object(rule, sets).into()])
    });
    let rules: Vec<Value> = rules.collect();
    // The rest goes to the final group; direct and block as a last rule
    // without conditions, so that pre-match decides them in the kernel too.
    let rest = match &route.last {
        Target::Group(_) => None,
        last @ (Target::Direct | Target::Block) => Some(action(last).into()),
    };
    Object::default()
        .with("final", route.last.group())
        .with("rules", rules.into_iter().chain(rest).collect::<Vec<_>>())
        .with("default_domain_resolver", BOOTSTRAP)
}

/// A routing rule: one default rule, or a logical one of several.
fn rule_object(rule: &Rule, sets: &mut RuleSets) -> Object {
    let mut parts = conjunction(&rule.when, sets);
    parts.extend(exceptions(&rule.unless, sets));
    let conditions = match <[Object; 1]>::try_from(parts) {
        Ok([only]) => only,
        Err(parts) => Object::of("logical")
            .with("mode", "and")
            .with("rules", parts),
    };
    conditions.and(action(&rule.to))
}

/// What a rule does with traffic `to` the target.
fn action(to: &Target) -> Object {
    let (action, outbound) = match to {
        Target::Direct => ("bypass", Some("direct")),
        Target::Block => ("reject", None),
        Target::Group(group) => ("route", Some(group.as_str())),
    };
    Object::default()
        .with("action", action)
        .with("outbound", outbound)
}

/// Default rules all of which match where `matcher` does. sing-box takes a
/// default rule's names and addresses as one category: a matcher that has
/// both takes two rules.
fn conjunction(matcher: &Matcher, sets: &mut RuleSets) -> Vec<Object> {
    let mut destinations = [
        destination(&matcher.name, &[], &[], sets),
        destination(&Names::default(), &matcher.ip, &matcher.geoip, sets),
    ]
    .into_iter()
    .filter(|destination| !destination.is_empty());
    let first = destinations.next().unwrap_or_default();
    let first = others(matcher).into_iter().fold(first, Object::and);
    iter::once(first).chain(destinations).collect()
}

/// Inverted default rules all of which match where nothing in `unless` does:
/// one for the destination, names and addresses alike, and one for each other
/// category.
fn exceptions(unless: &Matcher, sets: &mut RuleSets) -> Vec<Object> {
    iter::once(destination(&unless.name, &unless.ip, &unless.geoip, sets))
        .chain(others(unless))
        .filter(|category| !category.is_empty())
        .map(|category| category.with("invert", true))
        .collect()
}

/// The fields that match a destination, by its name or its address, the
/// lists of either as rule-sets.
pub(super) fn destination(
    names: &Names,
    ip: &[String],
    geoip: &[String],
    sets: &mut RuleSets,
) -> Object {
    let geosite = names.geosite.iter().map(|code| (List::Geosite, code));
    let geoip = geoip.iter().map(|code| (List::Geoip, code));
    let tags: Vec<String> = geosite
        .chain(geoip)
        .map(|(list, code)| sets.tag(list, code))
        .collect();
    Object::default()
        .with("domain", names.domain.as_slice())
        .with("domain_suffix", names.domain_suffix.as_slice())
        .with("domain_keyword", names.domain_keyword.as_slice())
        .with("domain_regex", names.domain_regex.as_slice())
        .with("ip_cidr", ip)
        .with("rule_set", tags)
}

/// The fields of the categories beside the destination, each by itself.
fn others(matcher: &Matcher) -> [Object; 5] {
    [
        ports("port", &matcher.port),
        Object::default().with("source_ip_cidr", matcher.source_ip.as_slice()),
        ports("source_port", &matcher.source_port),
        Object::default().with("network", matcher.network.map(Word::as_str)),
        Object::default().with("process_name", matcher.process.as_slice()),
    ]
}

/// Ports as `key`, single ones, and ranges as `key_range`, `first:last`.
fn ports(key: &str, ports: &[Ports]) -> Object {
    let (single, ranges): (Vec<&Ports>, Vec<&Ports>) =
        ports.iter().partition(|ports| ports.first == ports.last);
    let single: Vec<u16> = single.iter().map(|ports| ports.first).collect();
    let ranges: Vec<String> = ranges
        .iter()
        .map(|ports| format!("{}:{}", ports.first, ports.last))
        .collect();
    Object::default()
        .with(key, single)
        .with(&format!("{key}_range"), ranges)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{self, DNS};

    /// The route of the model of `text`.
    fn rendered(text: &str) -> Value {
        object(&testing::model(text).route, &mut RuleSets::default()).into()
    }

    #[test]
    fn rules_keep_their_meaning_and_order() {
        let model = format!(
            r#"
            [route]
            final = "block"

            [[route.rule]]
            geoip = ["private"]
            ip = ["10.0.0.0/8"]
            to = "direct"

            [[route.rule]]
            network = "udp"
            port = [123, "1000-2000"]
            to = "direct"

            [[route.rule]]
            domain_suffix = ["example.net"]
            geoip = ["cn"]
            to = "block"

            [[route.rule]]
            port = [25]
            unless = {{ geoip = ["cn"], domain_keyword = ["mail"], source_port = [1] }}
            to = "direct"

            [[route.rule]]
            source_ip = ["10.0.0.23"]
            process = ["curl"]
            to = "direct"
            {DNS}"#
        );
        let route = rendered(&model);
        assert_eq!(
            route.get("rules").unwrap(),
            &json!([
                {
                    "ip_cidr": ["10.0.0.0/8"], "rule_set": ["geoip-private"],
                    "action": "bypass", "outbound": "direct",
                },
                {
                    "network": "udp", "port": [123], "port_range": ["1000:2000"],
                    "action": "bypass", "outbound": "direct",
                },
                { "action": "sniff" },
                {
                    "type": "logical", "mode": "and",
                    "rules": [
                        { "domain_suffix": ["example.net"] },
                        { "rule_set": ["geoip-cn"] },
                    ],
                    "action": "reject",
                },
                {
                    "type": "logical", "mode": "and",
                    "rules": [
                        { "port": [25] },
                        { "domain_keyword": ["mail"], "rule_set": ["geoip-cn"], "invert": true },
                        { "source_port": [1], "invert": true },
                    ],
                    "action": "bypass", "outbound": "direct",
                },
                {
                    "source_ip_cidr": ["10.0.0.23"], "process_name": ["curl"],
                    "action": "bypass", "outbound": "direct",
                },
                { "action": "reject" },
            ])
        );
        assert!(route.get("final").is_none());
    }

    #[test]
    fn direct_rest_is_bypassed_in_the_kernel() {
        assert_eq!(
            rendered(DNS),
            json!({
                "rules": [{ "action": "bypass", "outbound": "direct" }],
                "default_domain_resolver": "bootstrap",
            })
        );
    }
}
