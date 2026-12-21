//! Reading the model's files, merging them, and checking the merged model.

use std::{
    collections::HashSet,
    fs, io,
    net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr},
    path::{Path, PathBuf},
    time::Duration,
};

use regex::Regex;

use super::{
    Api, Dns, DnsAddress, DnsRule, DnsScheme, DnsTarget, Filter, General, Geodata, Group,
    IpVersion, LogLevel, Matcher, Model, Names, Network, OwnNode, Policy, Ports, Route, Rule,
    Server, Source, Subscription, Target, is_name,
    raw::{
        RawApi, RawDns, RawDnsRule, RawFilter, RawGeneral, RawGroup, RawMatcher, RawModel, RawNode,
        RawPorts, RawRoute, RawRule, RawServer, RawSubscription,
    },
};
use crate::{duration, http::Url, link::Link, uri::Uri};

/// A subscription's interval when the model sets none.
const DAILY: Duration = Duration::from_hours(24);
/// The shortest interval a subscription may have.
const SHORTEST_INTERVAL: Duration = Duration::from_mins(1);
/// The DNS port, which a resolver without one has.
const DNS_PORT: u16 = 53;
/// The shortest API token: 128 bits as hexadecimal is 32 characters, and the
/// backends warn below 16.
const SHORTEST_SECRET: usize = 16;
/// The query types a DNS rule may name.
const QUERY_TYPES: [&str; 12] = [
    "a", "aaaa", "any", "cname", "https", "mx", "ns", "ptr", "soa", "srv", "svcb", "txt",
];

/// Why the model cannot be used.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ModelError {
    /// The directory holds no file of a model.
    #[error("{} holds no model (*.toml)", .0.display())]
    Missing(PathBuf),
    /// The directory or a file of it cannot be read.
    #[error("cannot read {}", .path.display())]
    Read {
        path: PathBuf,
        #[source]
        source: io::Error,
    },
    /// A file is not TOML, or has a key the model does not know or a value
    /// of the wrong type.
    #[error("{} is no part of a model", .path.display())]
    Syntax {
        path: PathBuf,
        #[source]
        source: toml::de::Error,
    },
    /// Two files set one value.
    #[error("{key} is set again in {}", .path.display())]
    Conflict { key: String, path: PathBuf },
    /// The files are each a model, and merged they are not.
    #[error("the files merged are no model")]
    Merged(#[source] toml::de::Error),
    /// The model is TOML of the right shape, and says something no backend
    /// can do: the message names where.
    #[error("{0}")]
    Invalid(String),
}

/// The model in `directory`: its `*.toml` files, merged in name order and
/// checked.
///
/// # Errors
///
/// When the directory has no such file, it or one of them cannot be read,
/// or the model is not one.
pub(crate) fn load(directory: &Path) -> Result<Model, ModelError> {
    let read_error = |path: &Path| {
        let path = path.to_owned();
        move |source| ModelError::Read { path, source }
    };
    let mut paths = Vec::new();
    for entry in fs::read_dir(directory).map_err(read_error(directory))? {
        let path = entry.map_err(read_error(directory))?.path();
        let is_model = path
            .extension()
            .is_some_and(|extension| extension == "toml")
            && !path
                .file_name()
                .is_some_and(|name| name.as_encoded_bytes().starts_with(b"."))
            && path.is_file();
        if is_model {
            paths.push(path);
        }
    }
    if paths.is_empty() {
        return Err(ModelError::Missing(directory.to_owned()));
    }
    paths.sort();
    let files = paths
        .into_iter()
        .map(|path| {
            fs::read_to_string(&path)
                .map(|text| (path.clone(), text))
                .map_err(read_error(&path))
        })
        .collect::<Result<Vec<_>, _>>()?;
    parse(&files)
}

/// The model of `files`, each a path and its text, merged in their order.
///
/// # Errors
///
/// When a file is not a model, two set one value, or the merged model says
/// what no backend can do.
pub(crate) fn parse(files: &[(PathBuf, String)]) -> Result<Model, ModelError> {
    let mut merged = toml::Table::new();
    for (path, text) in files {
        let syntax = |source| ModelError::Syntax {
            path: path.clone(),
            source,
        };
        // Each file is a model of its own, which locates its errors.
        toml::from_str::<RawModel>(text).map_err(syntax)?;
        let table = text.parse::<toml::Table>().map_err(syntax)?;
        merge(&mut merged, table, "", path)?;
    }
    let raw: RawModel = toml::Value::Table(merged)
        .try_into()
        .map_err(ModelError::Merged)?;
    check(raw)
}

/// Merges `from` into `into`: tables key by key, arrays one after the
/// other; any other value `into` has already is a conflict.
fn merge(
    into: &mut toml::Table,
    from: toml::Table,
    prefix: &str,
    path: &Path,
) -> Result<(), ModelError> {
    for (key, value) in from {
        let name = if prefix.is_empty() {
            key.clone()
        } else {
            format!("{prefix}.{key}")
        };
        match (into.get_mut(&key), value) {
            (None, value) => {
                into.insert(key, value);
            }
            (Some(toml::Value::Table(table)), toml::Value::Table(more)) => {
                merge(table, more, &name, path)?;
            }
            (Some(toml::Value::Array(array)), toml::Value::Array(more)) => array.extend(more),
            (Some(_), _) => {
                return Err(ModelError::Conflict {
                    key: name,
                    path: path.to_owned(),
                });
            }
        }
    }
    Ok(())
}

