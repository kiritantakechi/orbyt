//! Checking the merged model: its files' text, read as what every backend
//! can do. A message says where it is, then what is wrong there.

use std::{
    collections::HashSet,
    fmt::Display,
    net::{IpAddr, SocketAddr},
    time::Duration,
};

use regex::Regex;

use super::{
    Api, Dns, DnsAddress, DnsRule, DnsTarget, Filter, General, Geodata, Group, Matcher, Model,
    ModelError, Names, OwnNode, Policy, Ports, Route, Rule, Server, Source, Subscription, Target,
    raw::{
        RawApi, RawDns, RawDnsRule, RawFilter, RawGeneral, RawGroup, RawMatcher, RawModel, RawNode,
        RawPorts, RawRoute, RawRule, RawServer, RawSubscription,
    },
};
use crate::{duration, http::Url, link::Link, text, word::Word};

/// A subscription's interval when the model sets none.
const DAILY: Duration = Duration::from_hours(24);
/// The shortest interval a subscription may have.
const SHORTEST_INTERVAL: Duration = Duration::from_mins(1);
/// The shortest interval the health check may have.
const SHORTEST_CHECK_INTERVAL: Duration = Duration::from_secs(1);
/// The DNS port, which a resolver without one has.
const DNS_PORT: u16 = 53;
/// The query types a DNS rule may name.
const QUERY_TYPES: [&str; 12] = [
    "a", "aaaa", "any", "cname", "https", "mx", "ns", "ptr", "soa", "srv", "svcb", "txt",
];

/// The merged model, checked whole.
pub(super) fn check(raw: RawModel) -> Result<Model, ModelError> {
    let RawModel {
        general,
        subscription,
        node,
        group,
        route,
        dns,
        api,
        geodata,
    } = raw;
    let general = check_general(general)?;
    unique("subscription", subscription.iter().map(|raw| &raw.name))?;
    let subscriptions = each(subscription, check_subscription)?;
    let nodes = numbered("node", node, check_node)?;
    let names = unique("group", group.iter().map(|raw| &raw.name))?;
    let groups = each(group, |group| check_group(group, &names, &subscriptions))?;
    check_cycles(&groups)?;
    Ok(Model {
        general,
        subscriptions,
        nodes,
        groups,
        route: check_route(route, &names)?,
        dns: check_dns(dns, &names)?,
        api: api.map(check_api).transpose()?,
        geodata: Geodata {
            via: read_way("geodata.via", geodata.via.as_deref(), &names)?,
        },
    })
}

/// What is wrong at `place`, as an error.
fn invalid(place: &str, problem: impl Display) -> ModelError {
    ModelError::Invalid(format!("{place}: {problem}"))
}

/// Every one of `values`, as `check` makes it, or the first error.
fn each<T, U>(
    values: impl IntoIterator<Item = T>,
    check: impl FnMut(T) -> Result<U, ModelError>,
) -> Result<Vec<U>, ModelError> {
    values.into_iter().map(check).collect()
}

/// Every one of `values`, as [`each`] does, with its place: `kind` and its
/// number, from 1.
fn numbered<T, U>(
    kind: &str,
    values: Vec<T>,
    check: impl Fn(&str, T) -> Result<U, ModelError>,
) -> Result<Vec<U>, ModelError> {
    each((1_usize..).zip(values), |(number, value)| {
        check(&format!("{kind} {number}"), value)
    })
}

/// `text` as `parse` reads it; `what` says what it has to be.
fn read<T>(
    place: &str,
    what: &str,
    text: &str,
    parse: impl Fn(&str) -> Option<T>,
) -> Result<T, ModelError> {
    parse(text).ok_or_else(|| invalid(place, format_args!("{text:?} is no {what}")))
}

/// Every one of `texts`, as [`read`] does.
fn read_all<T>(
    place: &str,
    what: &str,
    texts: Vec<String>,
    parse: impl Fn(&str) -> Option<T>,
) -> Result<Vec<T>, ModelError> {
    each(texts, |text| read(place, what, &text, &parse))
}

