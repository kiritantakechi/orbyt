//! Backend-independent proxy model loaded and merged from a directory of TOML files.
//!
//! Every non-hidden `*.toml` file in the directory is parsed in lexicographic
//! name order and merged: tables key by key, named subscriptions/groups/DNS
//! servers by name, and unnamed node/rule lists sequentially, rejecting any
//! duplicate scalar assignment. The merged model is then validated as a whole
//! so every accepted model renders cleanly for either backend.

mod check;
mod dns_address;
mod files;
mod load;
mod merge;
mod raw;

use std::{fmt, net::SocketAddr, time::Duration};

use regex::Regex;

#[cfg(test)]
pub(crate) use self::load::parse;
pub(crate) use self::{
    dns_address::{DnsAddress, DnsScheme},
    load::{ModelError, load},
};
use crate::{http::Url, text, word::Word};

/// The model, checked.
#[derive(Debug)]
pub(crate) struct Model {
    pub(crate) general: General,
    pub(crate) subscriptions: Vec<Subscription>,
    pub(crate) nodes: Vec<OwnNode>,
    pub(crate) groups: Vec<Group>,
    pub(crate) route: Route,
    pub(crate) dns: Dns,
    pub(crate) api: Option<Api>,
    pub(crate) geodata: Geodata,
}

/// The backend's own settings, which the model may leave to it.
#[derive(Debug)]
pub(crate) struct General {
    pub(crate) log_level: LogLevel,
    /// The URL a group's health check asks through each node.
    pub(crate) check_url: Option<String>,
    /// How often the health check runs.
    pub(crate) check_interval: Option<Duration>,
    /// Direct DNS resolver used by the backend for node domains and by
    /// `orbyt-proxy` for subscription downloads.
    pub(crate) bootstrap_resolver: Option<SocketAddr>,
}

/// How much the backend logs. Closed: the levels both backends have.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum LogLevel {
    Error,
    Warn,
    Info,
    Debug,
    Trace,
}

/// A subscription: a URL whose body lists share links.
#[derive(Debug)]
pub(crate) struct Subscription {
    pub(crate) name: String,
    pub(crate) url: Url,
    /// How long a fetched copy stays fresh.
    pub(crate) interval: Duration,
    pub(crate) user_agent: Option<String>,
}

/// A node of the router's own, by its share link.
#[derive(Debug)]
pub(crate) struct OwnNode {
    pub(crate) name: Option<String>,
    pub(crate) link: String,
}

/// A group: the members a policy chooses among.
#[derive(Debug)]
pub(crate) struct Group {
    pub(crate) name: String,
    pub(crate) policy: Policy,
    /// Which nodes are members: those any filter selects.
    pub(crate) filters: Vec<Filter>,
    /// Upstream route for dialing this group's nodes: `direct` from the router,
    /// or chained through whatever another group selects.
    pub(crate) via: Target,
    /// The other members: groups, `direct` and `block`.
    pub(crate) members: Vec<Target>,
    /// A selector's member before anyone chooses: a member's name.
    pub(crate) default: Option<String>,
    /// What the group stands for when it has no member to choose.
    pub(crate) fallback: Option<Target>,
    /// How much faster another member must be before urltest moves to it.
    pub(crate) tolerance: Option<u16>,
}

/// How a group chooses. Closed: the policies both backends have.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Policy {
    /// The member with the lowest latency, by the health check.
    UrlTest,
    /// The member chosen in the backend's interface, else the default.
    Selector,
}

/// Nodes a group takes: from the sources named (all when none is), by name.
#[derive(Debug)]
pub(crate) struct Filter {
    /// The subscriptions, or `own`, whose nodes the filter looks at.
    pub(crate) from: Option<Vec<Source>>,
    /// Takes only the nodes whose name matches.
    pub(crate) name: Option<Regex>,
    /// Leaves out the nodes whose name matches.
    pub(crate) exclude: Option<Regex>,
}

/// Where a node comes from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum Source {
    /// The model's own nodes.
    Own,
    /// A subscription, by name.
    Subscription(String),
}

/// Where traffic goes: a group, or one of the two outbounds every backend
/// has.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub(crate) enum Target {
    Direct,
    Block,
    Group(String),
}

