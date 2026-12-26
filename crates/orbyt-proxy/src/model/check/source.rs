//! Where nodes come from: the subscriptions, and the model's own nodes.

use std::time::Duration;

use super::read::{invalid, kept, read, read_interval, read_node_name, read_url, required};
use crate::{
    link::Link,
    model::{
        ModelError, OwnNode, Subscription,
        raw::{RawNode, RawSubscription},
    },
    text,
};

/// A subscription's interval when the model sets none.
const DAILY: Duration = Duration::from_hours(24);
/// The shortest interval a subscription may have.
const SHORTEST_INTERVAL: Duration = Duration::from_mins(1);

/// One subscription; its interval is a day unless the model sets one.
pub(super) fn check_subscription(raw: RawSubscription) -> Result<Subscription, ModelError> {
    let RawSubscription {
        name,
        url,
        interval,
        user_agent,
    } = raw;
    let place = |key: &str| format!("subscription {name:?}: {key}");
    Ok(Subscription {
        url: read_url(&place("url"), &required(&place("url"), url)?)?,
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

/// One of the model's own nodes.
pub(super) fn check_node(place: &str, raw: RawNode) -> Result<OwnNode, ModelError> {
    let RawNode { name, link } = raw;
    // The message leaves the link out: it holds the node's password.
    let link = Link::parse(&link).ok_or_else(|| {
        invalid(
            place,
            "not a share link (ss://…, vless://… and so on, on one line, without ' or \\)",
        )
    })?;
    Ok(OwnNode {
        name: name
            .map(|name| read_node_name(&format!("{place}: name"), &name))
            .transpose()?,
        link: link.as_str().to_owned(),
    })
}

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn subscriptions_are_checked() {
        assert_refused(&[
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
        ]);
    }

    #[test]
    fn nodes_are_checked() {
        assert_refused(&[
            ("[[node]]\nlink = \"not a link\"\n", "not a share link"),
            (
                "[[node]]\nname = \"it's\"\nlink = \"ss://a@b:1\"\n",
                "0.toml:1: node: name",
            ),
        ]);
    }
}