/// `text` as the value of a closed set whose word it is.
fn read_word<T: Word>(place: &str, text: &str) -> Result<T, ModelError> {
    T::from_word(text)
        .ok_or_else(|| invalid(place, format_args!("{text:?} is none of {}", T::list())))
}

/// A reading of a text that keeps it as it is where `holds` is true of it.
fn kept(holds: impl Fn(&str) -> bool) -> impl Fn(&str) -> Option<String> {
    move |text| holds(text).then(|| text.to_owned())
}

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
fn read_target(place: &str, text: &str, groups: &HashSet<String>) -> Result<Target, ModelError> {
    read(place, "group, direct or block", text, |text| {
        target(text, groups)
    })
}

/// `via` as the way the backend's own connections go, `direct` unless the
/// model says: any target but `block`, which would let none through.
fn read_way(
    place: &str,
    via: Option<&str>,
    groups: &HashSet<String>,
) -> Result<Target, ModelError> {
    match read_target(place, via.unwrap_or("direct"), groups)? {
        Target::Block => Err(invalid(place, "block lets nothing through")),
        way @ (Target::Direct | Target::Group(_)) => Ok(way),
    }
}

/// `text` as a URL.
fn read_url(place: &str, text: &str) -> Result<Url, ModelError> {
    Url::parse(text).map_err(|error| invalid(place, error))
}

/// `text` as an interval of `shortest` or longer.
fn read_interval(place: &str, text: &str, shortest: Duration) -> Result<Duration, ModelError> {
    let interval = duration::parse(text).map_err(|error| invalid(place, error))?;
    if interval < shortest {
        return Err(invalid(
            place,
            format_args!("at least {}s", shortest.as_secs()),
        ));
    }
    Ok(interval)
}

/// `pattern` as an expression.
fn read_expression(place: &str, pattern: &str) -> Result<Regex, ModelError> {
    Regex::new(pattern).map_err(|error| invalid(place, error))
}

/// `text` as a node's name, which goes between a backend's quotes.
fn read_node_name(place: &str, text: &str) -> Result<String, ModelError> {
    let what = "name without quotes, backslashes and control characters";
    read(place, what, text, kept(text::is_quotable))
}

/// The names, each a name and none twice.
fn unique<'a>(
    kind: &str,
    names: impl Iterator<Item = &'a String>,
) -> Result<HashSet<String>, ModelError> {
    let mut seen = HashSet::new();
    for name in names {
        let place = format!("{kind} {name:?}");
        if !text::is_name(name) {
            return Err(invalid(
                &place,
                format_args!(
                    "a name is a letter, then letters, digits, - and _, and none of {}",
                    text::RESERVED.join(", ")
                ),
            ));
        }
        if !seen.insert(name.clone()) {
            return Err(invalid(&place, "declared twice"));
        }
    }
    Ok(seen)
}

fn check_general(raw: RawGeneral) -> Result<General, ModelError> {
    let RawGeneral {
        log_level,
        check_url,
        check_interval,
        bootstrap_resolver,
    } = raw;
    if let Some(url) = &check_url {
        read_url("general.check_url", url)?;
    }
    Ok(General {
        log_level: read_word("general.log_level", log_level.as_deref().unwrap_or("info"))?,
        check_url,
        check_interval: check_interval
            .map(|text| read_interval("general.check_interval", &text, SHORTEST_CHECK_INTERVAL))
            .transpose()?,
        bootstrap_resolver: bootstrap_resolver
            .map(|text| {
                read(
                    "general.bootstrap_resolver",
                    "address, or address and port",
                    &text,
                    resolver,
                )
            })
            .transpose()?,
    })
}

/// A resolver's address: an IP address, with a port or not.
fn resolver(text: &str) -> Option<SocketAddr> {
    text.parse().ok().or_else(|| {
        text.parse()
            .ok()
            .map(|address| SocketAddr::new(address, DNS_PORT))
    })
}

