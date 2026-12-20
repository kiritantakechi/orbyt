//! The model: one description of the proxy for every backend
//! (proxy-engine D2), as the files of its directory give it.
//!
//! Every `*.toml` of the directory is read, in name order, and the files
//! merged: tables key by key, arrays one after the other, and a value set
//! twice is an error. The merged model is then checked whole, so that a
//! model that loads is one every backend can render.

mod load;
mod raw;

use std::{fmt, net::SocketAddr, time::Duration};

use regex::Regex;

#[cfg(test)]
pub(crate) use self::load::parse;
pub(crate) use self::load::{ModelError, load};

/// Names the backends keep for themselves, and the model's own `own` and
/// `bootstrap` (sing-box's DNS server of `general.bootstrap_resolver`): no
/// group, subscription or DNS server takes one, in any case.
const RESERVED: [&str; 9] = [
    "direct",
    "block",
    "reject",
    "own",
    "bootstrap",
    "final",
    "fallback",
    "default",
    "must",
];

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
    /// The resolver the backend asks for its nodes' addresses, and the
    /// engine for its subscriptions' (D4), direct.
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
    pub(crate) url: String,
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
    /// The other members: groups, `direct` and `block`.
    pub(crate) members: Vec<Target>,
    /// A selector's member before anyone chooses: a member's name.
    pub(crate) default: Option<String>,
    /// What the group stands for when it has no member to choose.
    pub(crate) fallback: Option<Target>,
    /// How much faster another member must be before urltest moves to it.
    pub(crate) tolerance: Option<u32>,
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
#[derive(Debug, Clone, PartialEq, Eq)]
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

/// A rule: traffic it matches, unless it matches `unless` too, goes `to`.
#[derive(Debug)]
pub(crate) struct Rule {
    pub(crate) when: Matcher,
    pub(crate) unless: Matcher,
    pub(crate) to: Target,
}

/// Traffic by its destination, source, protocol and process. A matcher
/// matches when every category it sets does, and a category when any of its
/// values does; the destination's name is one category (`domain` …
/// `geosite`), its address another (`ip`, `geoip`).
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

/// A DNS server's address: `scheme://host[:port][/path][?tls_server_name=…]`
/// (sing-box-backend D7). It displays as it was written.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct DnsAddress {
    pub(crate) scheme: DnsScheme,
    /// An address, without an IPv6 address's brackets, or a name.
    pub(crate) host: String,
    /// The port, if the address gives one: the scheme's otherwise.
    pub(crate) port: Option<u16>,
    /// The path of an HTTP scheme, if the address gives one.
    pub(crate) path: Option<String>,
    /// The name TLS asks the server for, if it is not the host.
    pub(crate) tls_server_name: Option<String>,
}

/// How a DNS server is asked. Closed: the schemes both backends have.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum DnsScheme {
    Udp,
    Tcp,
    /// UDP, and TCP for an answer too long for UDP.
    TcpUdp,
    Tls,
    Https,
    H3,
    Quic,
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

impl LogLevel {
    /// The level as both backends spell it.
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Error => "error",
            Self::Warn => "warn",
            Self::Info => "info",
            Self::Debug => "debug",
            Self::Trace => "trace",
        }
    }
}

impl DnsScheme {
    /// Every scheme, as the model spells them.
    pub(crate) const ALL: [Self; 7] = [
        Self::Udp,
        Self::Tcp,
        Self::TcpUdp,
        Self::Tls,
        Self::Https,
        Self::H3,
        Self::Quic,
    ];

    /// The scheme as the model and honk spell it.
    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Udp => "udp",
            Self::Tcp => "tcp",
            Self::TcpUdp => "tcp+udp",
            Self::Tls => "tls",
            Self::Https => "https",
            Self::H3 => "h3",
            Self::Quic => "quic",
        }
    }

    /// Whether the queries go over TLS, or QUIC's.
    pub(crate) const fn is_tls(self) -> bool {
        match self {
            Self::Tls | Self::Https | Self::H3 | Self::Quic => true,
            Self::Udp | Self::Tcp | Self::TcpUdp => false,
        }
    }

    /// Whether the queries go over HTTP, which has a path.
    pub(crate) const fn is_http(self) -> bool {
        match self {
            Self::Https | Self::H3 => true,
            Self::Udp | Self::Tcp | Self::TcpUdp | Self::Tls | Self::Quic => false,
        }
    }
}

impl fmt::Display for DnsAddress {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "{}://", self.scheme.as_str())?;
        if self.host.contains(':') {
            write!(formatter, "[{}]", self.host)?;
        } else {
            formatter.write_str(&self.host)?;
        }
        if let Some(port) = self.port {
            write!(formatter, ":{port}")?;
        }
        if let Some(path) = &self.path {
            formatter.write_str(path)?;
        }
        if let Some(name) = &self.tls_server_name {
            write!(formatter, "?tls_server_name={name}")?;
        }
        Ok(())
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

impl fmt::Display for Ports {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.first == self.last {
            write!(formatter, "{}", self.first)
        } else {
            write!(formatter, "{}-{}", self.first, self.last)
        }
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

impl Filter {
    /// Whether the filter takes a node of `source` called `name`.
    pub(crate) fn takes(&self, source: &Source, name: &str) -> bool {
        self.from.as_ref().is_none_or(|from| from.contains(source))
            && self.name.as_ref().is_none_or(|regex| regex.is_match(name))
            && !self
                .exclude
                .as_ref()
                .is_some_and(|regex| regex.is_match(name))
    }
}

/// Whether `name` may name a group, a subscription or a DNS server: a
/// letter, then letters, digits, `-` and `_`, at most 64 of them, and none
/// of the reserved names.
pub(crate) fn is_name(name: &str) -> bool {
    name.len() <= 64
        && name.starts_with(|character: char| character.is_ascii_alphabetic())
        && name
            .chars()
            .all(|character| character.is_ascii_alphanumeric() || "-_".contains(character))
        && !RESERVED
            .iter()
            .any(|reserved| reserved.eq_ignore_ascii_case(name))
}
