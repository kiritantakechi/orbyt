//! The model as its files write it, before it is checked: one field per
//! key, and no key the model does not know.
//!
//! A rule and its `unless` list the matcher's keys each for itself: serde
//! cannot both flatten one struct into another and refuse unknown keys.

use std::fmt;

use serde::Deserialize;

/// A file of the model, or the merged model.
#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawModel {
    pub(super) general: RawGeneral,
    pub(super) subscription: Vec<RawSubscription>,
    pub(super) node: Vec<RawNode>,
    pub(super) group: Vec<RawGroup>,
    pub(super) route: RawRoute,
    pub(super) dns: RawDns,
    pub(super) api: Option<RawApi>,
    pub(super) geodata: RawGeodata,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawGeneral {
    pub(super) log_level: Option<String>,
    pub(super) check_url: Option<String>,
    pub(super) check_interval: Option<String>,
    pub(super) bootstrap_resolver: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawSubscription {
    pub(super) name: String,
    pub(super) url: String,
    pub(super) interval: Option<String>,
    pub(super) user_agent: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawNode {
    pub(super) name: Option<String>,
    pub(super) link: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawGroup {
    pub(super) name: String,
    pub(super) policy: Option<String>,
    #[serde(default)]
    pub(super) nodes: Vec<RawFilter>,
    #[serde(default)]
    pub(super) members: Vec<String>,
    pub(super) default: Option<String>,
    pub(super) fallback: Option<String>,
    pub(super) tolerance: Option<u16>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawFilter {
    pub(super) from: Option<Vec<String>>,
    pub(super) name: Option<String>,
    pub(super) exclude: Option<String>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawRoute {
    #[serde(rename = "final")]
    pub(super) last: Option<String>,
    pub(super) rule: Vec<RawRule>,
}

/// A rule: the matcher's keys, `unless` and `to`.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawRule {
    #[serde(default)]
    pub(super) domain: Vec<String>,
    #[serde(default)]
    pub(super) domain_suffix: Vec<String>,
    #[serde(default)]
    pub(super) domain_keyword: Vec<String>,
    #[serde(default)]
    pub(super) domain_regex: Vec<String>,
    #[serde(default)]
    pub(super) geosite: Vec<String>,
    #[serde(default)]
    pub(super) ip: Vec<String>,
    #[serde(default)]
    pub(super) geoip: Vec<String>,
    #[serde(default)]
    pub(super) port: Vec<RawPorts>,
    #[serde(default)]
    pub(super) source_ip: Vec<String>,
    #[serde(default)]
    pub(super) source_port: Vec<RawPorts>,
    pub(super) network: Option<String>,
    #[serde(default)]
    pub(super) process: Vec<String>,
    pub(super) unless: Option<RawMatcher>,
    pub(super) to: String,
}

/// A rule's `unless`: the matcher's keys alone.
#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawMatcher {
    pub(super) domain: Vec<String>,
    pub(super) domain_suffix: Vec<String>,
    pub(super) domain_keyword: Vec<String>,
    pub(super) domain_regex: Vec<String>,
    pub(super) geosite: Vec<String>,
    pub(super) ip: Vec<String>,
    pub(super) geoip: Vec<String>,
    pub(super) port: Vec<RawPorts>,
    pub(super) source_ip: Vec<String>,
    pub(super) source_port: Vec<RawPorts>,
    pub(super) network: Option<String>,
    pub(super) process: Vec<String>,
}

/// A port as a number, or a range as `first-last`.
#[derive(Debug, Deserialize)]
#[serde(untagged)]
pub(super) enum RawPorts {
    One(u16),
    Range(String),
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawDns {
    pub(super) prefer: Option<String>,
    #[serde(rename = "final")]
    pub(super) last: Option<String>,
    pub(super) server: Vec<RawServer>,
    pub(super) rule: Vec<RawDnsRule>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawServer {
    pub(super) name: String,
    pub(super) address: String,
    pub(super) via: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawDnsRule {
    #[serde(default)]
    pub(super) domain: Vec<String>,
    #[serde(default)]
    pub(super) domain_suffix: Vec<String>,
    #[serde(default)]
    pub(super) domain_keyword: Vec<String>,
    #[serde(default)]
    pub(super) domain_regex: Vec<String>,
    #[serde(default)]
    pub(super) geosite: Vec<String>,
    #[serde(default, rename = "type")]
    pub(super) types: Vec<String>,
    pub(super) to: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RawApi {
    pub(super) listen: String,
    pub(super) secret: String,
    #[serde(default)]
    pub(super) ui: bool,
    #[serde(default)]
    pub(super) allowed_hosts: Vec<String>,
}

#[derive(Debug, Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct RawGeodata {
    pub(super) via: Option<String>,
}

impl RawRule {
    /// What the rule matches, what it leaves out of that, and where it
    /// sends the rest of it.
    pub(super) fn into_parts(self) -> (RawMatcher, RawMatcher, String) {
        let Self {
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
        } = self;
        let when = RawMatcher {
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
        };
        (when, unless.unwrap_or_default(), to)
    }
}

/// The text a file gives: the port's digits, or the range.
impl fmt::Display for RawPorts {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::One(port) => port.fmt(formatter),
            Self::Range(range) => formatter.write_str(range),
        }
    }
}