/// A message of what is wrong where, as an error.
fn invalid(message: String) -> ModelError {
    ModelError::Invalid(message)
}

/// The merged model, checked whole.
fn check(raw: RawModel) -> Result<Model, ModelError> {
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
    let subscriptions = check_subscriptions(subscription)?;
    let nodes = node
        .into_iter()
        .enumerate()
        .map(|(index, node)| check_node(index, node))
        .collect::<Result<Vec<_>, _>>()?;
    let names = unique(group.iter().map(|group| group.name.as_str()), "group")?;
    let groups = group
        .into_iter()
        .map(|group| check_group(group, &names, &subscriptions))
        .collect::<Result<Vec<_>, _>>()?;
    check_cycles(&groups)?;
    let route = check_route(route, &names)?;
    let dns = check_dns(dns, &names)?;
    let api = api.map(check_api).transpose()?;
    let geodata = Geodata {
        via: match target(
            geodata.via.as_deref().unwrap_or("direct"),
            &names,
            "geodata.via",
        )? {
            Target::Block => {
                return Err(invalid("geodata.via: block downloads nothing".to_owned()));
            }
            via @ (Target::Direct | Target::Group(_)) => via,
        },
    };
    Ok(Model {
        general,
        subscriptions,
        nodes,
        groups,
        route,
        dns,
        api,
        geodata,
    })
}

/// The names, each a name and none twice.
fn unique<'a>(
    names: impl Iterator<Item = &'a str>,
    kind: &str,
) -> Result<HashSet<String>, ModelError> {
    let mut seen = HashSet::new();
    for name in names {
        if !is_name(name) {
            return Err(invalid(format!(
                "{kind} {name:?}: a name is a letter, then letters, digits, - and _, and none of \
                 direct, block, reject, own, final, fallback, default or must"
            )));
        }
        if !seen.insert(name.to_owned()) {
            return Err(invalid(format!("{kind} {name:?} is declared twice")));
        }
    }
    Ok(seen)
}

/// `text` as a target: `direct`, `block` or one of the groups.
fn target(text: &str, groups: &HashSet<String>, context: &str) -> Result<Target, ModelError> {
    match text {
        "direct" => Ok(Target::Direct),
        "block" => Ok(Target::Block),
        _ if groups.contains(text) => Ok(Target::Group(text.to_owned())),
        _ => Err(invalid(format!(
            "{context}: {text:?} is no group, direct or block"
        ))),
    }
}

fn check_general(raw: RawGeneral) -> Result<General, ModelError> {
    let log_level = match raw.log_level.as_deref().unwrap_or("info") {
        "error" => LogLevel::Error,
        "warn" => LogLevel::Warn,
        "info" => LogLevel::Info,
        "debug" => LogLevel::Debug,
        "trace" => LogLevel::Trace,
        other => {
            return Err(invalid(format!(
                "general.log_level: {other:?} is none of error, warn, info, debug or trace"
            )));
        }
    };
    let check_url = raw
        .check_url
        .map(|url| {
            Url::parse(&url)
                .map(|_| url)
                .map_err(|error| invalid(format!("general.check_url: {error}")))
        })
        .transpose()?;
    let check_interval = raw
        .check_interval
        .map(|text| match duration::parse(&text) {
            Ok(interval) if interval >= Duration::from_secs(1) => Ok(interval),
            Ok(_) => Err(invalid("general.check_interval: at least 1s".to_owned())),
            Err(error) => Err(invalid(format!("general.check_interval: {error}"))),
        })
        .transpose()?;
    let bootstrap_resolver = raw
        .bootstrap_resolver
        .map(|text| {
            resolver(&text).ok_or_else(|| {
                invalid(format!(
                    "general.bootstrap_resolver: {text:?} is no address, or address and port"
                ))
            })
        })
        .transpose()?;
    Ok(General {
        log_level,
        check_url,
        check_interval,
        bootstrap_resolver,
    })
}

/// A resolver's address: an IP address, with a port or not.
fn resolver(text: &str) -> Option<SocketAddr> {
    text.parse::<SocketAddr>().ok().or_else(|| {
        text.parse::<IpAddr>()
            .ok()
            .map(|ip| SocketAddr::new(ip, DNS_PORT))
    })
}

fn check_subscriptions(raw: Vec<RawSubscription>) -> Result<Vec<Subscription>, ModelError> {
    unique(
        raw.iter().map(|subscription| subscription.name.as_str()),
        "subscription",
    )?;
    raw.into_iter()
        .map(|subscription| {
            let RawSubscription {
                name,
                url,
                interval,
                user_agent,
            } = subscription;
            let context = format!("subscription {name:?}");
            Url::parse(&url).map_err(|error| invalid(format!("{context}: url: {error}")))?;
            let interval = match interval.as_deref().map(duration::parse) {
                None => DAILY,
                Some(Ok(interval)) if interval >= SHORTEST_INTERVAL => interval,
                Some(Ok(_)) => return Err(invalid(format!("{context}: interval: at least 1m"))),
                Some(Err(error)) => return Err(invalid(format!("{context}: interval: {error}"))),
            };
            if let Some(agent) = &user_agent
                && (agent.is_empty() || !agent.bytes().all(|byte| (b' '..=b'~').contains(&byte)))
            {
                return Err(invalid(format!(
                    "{context}: user_agent: printable ASCII, and not empty"
                )));
            }
            Ok(Subscription {
                name,
                url,
                interval,
                user_agent,
            })
        })
        .collect()
}