fn check_subscription(raw: RawSubscription) -> Result<Subscription, ModelError> {
    let RawSubscription {
        name,
        url,
        interval,
        user_agent,
    } = raw;
    let place = |key: &str| format!("subscription {name:?}: {key}");
    Ok(Subscription {
        url: read_url(&place("url"), &url)?,
        interval: interval.map_or(Ok(DAILY), |text| {
            read_interval(&place("interval"), &text, SHORTEST_INTERVAL)
        })?,
        user_agent: user_agent
            .map(|text| {
                let what = "line of printable ASCII";
                read(&place("user_agent"), what, &text, kept(text::is_printable))
            })
            .transpose()?,
        name,
    })
}

fn check_node(place: &str, raw: RawNode) -> Result<OwnNode, ModelError> {
    let RawNode { name, link } = raw;
    // The message leaves the link out: it holds the node's password.
    let link = Link::parse(&link).ok_or_else(|| {
        invalid(
            place,
            "not a share link (scheme://…, on one line, without ' or \\)",
        )
    })?;
    Ok(OwnNode {
        name: name
            .map(|name| read_node_name(&format!("{place}: name"), &name))
            .transpose()?,
        link: link.as_str().to_owned(),
    })
}

fn check_group(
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
fn check_cycles(groups: &[Group]) -> Result<(), ModelError> {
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

fn check_route(raw: RawRoute, groups: &HashSet<String>) -> Result<Route, ModelError> {
    let RawRoute { last, rule } = raw;
    Ok(Route {
        rules: numbered("route.rule", rule, |place, rule| {
            check_rule(place, rule, groups)
        })?,
        last: read_target("route.final", last.as_deref().unwrap_or("direct"), groups)?,
    })
}

fn check_rule(place: &str, raw: RawRule, groups: &HashSet<String>) -> Result<Rule, ModelError> {
    let (when, unless, to) = raw.into_parts();
    let when = check_matcher(place, when)?;
    if when.is_empty() {
        return Err(invalid(
            place,
            "matches nothing; route.final takes the rest",
        ));
    }
    Ok(Rule {
        when,
        unless: check_matcher(&format!("{place}: unless"), unless)?,
        to: read_target(&format!("{place}: to"), &to, groups)?,
    })
}

fn check_matcher(place: &str, raw: RawMatcher) -> Result<Matcher, ModelError> {
    let RawMatcher {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
        ip,
        geoip,
        port,
        source_ip,
        source_port,
        network,
        process,
    } = raw;
    let name = Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    };
    let at = |key: &str| format!("{place}: {key}");
    let addresses = |key: &str, texts: Vec<String>| {
        read_all(&at(key), "address or network", texts, kept(is_network))
    };
    let ports = |key: &str, ports: Vec<RawPorts>| {
        let texts = ports.iter().map(ToString::to_string).collect();
        read_all(&at(key), "port or range of them", texts, Ports::parse)
    };
    let is_program = |text: &str| text::is_made_of(text, "._+-");
    Ok(Matcher {
        name: check_names(place, name)?,
        ip: addresses("ip", ip)?,
        geoip: read_codes(&at("geoip"), geoip)?,
        port: ports("port", port)?,
        source_ip: addresses("source_ip", source_ip)?,
        source_port: ports("source_port", source_port)?,
        network: network
            .map(|text| read_word(&at("network"), &text))
            .transpose()?,
        process: read_all(&at("process"), "program's name", process, kept(is_program))?,
    })
}

/// Whether `text` is an address or a network, such as `203.0.113.1` or
/// `2001:db8::/32`.
fn is_network(text: &str) -> bool {
    let (address, length) = text
        .split_once('/')
        .map_or((text, None), |(address, length)| (address, Some(length)));
    address.parse::<IpAddr>().is_ok_and(|address| {
        let most = if address.is_ipv4() { 32 } else { 128 };
        length.is_none_or(|length| length.parse::<u8>().is_ok_and(|length| length <= most))
    })
}

fn check_names(place: &str, raw: Names) -> Result<Names, ModelError> {
    let Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    } = raw;
    let at = |key: &str| format!("{place}: {key}");
    let domains = |key: &str, texts: Vec<String>| {
        read_all(&at(key), "domain name", texts, |text| {
            kept(|text| text::is_made_of(text, "._-"))(&text.to_ascii_lowercase())
        })
    };
    // A suffix is written with its dot or without.
    let suffixes = domain_suffix
        .iter()
        .map(|suffix| suffix.trim_start_matches('.').to_owned())
        .collect();
    Ok(Names {
        domain: domains("domain", domain)?,
        domain_suffix: domains("domain_suffix", suffixes)?,
        domain_keyword: domains("domain_keyword", domain_keyword)?,
        domain_regex: each(domain_regex, |pattern| {
            let place = at("domain_regex");
            let what = "expression without quotes, backslashes and control characters; [.] is a \
                        literal dot";
            read_expression(&place, &pattern)?;
            read(&place, what, &pattern, kept(text::is_quotable))
        })?,
        geosite: read_codes(&at("geosite"), geosite)?,
    })
}

