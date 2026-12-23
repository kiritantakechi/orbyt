//! The routing rules, and honk's matchers, which the DNS rules share.

use super::section::{Section, call, quoted};
use crate::{
    model::{Matcher, Names, Route, Rule, Target},
    word::Word,
};

/// The section of the model's `route`.
pub(super) fn section(route: &Route) -> Section {
    // Until a rule needs the destination's name, a rule decides as soon as
    // its addresses and ports do: one that sends direct is honk's
    // direct(must), which keeps the flow in the kernel, unsniffed. After
    // one, a name honk sniffs later may decide an earlier rule.
    let unnamed = route.rules.iter().take_while(|rule| !rule.needs_name());
    let decided = unnamed.count();
    let rules = route.rules.iter().enumerate().map(|(index, rule)| {
        let must = if index < decided && rule.to == Target::Direct {
            "(must)"
        } else {
            ""
        };
        routed(conditions(rule), &format!("{}{must}", rule.to))
    });
    Section::new("routing")
        .with_lines(rules)
        .with("fallback", [&route.last])
}

/// A rule of `conditions`, all of which it needs.
pub(super) fn routed(conditions: impl Iterator<Item = String>, to: &str) -> String {
    let conditions = conditions.collect::<Vec<_>>().join(" && ");
    format!("{conditions} -> {to}")
}

/// The conditions of a routing rule: `when`'s, then `unless`'s negated.
fn conditions(rule: &Rule) -> impl Iterator<Item = String> {
    let unless = matchers(&rule.unless).map(|matcher| format!("!{matcher}"));
    matchers(&rule.when).chain(unless)
}

/// honk's matchers of `matcher`, one for each category it sets.
fn matchers(matcher: &Matcher) -> impl Iterator<Item = String> {
    // honk's `suffix:` compares raw text, so the model's suffix, a name or a
    // name below it, is the name itself and the suffix after a dot.
    let suffixes = &matcher.name.domain_suffix;
    let full = [matcher.name.domain.as_slice(), suffixes].concat();
    let below: Vec<String> = suffixes.iter().map(|name| format!(".{name}")).collect();
    // Addresses quoted: honk would read an IPv6 one's colons as a key's.
    let addresses = matcher.ip.iter().map(quoted);
    let source_addresses = matcher.source_ip.iter().map(quoted);
    [
        call("domain", names(&full, &below, &matcher.name)),
        call("dip", addresses.chain(keyed("geoip", &matcher.geoip))),
        call("dport", &matcher.port),
        call("sip", source_addresses),
        call("sport", &matcher.source_port),
        call("l4proto", matcher.network.map(Word::as_str)),
        call("pname", &matcher.process),
    ]
    .into_iter()
    .flatten()
}

/// The arguments of a matcher of names: `full` and `suffix` as honk compares
/// them, and the other kinds of `names`.
pub(super) fn names<'a>(
    full: &'a [String],
    suffix: &'a [String],
    names: &'a Names,
) -> impl Iterator<Item = String> {
    [
        keyed("full", full),
        keyed("suffix", suffix),
        keyed("keyword", &names.domain_keyword),
        keyed("regex", &names.domain_regex),
        keyed("geosite", &names.geosite),
    ]
    .into_iter()
    .flatten()
}

/// Each of `values`, quoted, after `key: `.
fn keyed(key: &str, values: &[String]) -> impl Iterator<Item = String> {
    values
        .iter()
        .map(move |value| format!("{key}: {}", quoted(value)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{self, DNS};

    #[test]
    fn rules_keep_their_categories_and_order() {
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
            geosite = ["geolocation-!cn"]
            to = "block"

            [[route.rule]]
            port = [25]
            unless = {{ geoip = ["cn"], domain_keyword = ["mail"] }}
            to = "direct"

            [[route.rule]]
            source_ip = ["10.0.0.23"]
            process = ["curl"]
            to = "direct"
            {DNS}"#
        );
        assert_eq!(
            section(&testing::model(&model).route).unindented(),
            [
                "dip('10.0.0.0/8', geoip: 'private') -> direct(must)",
                "dport(123, 1000-2000) && l4proto(udp) -> direct(must)",
                "domain(full: 'example.net', suffix: '.example.net', geosite: 'geolocation-!cn') -> block",
                "dport(25) && !domain(keyword: 'mail') && !dip(geoip: 'cn') -> direct",
                "sip('10.0.0.23') && pname(curl) -> direct",
                "fallback: block",
            ]
        );
    }
}