fn check_node(index: usize, raw: RawNode) -> Result<OwnNode, ModelError> {
    let RawNode { name, link } = raw;
    let context = format!("node {}", index + 1);
    if Link::parse(&link).is_none() {
        return Err(invalid(format!(
            "{context}: not a share link (scheme://…, on one line, without ' or \\)"
        )));
    }
    if let Some(name) = &name
        && !is_quotable(name)
    {
        return Err(invalid(format!(
            "{context}: name {name:?}: not empty, and without quotes, backslashes or control \
             characters"
        )));
    }
    Ok(OwnNode {
        name,
        link: link.trim().to_owned(),
    })
}

/// Whether `text` goes between a backend's quotes as it is: not blank, and
/// without quotes, backslashes or control characters.
pub(crate) fn is_quotable(text: &str) -> bool {
    !text.trim().is_empty()
        && !text
            .chars()
            .any(|character| character.is_control() || "'\"\\".contains(character))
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
    let context = format!("group {name:?}");
    let policy = match policy.as_deref().unwrap_or("selector") {
        "urltest" => Policy::UrlTest,
        "selector" => Policy::Selector,
        other => {
            return Err(invalid(format!(
                "{context}: policy {other:?} is neither urltest nor selector"
            )));
        }
    };
    let filters = nodes
        .into_iter()
        .map(|filter| check_filter(filter, subscriptions, &context))
        .collect::<Result<Vec<_>, _>>()?;
    let members = members
        .iter()
        .map(|member| match target(member, groups, &context)? {
            Target::Group(group) if group == name => Err(invalid(format!(
                "{context}: a group is no member of itself"
            ))),
            target @ (Target::Direct | Target::Block | Target::Group(_)) => Ok(target),
        })
        .collect::<Result<Vec<_>, _>>()?;
    if let Some(default) = &default {
        let names_member =
            matches!(default.as_str(), "direct" | "block") || groups.contains(default);
        if names_member && !members.iter().any(|member| member.to_string() == *default) {
            return Err(invalid(format!(
                "{context}: default {default:?} is none of its members"
            )));
        }
        if !is_quotable(default) {
            return Err(invalid(format!(
                "{context}: default {default:?} names no member"
            )));
        }
    }
    let fallback = fallback
        .map(|fallback| target(&fallback, groups, &format!("{context}: fallback")))
        .transpose()?;
    if fallback.as_ref().and_then(Target::group) == Some(&name) {
        return Err(invalid(format!(
            "{context}: a group is no fallback of itself"
        )));
    }
    if tolerance.is_some() && policy != Policy::UrlTest {
        return Err(invalid(format!("{context}: tolerance goes with urltest")));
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
    raw: RawFilter,
    subscriptions: &[Subscription],
    context: &str,
) -> Result<Filter, ModelError> {
    let from = raw
        .from
        .map(|names| {
            names
                .into_iter()
                .map(|name| {
                    if name == "own" {
                        Ok(Source::Own)
                    } else if subscriptions
                        .iter()
                        .any(|subscription| subscription.name == name)
                    {
                        Ok(Source::Subscription(name))
                    } else {
                        Err(invalid(format!(
                            "{context}: nodes from {name:?}: no subscription, nor own"
                        )))
                    }
                })
                .collect::<Result<Vec<_>, _>>()
        })
        .transpose()?;
    let expression = |pattern: Option<String>, key: &str| {
        pattern
            .map(|pattern| {
                Regex::new(&pattern)
                    .map_err(|error| invalid(format!("{context}: nodes {key}: {error}")))
            })
            .transpose()
    };
    Ok(Filter {
        from,
        name: expression(raw.name, "name")?,
        exclude: expression(raw.exclude, "exclude")?,
    })
}

/// Fails naming a cycle of groups through their members and fallbacks: a
/// backend would choose nothing along one.
fn check_cycles(groups: &[Group]) -> Result<(), ModelError> {
    /// The groups `group` leads to.
    fn next(group: &Group) -> impl Iterator<Item = &str> {
        group
            .members
            .iter()
            .chain(&group.fallback)
            .filter_map(Target::group)
    }
    /// Walks from `name`, along `path`, failing on a group already on it.
    fn walk<'a>(
        name: &'a str,
        groups: &'a [Group],
        path: &mut Vec<&'a str>,
        done: &mut HashSet<&'a str>,
    ) -> Result<(), ModelError> {
        if let Some(start) = path.iter().position(|&on| on == name) {
            let cycle = path.get(start..).unwrap_or_default().join(" → ");
            return Err(invalid(format!("groups {cycle} → {name} form a cycle")));
        }
        if !done.insert(name) {
            return Ok(());
        }
        path.push(name);
        if let Some(group) = groups.iter().find(|group| group.name == name) {
            for following in next(group) {
                walk(following, groups, path, done)?;
            }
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
    let rules = raw
        .rule
        .into_iter()
        .enumerate()
        .map(|(index, rule)| {
            let context = format!("route.rule {}", index + 1);
            let RawRule {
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
                unless,
                to,
            } = rule;
            let when = check_matcher(
                RawMatcher {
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
                },
                &context,
            )?;
            if when.is_empty() {
                return Err(invalid(format!(
                    "{context}: matches nothing; route.final takes the rest"
                )));
            }
            let unless = check_matcher(unless.unwrap_or_default(), &format!("{context}: unless"))?;
            Ok(Rule {
                when,
                unless,
                to: target(&to, groups, &context)?,
            })
        })
        .collect::<Result<Vec<_>, _>>()?;
    let last = target(
        raw.last.as_deref().unwrap_or("direct"),
        groups,
        "route.final",
    )?;
    Ok(Route { rules, last })
}

fn check_matcher(raw: RawMatcher, context: &str) -> Result<Matcher, ModelError> {
    let network = raw
        .network
        .map(|network| match network.as_str() {
            "tcp" => Ok(Network::Tcp),
            "udp" => Ok(Network::Udp),
            other => Err(invalid(format!(
                "{context}: network {other:?} is neither tcp nor udp"
            ))),
        })
        .transpose()?;
    Ok(Matcher {
        name: check_names(
            Names {
                domain: raw.domain,
                domain_suffix: raw.domain_suffix,
                domain_keyword: raw.domain_keyword,
                domain_regex: raw.domain_regex,
                geosite: raw.geosite,
            },
            context,
        )?,
        ip: check_addresses(raw.ip, &format!("{context}: ip"))?,
        geoip: check_codes(raw.geoip, &format!("{context}: geoip"))?,
        port: check_ports(raw.port, &format!("{context}: port"))?,
        source_ip: check_addresses(raw.source_ip, &format!("{context}: source_ip"))?,
        source_port: check_ports(raw.source_port, &format!("{context}: source_port"))?,
        network,
        process: raw
            .process
            .into_iter()
            .map(|process| {
                let valid = !process.is_empty()
                    && process.chars().all(|character| {
                        character.is_ascii_alphanumeric() || "._+-".contains(character)
                    });
                if valid {
                    Ok(process)
                } else {
                    Err(invalid(format!(
                        "{context}: process {process:?} is no program's name"
                    )))
                }
            })
            .collect::<Result<_, _>>()?,
    })
}

fn check_names(raw: Names, context: &str) -> Result<Names, ModelError> {
    let domains = |values: Vec<String>, key: &str| {
        values
            .into_iter()
            .map(|value| {
                let value = value.to_ascii_lowercase();
                let value = if key == "domain_suffix" {
                    value.trim_start_matches('.').to_owned()
                } else {
                    value
                };
                let valid = !value.is_empty()
                    && value.chars().all(|character| {
                        character.is_ascii_alphanumeric() || "._-".contains(character)
                    });
                if valid {
                    Ok(value)
                } else {
                    Err(invalid(format!(
                        "{context}: {key} {value:?} is no domain name"
                    )))
                }
            })
            .collect::<Result<Vec<_>, _>>()
    };
    let regexes = raw
        .domain_regex
        .into_iter()
        .map(|pattern| match Regex::new(&pattern) {
            Ok(_) if is_quotable(&pattern) => Ok(pattern),
            Ok(_) => Err(invalid(format!(
                "{context}: domain_regex {pattern:?}: without quotes, backslashes or control \
                 characters; use a class such as [.] for a literal dot"
            ))),
            Err(error) => Err(invalid(format!("{context}: domain_regex: {error}"))),
        })
        .collect::<Result<Vec<_>, _>>()?;
    Ok(Names {
        domain: domains(raw.domain, "domain")?,
        domain_suffix: domains(raw.domain_suffix, "domain_suffix")?,
        domain_keyword: domains(raw.domain_keyword, "domain_keyword")?,
        domain_regex: regexes,
        geosite: check_codes(raw.geosite, &format!("{context}: geosite"))?,
    })
}

/// Codes of geosite and geoip lists, such as `cn`, `google@cn` or
/// `geolocation-!cn`.
fn check_codes(values: Vec<String>, context: &str) -> Result<Vec<String>, ModelError> {
    values
        .into_iter()
        .map(|value| {
            let value = value.to_ascii_lowercase();
            let valid = !value.is_empty()
                && value.chars().all(|character| {
                    character.is_ascii_alphanumeric() || "!@._-".contains(character)
                });
            if valid {
                Ok(value)
            } else {
                Err(invalid(format!("{context}: {value:?} is no list's code")))
            }
        })
        .collect()
}

/// Addresses and networks, such as `203.0.113.1` or `2001:db8::/32`.
fn check_addresses(values: Vec<String>, context: &str) -> Result<Vec<String>, ModelError> {
    values
        .into_iter()
        .map(|value| {
            let (address, length) = value
                .split_once('/')
                .map_or((value.as_str(), None), |(address, length)| {
                    (address, Some(length))
                });
            let valid = address.parse::<IpAddr>().is_ok_and(|address| {
                let most = if address.is_ipv4() { 32 } else { 128 };
                length.is_none_or(|length| length.parse::<u8>().is_ok_and(|length| length <= most))
            });
            if valid {
                Ok(value)
            } else {
                Err(invalid(format!(
                    "{context}: {value:?} is no address or network"
                )))
            }
        })
        .collect()
}

fn check_ports(values: Vec<RawPorts>, context: &str) -> Result<Vec<Ports>, ModelError> {
    values
        .into_iter()
        .map(|value| {
            let ports = match &value {
                RawPorts::One(port) => Some(Ports {
                    first: *port,
                    last: *port,
                }),
                RawPorts::Range(text) => {
                    let (first, last) = text.split_once('-').unwrap_or((text, text));
                    first
                        .trim()
                        .parse()
                        .ok()
                        .zip(last.trim().parse().ok())
                        .map(|(first, last)| Ports { first, last })
                }
            };
            ports
                .filter(|ports| ports.first <= ports.last)
                .ok_or_else(|| invalid(format!("{context}: {value:?} is no port or range of them")))
        })
        .collect()
}

fn check_dns(raw: RawDns, groups: &HashSet<String>) -> Result<Dns, ModelError> {
    let RawDns {
        prefer,
        last,
        server,
        rule,
    } = raw;
    let names = unique(
        server.iter().map(|server| server.name.as_str()),
        "dns.server",
    )?;
    let servers = server
        .into_iter()
        .map(|server| {
            let RawServer { name, address, via } = server;
            let context = format!("dns.server {name:?}");
            let address = dns_address(&address)
                .map_err(|reason| invalid(format!("{context}: address {address:?}: {reason}")))?;
            let via = match target(
                via.as_deref().unwrap_or("direct"),
                groups,
                &format!("{context}: via"),
            )? {
                Target::Block => {
                    return Err(invalid(format!("{context}: via block sends no query")));
                }
                via @ (Target::Direct | Target::Group(_)) => via,
            };
            Ok(Server { name, address, via })
        })
        .collect::<Result<Vec<_>, _>>()?;
    let prefer = prefer
        .map(|prefer| match prefer.as_str() {
            "ipv4" => Ok(IpVersion::V4),
            "ipv6" => Ok(IpVersion::V6),
            other => Err(invalid(format!(
                "dns.prefer: {other:?} is neither ipv4 nor ipv6"
            ))),
        })
        .transpose()?;
    let rules = rule
        .into_iter()
        .enumerate()
        .map(|(index, rule)| check_dns_rule(index, rule, &names))
        .collect::<Result<Vec<_>, _>>()?;
    let last = match last {
        Some(last) => dns_server(&last, &names, "dns.final")?,
        None => servers
            .first()
            .map(|server| server.name.clone())
            .ok_or_else(|| invalid("dns: no server; add a [[dns.server]]".to_owned()))?,
    };
    Ok(Dns {
        prefer,
        servers,
        rules,
        last,
    })
}

/// A DNS server's address, parsed whole (sing-box-backend D7); the error
/// says what is wrong with it.
fn dns_address(text: &str) -> Result<DnsAddress, String> {
    let schemes = || {
        DnsScheme::ALL
            .iter()
            .map(|scheme| scheme.as_str())
            .collect::<Vec<_>>()
            .join(", ")
    };
    let uri = Uri::parse(text)
        .filter(|_| !text.contains(['#', '@']) && is_quotable(text))
        .filter(|_| !text.contains(char::is_whitespace))
        .ok_or_else(|| format!("one of {} followed by :// and a host", schemes()))?;
    let scheme = DnsScheme::ALL
        .into_iter()
        .find(|scheme| scheme.as_str() == uri.scheme())
        .ok_or_else(|| format!("the scheme is none of {}", schemes()))?;
    let host = uri.host();
    let valid_host = if host.contains(':') {
        host.parse::<Ipv6Addr>().is_ok() && text.contains('[')
    } else {
        host.parse::<Ipv4Addr>().is_ok() || is_host_name(host)
    };
    if !valid_host {
        return Err(format!(
            "{host:?} is no address or name (an IPv6 address goes in brackets)"
        ));
    }
    let port = uri
        .port_text()
        .map(|port| {
            port.parse::<u16>()
                .ok()
                .filter(|&port| port != 0)
                .ok_or_else(|| format!("{port:?} is no port"))
        })
        .transpose()?;
    let path = match uri.path() {
        "" => None,
        path if scheme.is_http() => Some(path.to_owned()),
        _ => return Err("a path goes with https and h3".to_owned()),
    };
    let mut tls_server_name = None;
    for (name, value) in uri.pairs() {
        match name {
            "tls_server_name" if scheme.is_tls() && is_host_name(value) => {
                tls_server_name = Some(value.to_owned());
            }
            "tls_server_name" if scheme.is_tls() => {
                return Err(format!("tls_server_name {value:?} is no name"));
            }
            "tls_server_name" => {
                return Err("tls_server_name goes with tls, https, h3 and quic".to_owned());
            }
            other => return Err(format!("{other:?} is no setting of a DNS server")),
        }
    }
    Ok(DnsAddress {
        scheme,
        host: host.to_owned(),
        port,
        path,
        tls_server_name,
    })
}

/// Whether `text` is a host name: dot-separated labels of letters, digits,
/// `-` and `_`.
fn is_host_name(text: &str) -> bool {
    text.len() <= 253
        && text.split('.').all(|label| {
            (1..=63).contains(&label.len())
                && label
                    .chars()
                    .all(|character| character.is_ascii_alphanumeric() || "-_".contains(character))
        })
}

/// Whether `text` is a Host as a browser sends one, and as honk takes one in
/// `allowed_hosts`: a name of letters, digits and inner hyphens, an IPv4
/// address or an IPv6 address in brackets, and then a port or none.
fn is_authority(text: &str) -> bool {
    let (host, port) = match text.rsplit_once(':') {
        Some((host, port)) if !host.contains(':') || host.ends_with(']') => (host, Some(port)),
        _ => (text, None),
    };
    let valid_host = match host
        .strip_prefix('[')
        .and_then(|host| host.strip_suffix(']'))
    {
        Some(address) => address.parse::<Ipv6Addr>().is_ok(),
        None => {
            host.parse::<Ipv4Addr>().is_ok()
                || (host.len() <= 253
                    && host.split('.').all(|label| {
                        (1..=63).contains(&label.len())
                            && !label.starts_with('-')
                            && !label.ends_with('-')
                            && label
                                .bytes()
                                .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
                    }))
        }
    };
    valid_host
        && port.is_none_or(|port| {
            port.bytes().all(|byte| byte.is_ascii_digit())
                && port.parse::<u16>().is_ok_and(|port| port != 0)
        })
}

fn check_api(raw: RawApi) -> Result<Api, ModelError> {
    let RawApi {
        listen,
        secret,
        ui,
        allowed_hosts,
    } = raw;
    let listen = listen
        .parse()
        .map_err(|_| invalid(format!("api.listen: {listen:?} is no address and port")))?;
    if secret.len() < SHORTEST_SECRET
        || !secret
            .bytes()
            .all(|byte| byte.is_ascii_graphic() && !b"'\"\\".contains(&byte))
    {
        return Err(invalid(format!(
            "api.secret: at least {SHORTEST_SECRET} printable characters, without blanks, quotes \
             or backslashes"
        )));
    }
    if let Some(host) = allowed_hosts.iter().find(|host| !is_authority(host)) {
        return Err(invalid(format!(
            "api.allowed_hosts: {host:?} is no name or address, with a port or without"
        )));
    }
    Ok(Api {
        listen,
        secret,
        ui,
        allowed_hosts,
    })
}

/// `text` as one of the DNS servers, by name.
fn dns_server(text: &str, servers: &HashSet<String>, context: &str) -> Result<String, ModelError> {
    if servers.contains(text) {
        Ok(text.to_owned())
    } else {
        Err(invalid(format!("{context}: {text:?} is no DNS server")))
    }
}

fn check_dns_rule(
    index: usize,
    rule: RawDnsRule,
    servers: &HashSet<String>,
) -> Result<DnsRule, ModelError> {
    let context = format!("dns.rule {}", index + 1);
    let RawDnsRule {
        domain,
        domain_suffix,
        domain_keyword,
        domain_regex,
        geosite,
        types,
        to,
    } = rule;
    let name = check_names(
        Names {
            domain,
            domain_suffix,
            domain_keyword,
            domain_regex,
            geosite,
        },
        &context,
    )?;
    let types = types
        .into_iter()
        .map(|kind| {
            let kind = kind.to_ascii_lowercase();
            if QUERY_TYPES.contains(&kind.as_str()) {
                Ok(kind)
            } else {
                Err(invalid(format!(
                    "{context}: type {kind:?} is none of {}",
                    QUERY_TYPES.join(", ")
                )))
            }
        })
        .collect::<Result<Vec<_>, _>>()?;
    if name.is_empty() && types.is_empty() {
        return Err(invalid(format!(
            "{context}: matches nothing; dns.final takes the rest"
        )));
    }
    let to = if to == "reject" {
        DnsTarget::Reject
    } else {
        DnsTarget::Server(dns_server(&to, servers, &context)?)
    };
    Ok(DnsRule { name, types, to })
}

#[cfg(test)]
mod tests {
    use super::*;

    const DNS: &str = r#"
        [[dns.server]]
        name = "isp"
        address = "udp://203.0.113.53:53"
    "#;

    fn files(texts: &[&str]) -> Vec<(PathBuf, String)> {
        texts
            .iter()
            .enumerate()
            .map(|(index, text)| (PathBuf::from(format!("{index}.toml")), (*text).to_owned()))
            .collect()
    }

    fn refused(text: &str) -> String {
        match parse(&files(&[text, DNS])) {
            Ok(model) => panic!("{text:?} was taken: {model:?}"),
            Err(error) => error.to_string(),
        }
    }

    #[test]
    fn files_merge_in_order() {
        let model = parse(&files(&[
            r#"
            [general]
            log_level = "debug"

            [[group]]
            name = "proxy"

            [[subscription]]
            name = "a"
            url = "https://a.example/s"
            "#,
            r#"
            [[subscription]]
            name = "b"
            url = "https://b.example/s"
            interval = "6h"

            [[node]]
            link = "socks5://198.51.100.53:1080"

            [api]
            listen = "127.0.0.1:9527"
            secret = "orbyt-test-native-api-token-0123456789"
            "#,
            DNS,
        ]))
        .unwrap();
        assert_eq!(model.general.log_level, LogLevel::Debug);
        let subscriptions: Vec<_> = model
            .subscriptions
            .iter()
            .map(|subscription| (subscription.name.as_str(), subscription.interval))
            .collect();
        assert_eq!(
            subscriptions,
            [("a", DAILY), ("b", Duration::from_hours(6))]
        );
        assert_eq!(model.nodes.len(), 1);
        assert!(model.api.is_some());
        assert_eq!(model.dns.last, "isp");
        assert_eq!(model.route.last, Target::Direct);
    }

    #[test]
    fn value_set_twice_is_a_conflict() {
        let error = parse(&files(&[
            "[general]\nlog_level = \"debug\"\n",
            "[general]\nlog_level = \"info\"\n",
        ]))
        .unwrap_err();
        assert!(
            matches!(&error, ModelError::Conflict { key, path } if key == "general.log_level" && path == Path::new("1.toml")),
            "{error:?}"
        );
    }

    #[test]
    fn unknown_keys_are_refused_with_their_file() {
        // The firmware's settings, and the API's password login, are keys no
        // model has.
        for text in [
            "[general]\nlan_interface = \"br-lan\"\n",
            "[general]\ndata_dir = \"/etc\"\n",
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\npassword_auth = true\n",
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\nconfig_write = true\n",
            "[[route.rule]]\ndomain = [\"a.example\"]\nto = \"direct\"\nmust = true\n",
            "routing { fallback: direct }\n",
        ] {
            let error = parse(&files(&[DNS, text])).unwrap_err();
            assert!(
                matches!(&error, ModelError::Syntax { path, .. } if path == Path::new("1.toml")),
                "{text:?}: {error:?}"
            );
        }
    }

    #[test]
    fn names_are_checked() {
        assert!(refused("[[group]]\nname = \"direct\"\n").contains("a name is a letter"));
        assert!(refused("[[group]]\nname = \"Final\"\n").contains("a name is a letter"));
        assert!(refused("[[group]]\nname = \"a b\"\n").contains("a name is a letter"));
        assert!(
            refused("[[group]]\nname = \"a\"\n[[group]]\nname = \"a\"\n")
                .contains("declared twice")
        );
        assert!(
            refused("[[subscription]]\nname = \"own\"\nurl = \"https://a.example/\"\n")
                .contains("a name is a letter")
        );
    }

    #[test]
    fn targets_must_exist() {
        assert!(
            refused("[route]\nfinal = \"proxy\"\n").contains("route.final: \"proxy\" is no group")
        );
        assert!(
            refused("[[route.rule]]\ngeoip = [\"cn\"]\nto = \"nowhere\"\n")
                .contains("route.rule 1")
        );
        assert!(refused("[geodata]\nvia = \"auto\"\n").contains("geodata.via"));
        assert!(refused("[[group]]\nname = \"g\"\nmembers = [\"h\"]\n").contains("group \"g\""));
        assert!(
            refused("[[group]]\nname = \"g\"\nmembers = [\"direct\"]\ndefault = \"block\"\n")
                .contains("none of its members")
        );
        assert!(
            refused("[[group]]\nname = \"g\"\nnodes = [{ from = [\"x\"] }]\n")
                .contains("no subscription, nor own")
        );
        assert!(
            refused("[[dns.rule]]\ngeosite = [\"cn\"]\nto = \"nowhere\"\n")
                .contains("no DNS server")
        );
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
        assert_eq!(error, "groups a → b → c → a form a cycle");
        assert!(refused("[[group]]\nname = \"a\"\nmembers = [\"a\"]\n").contains("itself"));
        assert!(refused("[[group]]\nname = \"a\"\nfallback = \"a\"\n").contains("itself"));
    }

    #[test]
    fn values_are_checked() {
        let cases = [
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
                "no port",
            ),
            (
                "[[route.rule]]\nnetwork = \"sctp\"\nto = \"direct\"\n",
                "neither tcp nor udp",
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
                "[[group]]\nname = \"g\"\nnodes = [{ name = \"(\" }]\n",
                "nodes name",
            ),
            (
                "[[group]]\nname = \"g\"\npolicy = \"fastest\"\n",
                "neither urltest nor selector",
            ),
            (
                "[[group]]\nname = \"g\"\ntolerance = 50\n",
                "tolerance goes with urltest",
            ),
            ("[[node]]\nlink = \"not a link\"\n", "not a share link"),
            ("[[node]]\nname = \"it's\"\nlink = \"ss://a@b:1\"\n", "name"),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"ftp://a.example/\"\n",
                "url",
            ),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"https://a.example/\"\ninterval = \"30s\"\n",
                "at least 1m",
            ),
            (
                "[[subscription]]\nname = \"a\"\nurl = \"https://a.example/\"\nuser_agent = \"a\\nb\"\n",
                "printable",
            ),
            ("[general]\nlog_level = \"loud\"\n", "general.log_level"),
            ("[general]\ncheck_interval = \"0s\"\n", "at least 1s"),
            (
                "[general]\nbootstrap_resolver = \"dns.example\"\n",
                "no address",
            ),
            (
                "[api]\nlisten = \"localhost:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\n",
                "api.listen",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"short\"\n",
                "api.secret",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"0123456789abcdef 0123\"\n",
                "api.secret",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\nallowed_hosts = [\"https://proxy.example\"]\n",
                "api.allowed_hosts",
            ),
            ("[geodata]\nvia = \"block\"\n", "downloads nothing"),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"udp://8.8.8.8\"\nvia = \"block\"\n",
                "via block",
            ),
            ("[[dns.rule]]\ntype = [\"bogus\"]\nto = \"isp\"\n", "type"),
            ("[[dns.rule]]\nto = \"isp\"\n", "matches nothing"),
            ("[dns]\nprefer = \"ipv5\"\n", "dns.prefer"),
        ];
        for (text, said) in cases {
            let error = refused(text);
            assert!(error.contains(said), "{text:?}: {error}");
        }
    }

    #[test]
    fn allowed_hosts_are_hosts_as_a_browser_sends_them() {
        let hosts = [
            "proxy.example",
            "proxy.example:8443",
            "localhost",
            "192.0.2.1",
            "192.0.2.1:9527",
            "[2001:db8::1]",
            "[2001:db8::1]:443",
        ];
        for host in hosts {
            assert!(is_authority(host), "{host}");
        }
        let others = [
            "",
            "https://proxy.example",
            "proxy.example/ui",
            "proxy_x.example",
            "-proxy.example",
            "proxy-.example",
            "proxy..example",
            "proxy.example:",
            "proxy.example:0",
            "proxy.example:+443",
            "proxy.example:65536",
            "2001:db8::1",
            "[2001:db8::1",
            "[proxy.example]",
        ];
        for host in others {
            assert!(!is_authority(host), "{host}");
        }
    }

    #[test]
    fn dns_addresses_are_checked() {
        let cases = [
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"8.8.8.8\"\n",
                "followed by ://",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"doh://8.8.8.8\"\n",
                "the scheme is none of udp, tcp, tcp+udp, tls, https, h3, quic",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"udp://2001:db8::1\"\n",
                "in brackets",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"tls://8.8.8.8:0\"\n",
                "no port",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"tls://8.8.8.8/dns-query\"\n",
                "a path goes with https and h3",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"udp://8.8.8.8?tls_server_name=dns.google\"\n",
                "tls_server_name goes with",
            ),
            (
                "[[dns.server]]\nname = \"x\"\naddress = \"https://8.8.8.8/q?ecs=1\"\n",
                "\"ecs\" is no setting",
            ),
        ];
        for (text, said) in cases {
            let error = refused(text);
            assert!(error.contains(said), "{text:?}: {error}");
        }
    }

    #[test]
    fn dns_needs_a_server() {
        let error = parse(&files(&["[general]\n"])).unwrap_err().to_string();
        assert!(error.contains("no server"), "{error}");
    }

    #[test]
    fn values_are_normalized() {
        let model = parse(&files(&[
            r#"
            [[route.rule]]
            domain_suffix = [".Example.NET"]
            port = [443, "1000-2000", "8080"]
            geoip = ["CN"]
            to = "direct"
            "#,
            DNS,
        ]))
        .unwrap();
        let rule = model.route.rules.first().unwrap();
        assert_eq!(rule.when.name.domain_suffix, ["example.net"]);
        assert_eq!(rule.when.geoip, ["cn"]);
        assert_eq!(
            rule.when.port,
            [
                Ports {
                    first: 443,
                    last: 443
                },
                Ports {
                    first: 1000,
                    last: 2000
                },
                Ports {
                    first: 8080,
                    last: 8080
                },
            ]
        );
    }

    #[test]
    fn a_directory_s_toml_files_are_the_model() {
        let directory =
            std::env::temp_dir().join(format!("orbyt-proxy-model-{}", std::process::id()));
        let _ = fs::remove_dir_all(&directory);
        assert!(matches!(
            load(&directory).unwrap_err(),
            ModelError::Read { .. }
        ));
        fs::create_dir_all(&directory).unwrap();
        fs::write(directory.join("notes.txt"), "not a model").unwrap();
        fs::write(directory.join(".hidden.toml"), "not = [a model").unwrap();
        assert!(matches!(
            load(&directory).unwrap_err(),
            ModelError::Missing(path) if path == directory
        ));
        fs::write(directory.join("20-dns.toml"), DNS).unwrap();
        fs::write(
            directory.join("10-general.toml"),
            "[general]\nlog_level = \"warn\"\n",
        )
        .unwrap();
        let model = load(&directory).unwrap();
        assert_eq!(model.general.log_level, LogLevel::Warn);
        fs::remove_dir_all(directory).unwrap();
    }
}
