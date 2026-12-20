//! `status`: what the proxy's page shows (proxy-page D2), as JSON. The
//! selected backend; the model, its subscriptions as the cache holds them
//! and the nodes each backend leaves out; where the backend's API listens.
//! Nothing secret: no subscription's URL, no share link, no address of a
//! node, no token. A model that does not load or render is said by its
//! first error alone, as the causes below it may quote a line of a file.

use std::{
    collections::BTreeMap,
    time::{SystemTime, UNIX_EPOCH},
};

use serde::Serialize;

use crate::{
    backend::{Backend, LeftOut},
    model::{Api, Model, ModelError, Source},
    nodes,
    subscription::Cache,
};

/// What `status` prints.
#[derive(Debug, Serialize)]
pub(crate) struct Status {
    /// The backend the switch selects.
    backend: &'static str,
    /// The model; `None` while its directory holds no file of one.
    model: Option<ModelStatus>,
    /// The backend's API; `None` while the model has none.
    api: Option<ApiStatus>,
}

/// The model, as the backends would render it now.
#[derive(Debug, Default, Serialize)]
struct ModelStatus {
    /// Why the model does not load, or a subscription's copy cannot be
    /// read: then the rest is empty.
    error: Option<String>,
    subscriptions: Vec<SubscriptionStatus>,
    /// The model's own nodes.
    own: usize,
    /// Every node, the model's own and the subscriptions'.
    nodes: usize,
    /// The nodes each backend cannot dial, by the backend's name.
    left_out: BTreeMap<&'static str, Vec<LeftOut>>,
}

/// A subscription, as the cache holds it.
#[derive(Debug, Serialize)]
struct SubscriptionStatus {
    name: String,
    /// The nodes its last good copy gives.
    nodes: usize,
    /// When it was last fetched, in seconds since the epoch; `None`
    /// before its first fetch.
    fetched: Option<u64>,
    /// How long a copy stays fresh, in seconds.
    interval: u64,
    /// Whether the next update fetches it.
    due: bool,
}

/// Where the backend's API listens, without its token.
#[derive(Debug, Serialize)]
struct ApiStatus {
    listen: String,
    /// The names a TLS proxy serves the API under.
    hosts: Vec<String>,
    /// The selected backend's web UI under the API's address; `None`
    /// while the model's `ui` is off.
    web_ui: Option<&'static str>,
}

impl Status {
    /// The status of `model`, loaded or not, with the copies in `cache`,
    /// for `backend` at `now`.
    pub(crate) fn of(
        model: Result<Option<Model>, ModelError>,
        cache: &Cache,
        backend: Backend,
        now: SystemTime,
    ) -> Self {
        let (model, api) = match model {
            Ok(None) => (None, None),
            Ok(Some(model)) => (
                Some(ModelStatus::of(&model, cache, now)),
                model.api.as_ref().map(|api| ApiStatus::of(api, backend)),
            ),
            Err(error) => (Some(ModelStatus::failed(error.to_string())), None),
        };
        Self {
            backend: backend.name(),
            model,
            api,
        }
    }
}

impl ModelStatus {
    fn failed(error: String) -> Self {
        Self {
            error: Some(error),
            ..Self::default()
        }
    }

    fn of(model: &Model, cache: &Cache, now: SystemTime) -> Self {
        let cached = model
            .subscriptions
            .iter()
            .map(|subscription| {
                cache
                    .read(&subscription.name)
                    .map(|links| (subscription.name.as_str(), links))
                    .map_err(|_| {
                        format!(
                            "cannot read the cached copy of subscription {:?}",
                            subscription.name
                        )
                    })
            })
            .collect::<Result<Vec<_>, _>>();
        let cached = match cached {
            Ok(cached) => cached,
            Err(error) => return Self::failed(error),
        };
        let nodes = nodes::assemble(model, &cached);
        let from = |source: &Source| nodes.iter().filter(|node| node.source == *source).count();
        let subscriptions = model
            .subscriptions
            .iter()
            .map(|subscription| SubscriptionStatus {
                name: subscription.name.clone(),
                nodes: from(&Source::Subscription(subscription.name.clone())),
                fetched: cache
                    .fetched(&subscription.name)
                    .and_then(|fetched| fetched.duration_since(UNIX_EPOCH).ok())
                    .map(|since| since.as_secs()),
                interval: subscription.interval.as_secs(),
                due: cache.is_due(subscription, now),
            })
            .collect();
        let left_out = Backend::ALL
            .into_iter()
            .map(|backend| (backend.name(), backend.render(model, &nodes).left_out))
            .collect();
        Self {
            error: None,
            subscriptions,
            own: from(&Source::Own),
            nodes: nodes.len(),
            left_out,
        }
    }
}

