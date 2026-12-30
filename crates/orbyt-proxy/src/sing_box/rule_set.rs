//! The rule-sets the rules name: the lists of geosite and geoip, as sing-box
//! fetches them.

use serde_json::{Value, json};

use super::object::Object;
use crate::model::Target;

/// honk's own private networks, which `geoip = ["private"]` stands for with
/// either backend, as a rule-set of sing-box's package.
const PRIVATE: &str = "/usr/share/sing-box/private.json";
/// What a list is until it has been fetched, a rule-set of sing-box's package
/// that nothing matches: sing-box ends at its start when it can neither read
/// nor fetch one.
const UNFETCHED: &str = "/usr/share/sing-box/unfetched.srs";
/// MetaCubeX's meta-rules-dat, whose `sing` branch has every list honk's
/// geodata has, as sing-box's binary rule-sets.
const GEODATA: &str = "https://raw.githubusercontent.com/MetaCubeX/meta-rules-dat/sing/geo";
/// The HTTP client the rule-sets are fetched with.
const GEODATA_CLIENT: &str = "geodata";

/// A kind of list of meta-rules-dat. Closed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum List {
    Geosite,
    Geoip,
}

/// A rule-set: a list, by its kind and code.
#[derive(Debug, Clone, PartialEq, Eq)]
struct RuleSet {
    list: List,
    code: String,
}

/// The rule-sets the rules name, each once, in the order first named.
#[derive(Debug, Default)]
pub(super) struct RuleSets(Vec<RuleSet>);

impl List {
    const fn as_str(self) -> &'static str {
        match self {
            Self::Geosite => "geosite",
            Self::Geoip => "geoip",
        }
    }
}

impl RuleSet {
    /// What the rules call it.
    fn tag(&self) -> String {
        format!("{}-{}", self.list.as_str(), self.code)
    }

    /// Whether it is fetched: all but the private networks, which sing-box's
    /// package has.
    fn is_remote(&self) -> bool {
        self.list != List::Geoip || self.code != "private"
    }

    fn definition(&self) -> Value {
        if !self.is_remote() {
            return json!({
                "type": "local",
                "tag": self.tag(),
                "format": "source",
                "path": PRIVATE,
            });
        }
        json!({
            "type": "remote",
            "tag": self.tag(),
            "format": "binary",
            "url": format!("{GEODATA}/{}/{}.srs", self.list.as_str(), self.code),
            "http_client": GEODATA_CLIENT,
            "initial_path": UNFETCHED,
        })
    }
}

impl RuleSets {
    /// The tag of the rule-set of the `list` of `code`, noted.
    pub(super) fn tag(&mut self, list: List, code: &str) -> String {
        let set = RuleSet {
            list,
            code: code.to_owned(),
        };
        let tag = set.tag();
        if !self.0.contains(&set) {
            self.0.push(set);
        }
        tag
    }

    /// The rule-sets, as the route defines them.
    pub(super) fn definitions(&self) -> Vec<Value> {
        self.0.iter().map(RuleSet::definition).collect()
    }

    /// The HTTP client that fetches them, `via` a target; `None` when there
    /// are none to fetch.
    pub(super) fn client(&self, via: &Target) -> Option<Object> {
        self.0.iter().any(RuleSet::is_remote).then(|| {
            Object::default()
                .with("tag", GEODATA_CLIENT)
                .with("detour", via.group())
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lists_are_fetched_but_the_private_networks() {
        let mut sets = RuleSets::default();
        let via = Target::Group("proxy".to_owned());
        assert_eq!(sets.tag(List::Geoip, "private"), "geoip-private");
        assert!(sets.client(&via).is_none());
        for _ in 0..2 {
            assert_eq!(sets.tag(List::Geosite, "cn"), "geosite-cn");
        }
        assert_eq!(
            Value::from(sets.definitions()),
            json!([
                { "type": "local", "tag": "geoip-private", "format": "source", "path": PRIVATE },
                {
                    "type": "remote", "tag": "geosite-cn", "format": "binary",
                    "url": format!("{GEODATA}/geosite/cn.srs"), "http_client": "geodata",
                    "initial_path": UNFETCHED,
                },
            ])
        );
        assert_eq!(
            sets.client(&via).map(Value::from),
            Some(json!({ "tag": "geodata", "detour": "proxy" }))
        );
        assert_eq!(
            sets.client(&Target::Direct).map(Value::from),
            Some(json!({ "tag": "geodata" }))
        );
    }
}