/// Codes of geosite and geoip lists, such as `cn`, `google@cn` or
/// `geolocation-!cn`.
fn read_codes(place: &str, texts: Vec<String>) -> Result<Vec<String>, ModelError> {
    read_all(place, "list's code", texts, |text| {
        kept(|text| text::is_made_of(text, "!@._-"))(&text.to_ascii_lowercase())
    })
}

fn check_dns(raw: RawDns, groups: &HashSet<String>) -> Result<Dns, ModelError> {
    let RawDns {
        prefer,
        last,
        server,
        rule,
    } = raw;
    let names = unique("dns.server", server.iter().map(|raw| &raw.name))?;
    let first = server
        .first()
        .map(|server| server.name.clone())
        .ok_or_else(|| invalid("dns", "no server; add a [[dns.server]]"))?;
    Ok(Dns {
        prefer: prefer
            .map(|text| read_word("dns.prefer", &text))
            .transpose()?,
        servers: each(server, |server| check_server(server, groups))?,
        rules: numbered("dns.rule", rule, |place, rule| {
            check_dns_rule(place, rule, &names)
        })?,
        last: last.map_or(Ok(first), |last| read_server("dns.final", &last, &names))?,
    })
}

fn check_server(raw: RawServer, groups: &HashSet<String>) -> Result<Server, ModelError> {
    let RawServer { name, address, via } = raw;
    let place = |key: &str| format!("dns.server {name:?}: {key}");
    Ok(Server {
        address: DnsAddress::parse(&address)
            .map_err(|error| invalid(&place("address"), format_args!("{address:?}: {error}")))?,
        via: read_way(&place("via"), via.as_deref(), groups)?,
        name,
    })
}

/// `text` as one of the DNS servers, by name.
fn read_server(place: &str, text: &str, servers: &HashSet<String>) -> Result<String, ModelError> {
    read(
        place,
        "DNS server",
        text,
        kept(|text| servers.contains(text)),
    )
}

fn check_dns_rule(
    place: &str,
    raw: RawDnsRule,
    servers: &HashSet<String>,
) -> Result<DnsRule, ModelError> {
    let RawDnsRule {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
        types,
        to,
    } = raw;
    let name = Names {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
    };
    let name = check_names(place, name)?;
    let types = read_all(
        &format!("{place}: type"),
        &format!("query type a rule may name: {}", QUERY_TYPES.join(", ")),
        types,
        |text| kept(|text| QUERY_TYPES.contains(&text))(&text.to_ascii_lowercase()),
    )?;
    if name.is_empty() && types.is_empty() {
        return Err(invalid(place, "matches nothing; dns.final takes the rest"));
    }
    let to = match to.as_str() {
        "reject" => DnsTarget::Reject,
        server => DnsTarget::Server(read_server(&format!("{place}: to"), server, servers)?),
    };
    Ok(DnsRule { name, types, to })
}