impl ApiStatus {
    fn of(api: &Api, backend: Backend) -> Self {
        Self {
            listen: api.listen.to_string(),
            hosts: api.allowed_hosts.clone(),
            web_ui: api.ui.then(|| backend.web_ui()),
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{fs, path::PathBuf, time::Duration};

    use serde_json::{Value, json};

    use super::*;
    use crate::model;

    const MODEL: &str = r#"
        [[subscription]]
        name = "sub"
        url = "https://sub.example/s?token=subscription-secret"
        interval = "1h"

        [[node]]
        name = "own"
        link = "socks5://198.51.100.53:1080"

        [[group]]
        name = "proxy"
        nodes = [{ name = "." }]

        [route]
        final = "proxy"

        [[dns.server]]
        name = "isp"
        address = "udp://203.0.113.53:53"

        [api]
        listen = "127.0.0.1:9527"
        secret = "orbyt-test-native-api-token-0123456789"
        ui = true
        allowed_hosts = ["proxy.example"]
    "#;
    const LINKS: &str = "vless://id@hk.example:443?type=xhttp&security=tls#HK xhttp\n\
                         trojan://subscription-password@jp.example:443#JP 01\n";

    /// A directory of its own for a test.
    fn scratch(name: &str) -> PathBuf {
        let directory =
            std::env::temp_dir().join(format!("orbyt-proxy-status-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&directory);
        directory
    }

    fn parsed(text: &str) -> Result<Model, ModelError> {
        model::parse(&[(PathBuf::from("test.toml"), text.to_owned())])
    }

    fn shown(status: &Status) -> Value {
        serde_json::to_value(status).unwrap()
    }

    #[test]
    fn subscriptions_nodes_and_the_api_are_shown_without_secrets() {
        let directory = scratch("shown");
        let cache = Cache::new(&directory);
        let links: Vec<String> = LINKS.lines().map(str::to_owned).collect();
        let then = SystemTime::now() - Duration::from_secs(60);
        cache.store("sub", &links, then).unwrap();
        let model = parsed(MODEL).unwrap();
        let status = Status::of(Ok(Some(model)), &cache, Backend::SingBox, SystemTime::now());
        let shown = shown(&status);
        let fetched = then.duration_since(UNIX_EPOCH).unwrap().as_secs();
        assert_eq!(
            shown,
            json!({
                "backend": "sing-box",
                "model": {
                    "error": null,
                    "subscriptions": [
                        { "name": "sub", "nodes": 2, "fetched": fetched, "interval": 3600, "due": false }
                    ],
                    "own": 1,
                    "nodes": 3,
                    "left_out": {
                        "honk": [],
                        "sing-box": [
                            { "node": "HK xhttp", "reason": "sing-box has no XHTTP transport" }
                        ]
                    }
                },
                "api": {
                    "listen": "127.0.0.1:9527",
                    "hosts": ["proxy.example"],
                    "web_ui": "/dashboard/"
                }
            })
        );
        let text = shown.to_string();
        for secret in [
            "subscription-secret",
            "subscription-password",
            "orbyt-test-native",
            "198.51",
        ] {
            assert!(!text.contains(secret), "{secret} in {text}");
        }
        fs::remove_dir_all(directory).unwrap();
    }

    #[test]
    fn a_subscription_never_fetched_is_due() {
        let directory = scratch("due");
        let model = parsed(MODEL).unwrap();
        let status = Status::of(
            Ok(Some(model)),
            &Cache::new(&directory),
            Backend::Honk,
            SystemTime::now(),
        );
        let shown = shown(&status);
        assert_eq!(
            shown.pointer("/model/subscriptions").unwrap(),
            &json!([{ "name": "sub", "nodes": 0, "fetched": null, "interval": 3600, "due": true }])
        );
        assert_eq!(shown.pointer("/model/nodes").unwrap(), 1);
        assert_eq!(shown.pointer("/api/web_ui").unwrap(), "/ui/");
    }

    #[test]
    fn no_model_and_a_broken_one_are_told_apart() {
        let cache = Cache::new(&scratch("none"));
        let none = shown(&Status::of(
            Ok(None),
            &cache,
            Backend::Honk,
            SystemTime::now(),
        ));
        assert_eq!(
            none,
            json!({ "backend": "honk", "model": null, "api": null })
        );
        let error = parsed(&format!("{MODEL}\n[general]\nlog_level = \"loud\"\n")).unwrap_err();
        let broken = shown(&Status::of(
            Err(error),
            &cache,
            Backend::Honk,
            SystemTime::now(),
        ));
        assert!(
            broken
                .pointer("/model/error")
                .and_then(Value::as_str)
                .unwrap()
                .contains("log_level"),
            "{broken}"
        );
        assert_eq!(broken.pointer("/model/subscriptions").unwrap(), &json!([]));
        assert_eq!(broken.get("api").unwrap(), &Value::Null);
    }
}