/// The routing rules, matched in order, and where the rest goes.
#[derive(Debug)]
pub(crate) struct Route {
    pub(crate) rules: Vec<Rule>,
    pub(crate) last: Target,
}

/// A rule: traffic that `when` matches goes `to`, unless a category of
/// `unless` matches it, any one of them.
#[derive(Debug)]
pub(crate) struct Rule {
    pub(crate) when: Matcher,
    pub(crate) unless: Matcher,
    pub(crate) to: Target,
}

/// Traffic by its destination, source, protocol and process, each of them a
/// category, which matches when any of its values does: the destination's
/// name is one (`domain` … `geosite`), its address another (`ip`, `geoip`).
/// A rule's `when` matches when every category it sets does.
#[derive(Debug, Default)]
pub(crate) struct Matcher {
    pub(crate) name: Names,
    pub(crate) ip: Vec<String>,
    pub(crate) geoip: Vec<String>,
    pub(crate) port: Vec<Ports>,
    pub(crate) source_ip: Vec<String>,
    pub(crate) source_port: Vec<Ports>,
    pub(crate) network: Option<Network>,
    pub(crate) process: Vec<String>,
}

/// Destination names, every kind of them one category.
#[derive(Debug, Default)]
pub(crate) struct Names {
    /// The name itself.
    pub(crate) domain: Vec<String>,
    /// The name or a name below it.
    pub(crate) domain_suffix: Vec<String>,
    /// A name with this in it.
    pub(crate) domain_keyword: Vec<String>,
    /// A name the expression matches.
    pub(crate) domain_regex: Vec<String>,
    /// A name of a geosite list.
    pub(crate) geosite: Vec<String>,
}

/// A port, or an inclusive range of them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Ports {
    pub(crate) first: u16,
    pub(crate) last: u16,
}

/// The transport protocol. Closed: the two a rule can tell apart.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Network {
    Tcp,
    Udp,
}

/// DNS: the servers, the rules that choose among them, and the last one.
#[derive(Debug)]
pub(crate) struct Dns {
    pub(crate) prefer: Option<IpVersion>,
    pub(crate) servers: Vec<Server>,
    pub(crate) rules: Vec<DnsRule>,
    pub(crate) last: String,
}

/// An address family. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum IpVersion {
    V4,
    V6,
}

/// A DNS server, and the way the queries to it go.
#[derive(Debug)]
pub(crate) struct Server {
    pub(crate) name: String,
    pub(crate) address: DnsAddress,
    pub(crate) via: Target,
}

/// A DNS rule: queries for the names, of the types, go `to`.
#[derive(Debug)]
pub(crate) struct DnsRule {
    pub(crate) name: Names,
    pub(crate) types: Vec<String>,
    pub(crate) to: DnsTarget,
}

/// Where a query goes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) enum DnsTarget {
    Server(String),
    /// Answered with a refusal.
    Reject,
}

/// The backend's API and web interface, with a token alone.
#[derive(Debug)]
pub(crate) struct Api {
    pub(crate) listen: SocketAddr,
    pub(crate) secret: String,
    pub(crate) ui: bool,
    /// The names a TLS proxy, such as a tunnel's public hostname, serves the
    /// API under: the backend takes each as a request's Host, and calls from
    /// a page at its `https://` origin.
    pub(crate) allowed_hosts: Vec<String>,
}

/// Where the backend's geodata downloads go.
#[derive(Debug)]
pub(crate) struct Geodata {
    pub(crate) via: Target,
}

impl Api {
    /// The origin of a page served under each allowed host, through the TLS
    /// proxy that serves it.
    pub(crate) fn proxied_origins(&self) -> impl Iterator<Item = String> {
        self.allowed_hosts
            .iter()
            .map(|host| format!("https://{host}"))
    }
}

impl Target {
    /// The group the target names, if it names one.
    pub(crate) fn group(&self) -> Option<&str> {
        match self {
            Self::Group(name) => Some(name),
            Self::Direct | Self::Block => None,
        }
    }
}

impl fmt::Display for Target {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::Direct => "direct",
            Self::Block => "block",
            Self::Group(name) => name,
        })
    }
}