fn check_api(raw: RawApi) -> Result<Api, ModelError> {
    let RawApi {
        listen,
        secret,
        ui,
        allowed_hosts,
    } = raw;
    let listen = read("api.listen", "address and port", &listen, |text| {
        text.parse().ok()
    })?;
    if !text::is_secret(&secret) {
        return Err(invalid(
            "api.secret",
            format_args!(
                "at least {} printable characters, without blanks, quotes or backslashes",
                text::SHORTEST_SECRET
            ),
        ));
    }
    let allowed_hosts = read_all(
        "api.allowed_hosts",
        "name or address, with a port or without",
        allowed_hosts,
        kept(text::is_authority),
    )?;
    Ok(Api {
        listen,
        secret,
        ui,
        allowed_hosts,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testing::{self, DNS};

    /// What is wrong with the model of `text` and a DNS server.
    fn refused(text: &str) -> String {
        match testing::parse(&[text, DNS]) {
            Ok(model) => panic!("{text:?} was taken: {model:?}"),
            Err(error) => error.to_string(),
        }
    }

    /// Fails unless each text is refused with what goes with it.
    fn assert_refused(cases: &[(&str, &str)]) {
        for (text, said) in cases {
            let error = refused(text);
            assert!(error.contains(said), "{text:?}: {error}");
        }
    }

    #[test]
    fn settings_left_out_have_their_defaults() {
        let model = testing::parse(&[
            r#"
            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [[subscription]]
            name = "b"
            url = "https://b.example/s"
            interval = "6h"

            [[group]]
            name = "proxy"
            "#,
            DNS,
        ])
        .unwrap();
        let intervals: Vec<_> = model
            .subscriptions
            .iter()
            .map(|subscription| subscription.interval)
            .collect();
        assert_eq!(intervals, [DAILY, Duration::from_hours(6)]);
        assert_eq!(model.groups.first().unwrap().policy, Policy::Selector);
        assert_eq!(model.general.log_level.as_str(), "info");
        assert_eq!(model.dns.last, "isp");
        assert_eq!(model.route.last, Target::Direct);
        assert_eq!(model.geodata.via, Target::Direct);
        assert!(model.api.is_none());
    }

    #[test]
    fn names_are_checked() {
        assert_refused(&[
            ("[[group]]\nname = \"direct\"\n", "a name is a letter"),
            ("[[group]]\nname = \"a b\"\n", "a name is a letter"),
            (
                "[[group]]\nname = \"a\"\n[[group]]\nname = \"a\"\n",
                "group \"a\": declared twice",
            ),
            (
                "[[subscription]]\nname = \"own\"\nurl = \"https://a.example/\"\n",
                "a name is a letter",
            ),
        ]);
    }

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
    fn rules_values_are_checked() {
        assert_refused(&[
            ("[[route.rule]]\nto = \"direct\"\n", "matches nothing"),
            (
                "[[route.rule]]\ndomain = [\"a b\"]\nto = \"direct\"\n",
                "no domain name",
            ),
            (
                "[[route.rule]]\ndomain_regex = [\"(\"]\nto = \"direct\"\n",
                "domain_regex",
            ),
            (
                "[[route.rule]]\ndomain_regex = [\"it's\"]\nto = \"direct\"\n",
                "without quotes",
            ),
            (
                "[[route.rule]]\nip = [\"10.0.0.0/33\"]\nto = \"direct\"\n",
                "no address or network",
            ),
            (
                "[[route.rule]]\nport = [\"9-1\"]\nto = \"direct\"\n",
                "port: \"9-1\" is no port",
            ),
            (
                "[[route.rule]]\nnetwork = \"sctp\"\nto = \"direct\"\n",
                "none of tcp, udp",
            ),
            (
                "[[route.rule]]\nprocess = [\"a b\"]\nto = \"direct\"\n",
                "no program's name",
            ),
            (
                "[[route.rule]]\ngeosite = [\"c n\"]\nto = \"direct\"\n",
                "no list's code",
            ),
            (
                "[[route.rule]]\nport = [1]\nunless = { ip = [\"x\"] }\nto = \"direct\"\n",
                "route.rule 1: unless: ip",
            ),
            ("[[dns.rule]]\nto = \"isp\"\n", "matches nothing"),
            (
                "[[dns.rule]]\ntype = [\"bogus\"]\nto = \"isp\"\n",
                "no query type",
            ),
        ]);
    }

    #[test]
    fn settings_values_are_checked() {
        let secret = "orbyt-test-native-api-token-0123456789";
        let hosts = format!(
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = {secret:?}\nallowed_hosts = \
             [\"https://proxy.example\"]\n"
        );
        let listen = format!("[api]\nlisten = \"localhost:9527\"\nsecret = {secret:?}\n");
        assert_refused(&[
            (
                "[general]\nlog_level = \"loud\"\n",
                "general.log_level: \"loud\" is none of error, warn, info, debug, trace",
            ),
            ("[general]\ncheck_interval = \"0s\"\n", "at least 1s"),
            ("[general]\ncheck_url = \"x\"\n", "general.check_url"),
            (
                "[general]\nbootstrap_resolver = \"dns.example\"\n",
                "no address",
            ),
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
            ("[[node]]\nlink = \"not a link\"\n", "not a share link"),
            (
                "[[node]]\nname = \"it's\"\nlink = \"ss://a@b:1\"\n",
                "node 1: name",
            ),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"ftp://a.example/\"\n",
                "url",
            ),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"https://a.example/\"\ninterval = \"30s\"\n",
                "at least 60s",
            ),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"https://a.example/\"\nuser_agent = \"a\\nb\"\n",
                "printable",
            ),
            (&listen, "api.listen"),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"short\"\n",
                "api.secret",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"0123456789abcdef 0123\"\n",
                "api.secret",
            ),
            (&hosts, "api.allowed_hosts"),
            ("[geodata]\nvia = \"block\"\n", "lets nothing through"),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"udp://8.8.8.8\"\nvia = \"block\"\n",
                "dns.server \"x\": via: block lets nothing through",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"8.8.8.8\"\n",
                "dns.server \"x\": address: \"8.8.8.8\": one of udp",
            ),
            ("[dns]\nprefer = \"ipv5\"\n", "dns.prefer"),
        ]);
    }

    #[test]
    fn a_refused_secret_is_not_said() {
        for (text, secret) in [
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"pass word\"\n",
                "pass word",
            ),
            ("[[node]]\nlink = \"pass@word\"\n", "pass@word"),
        ] {
            let error = refused(text);
            assert!(!error.contains(secret), "{error}");
        }
    }

    #[test]
    fn dns_needs_a_server() {
        let error = testing::parse(&["[general]\n"]).unwrap_err().to_string();
        assert!(error.contains("no server"), "{error}");
    }

    #[test]
    fn values_are_normalized() {
        let model = testing::parse(&[
            r#"
            [[route.rule]]
            domain_suffix = [".Example.NET"]
            port = [443, "1000-2000", "8080"]
            geoip = ["CN"]
            to = "direct"
            "#,
            DNS,
        ])
        .unwrap();
        let rule = model.route.rules.first().unwrap();
        assert_eq!(rule.when.name.domain_suffix, ["example.net"]);
        assert_eq!(rule.when.geoip, ["cn"]);
        let ports: Vec<_> = rule
            .when
            .port
            .iter()
            .map(|ports| (ports.first, ports.last))
            .collect();
        assert_eq!(ports, [(443, 443), (1000, 2000), (8080, 8080)]);
    }
}