impl Ports {
    /// `text` as a port, or as a range, `first-last`.
    pub(crate) fn parse(text: &str) -> Option<Self> {
        let (first, last) = text.split_once('-').unwrap_or((text, text));
        text::parse_port(first.trim())
            .zip(text::parse_port(last.trim()))
            .map(|(first, last)| Self { first, last })
            .filter(|ports| ports.first <= ports.last)
    }

    /// `text` as one or more of them, comma-separated.
    pub(crate) fn parse_list(text: &str) -> Option<Vec<Self>> {
        text.split(',').map(Self::parse).collect()
    }
}

impl fmt::Display for Ports {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.first == self.last {
            write!(formatter, "{}", self.first)
        } else {
            write!(formatter, "{}-{}", self.first, self.last)
        }
    }
}

impl Rule {
    /// Whether the rule needs the destination's name, which a backend sniffs.
    pub(crate) fn needs_name(&self) -> bool {
        !(self.when.name.is_empty() && self.unless.name.is_empty())
    }
}

impl Matcher {
    /// Whether no category is set.
    pub(crate) fn is_empty(&self) -> bool {
        self.name.is_empty()
            && self.ip.is_empty()
            && self.geoip.is_empty()
            && self.port.is_empty()
            && self.source_ip.is_empty()
            && self.source_port.is_empty()
            && self.network.is_none()
            && self.process.is_empty()
    }
}

impl Names {
    /// Whether no name of any kind is set.
    pub(crate) fn is_empty(&self) -> bool {
        self.domain.is_empty()
            && self.domain_suffix.is_empty()
            && self.domain_keyword.is_empty()
            && self.domain_regex.is_empty()
            && self.geosite.is_empty()
    }
}

impl Group {
    /// Whether the group takes a node of `source` called `name`.
    pub(crate) fn takes(&self, source: &Source, name: &str) -> bool {
        self.filters.iter().any(|filter| filter.takes(source, name))
    }

    /// The names of the groups that may be chosen in it: those of its members
    /// and its fallback.
    pub(crate) fn inside(&self) -> impl Iterator<Item = &str> {
        let targets = self.members.iter().chain(&self.fallback);
        targets.filter_map(Target::group)
    }

    /// The one of `groups` called `name`.
    pub(crate) fn find<'a>(groups: &'a [Self], name: &str) -> Option<&'a Self> {
        groups.iter().find(|group| group.name == name)
    }
}

impl Filter {
    /// Whether the filter takes a node of `source` called `name`.
    fn takes(&self, source: &Source, name: &str) -> bool {
        self.from.as_ref().is_none_or(|from| from.contains(source))
            && self.name.as_ref().is_none_or(|regex| regex.is_match(name))
            && !self
                .exclude
                .as_ref()
                .is_some_and(|regex| regex.is_match(name))
    }
}

/// The level as both backends spell it.
impl Word for LogLevel {
    const ALL: &'static [Self] = &[
        Self::Error,
        Self::Warn,
        Self::Info,
        Self::Debug,
        Self::Trace,
    ];

    fn as_str(self) -> &'static str {
        match self {
            Self::Error => "error",
            Self::Warn => "warn",
            Self::Info => "info",
            Self::Debug => "debug",
            Self::Trace => "trace",
        }
    }
}

/// The policy as both backends spell it.
impl Word for Policy {
    const ALL: &'static [Self] = &[Self::UrlTest, Self::Selector];

    fn as_str(self) -> &'static str {
        match self {
            Self::UrlTest => "urltest",
            Self::Selector => "selector",
        }
    }
}

/// The protocol as both backends spell it.
impl Word for Network {
    const ALL: &'static [Self] = &[Self::Tcp, Self::Udp];

    fn as_str(self) -> &'static str {
        match self {
            Self::Tcp => "tcp",
            Self::Udp => "udp",
        }
    }
}

/// The family as the model spells it.
impl Word for IpVersion {
    const ALL: &'static [Self] = &[Self::V4, Self::V6];

    fn as_str(self) -> &'static str {
        match self {
            Self::V4 => "ipv4",
            Self::V6 => "ipv6",
        }
    }
}
