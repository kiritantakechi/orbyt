//! Subscriptions: the share links of a body, and the cache that keeps each
//! subscription's last good list (proxy-engine D4).

use std::{
    fs::{self, File},
    io,
    path::{Path, PathBuf},
    time::SystemTime,
};

use orbyt_daemon::Base64;

use crate::{link::Link, model::Subscription, output};

/// The share links a subscription's body lists: one per line, the list
/// base64-encoded or not. A line that is no text is no link, and costs the
/// others nothing. `None` when the body lists none, as one in another
/// client's format does, or one that says why there is no list.
pub(crate) fn links(body: &[u8]) -> Option<Vec<String>> {
    let body = body.strip_prefix("\u{feff}".as_bytes()).unwrap_or(body);
    let decoded = str::from_utf8(body).ok().and_then(Base64::decode);
    let list = decoded.as_deref().unwrap_or(body);
    let links: Vec<String> = list
        .split(|&byte| byte == b'\n')
        .filter_map(|line| str::from_utf8(line).ok())
        .filter_map(Link::parse)
        .map(|link| link.as_str().to_owned())
        .collect();
    (!links.is_empty()).then_some(links)
}

/// The cache: a file of links per subscription, named after it, whose
/// modification time is when it was last fetched.
#[derive(Debug)]
pub(crate) struct Cache {
    directory: PathBuf,
}

/// A subscription's copy that is there and cannot be read.
#[derive(Debug, thiserror::Error)]
#[error("cannot read the cached copy of subscription {name:?}")]
pub(crate) struct CacheError {
    name: String,
    #[source]
    source: io::Error,
}

impl Cache {
    /// The cache in `directory`.
    pub(crate) fn new(directory: &Path) -> Self {
        Self {
            directory: directory.to_owned(),
        }
    }

    fn path(&self, name: &str) -> PathBuf {
        self.directory.join(format!("{name}.links"))
    }

    /// Each subscription's name and links as last fetched, in their order;
    /// no links before its first fetch.
    ///
    /// # Errors
    ///
    /// When a copy is there and cannot be read.
    pub(crate) fn read_all<'a>(
        &self,
        subscriptions: &'a [Subscription],
    ) -> Result<Vec<(&'a str, Vec<String>)>, CacheError> {
        subscriptions
            .iter()
            .map(|Subscription { name, .. }| match self.read(name) {
                Ok(links) => Ok((name.as_str(), links)),
                Err(source) => Err(CacheError {
                    name: name.clone(),
                    source,
                }),
            })
            .collect()
    }

    fn read(&self, name: &str) -> io::Result<Vec<String>> {
        match fs::read_to_string(self.path(name)) {
            Ok(text) => Ok(text.lines().map(str::to_owned).collect()),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Vec::new()),
            Err(error) => Err(error),
        }
    }

    /// When the subscription was last fetched; `None` before its first
    /// fetch.
    pub(crate) fn fetched(&self, name: &str) -> Option<SystemTime> {
        fs::metadata(self.path(name))
            .and_then(|metadata| metadata.modified())
            .ok()
    }

    /// Whether the subscription is due at `now`: never fetched, or fetched
    /// an interval or longer ago.
    pub(crate) fn is_due(&self, subscription: &Subscription, now: SystemTime) -> bool {
        self.fetched(&subscription.name)
            .and_then(|fetched| now.duration_since(fetched).ok())
            .is_none_or(|age| age >= subscription.interval)
    }

    /// Keeps `links` as the subscription's, fetched at `now`, and says
    /// whether they changed. Unchanged links are not written again: their
    /// file's time alone moves on.
    ///
    /// # Errors
    ///
    /// When the file cannot be written.
    pub(crate) fn store(&self, name: &str, links: &[String], now: SystemTime) -> io::Result<bool> {
        let path = self.path(name);
        let mut text = links.join("\n");
        text.push('\n');
        let changed = output::write_if_changed(&path, text.as_bytes())?;
        File::options().write(true).open(&path)?.set_modified(now)?;
        Ok(changed)
    }

    /// Removes the copies of subscriptions other than `kept`, which the
    /// model names no longer, and says how many it removed.
    ///
    /// # Errors
    ///
    /// When the directory cannot be read or a copy removed.
    pub(crate) fn prune(&self, kept: &[&str]) -> io::Result<usize> {
        let entries = match fs::read_dir(&self.directory) {
            Ok(entries) => entries,
            Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(0),
            Err(error) => return Err(error),
        };
        entries.into_iter().try_fold(0, |removed, entry| {
            let path = entry?.path();
            let stale = path
                .extension()
                .is_some_and(|extension| extension == "links")
                && path
                    .file_stem()
                    .and_then(|stem| stem.to_str())
                    .is_none_or(|stem| !kept.contains(&stem));
            if stale {
                fs::remove_file(&path)?;
            }
            Ok(removed + usize::from(stale))
        })
    }
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use super::*;
    use crate::{http::Url, testing::Scratch};

    const LINKS: &str = "vless://id@hk.example:443#HK 01\ntrojan://pw@jp.example:443#JP 01\n";

    #[test]
    fn plain_list_is_read() {
        assert_eq!(
            links(LINKS.as_bytes()).unwrap(),
            [
                "vless://id@hk.example:443#HK 01",
                "trojan://pw@jp.example:443#JP 01"
            ]
        );
    }

    #[test]
    fn base64_list_is_read() {
        // LINKS, base64-encoded and broken into lines, as v2board serves it.
        let body = "dmxlc3M6Ly9pZEBoay5leGFtcGxlOjQ0MyNISyAwMQp0cm9qYW46Ly9wd0Bq\ncC5leGFtcGxlOjQ0MyNKUCAwMQo=\n";
        assert_eq!(links(body.as_bytes()), links(LINKS.as_bytes()));
    }

    #[test]
    fn line_that_is_no_text_is_passed_over() {
        let body = [b"ss://x@a.example:1#caf\xe9\r\n", LINKS.as_bytes()].concat();
        assert_eq!(links(&body), links(LINKS.as_bytes()));
        let encoded = Base64::encode(&body);
        assert_eq!(links(encoded.as_bytes()), links(LINKS.as_bytes()));
    }

    #[test]
    fn other_formats_list_nothing() {
        assert!(links(b"proxies:\n  - {name: a, type: ss}\n").is_none());
        assert!(links(b"Your plan expired\nhttps://example.com/renew\n").is_none());
        assert!(links(b"").is_none());
        assert!(links(&[0xff, 0xfe]).is_none());
    }

    #[test]
    fn store_keeps_the_list_and_its_time() {
        let directory = Scratch::new("cache");
        let cache = Cache::new(&directory);
        let subscription = Subscription {
            name: "airport".to_owned(),
            url: Url::parse("https://sub.example/s").unwrap(),
            interval: Duration::from_secs(3600),
            user_agent: None,
        };
        let then = SystemTime::now() - Duration::from_secs(7200);
        assert!(cache.is_due(&subscription, then));
        assert_eq!(cache.read("airport").unwrap(), Vec::<String>::new());
        let links = vec!["ss://a@b:1#x".to_owned()];
        assert!(cache.store("airport", &links, then).unwrap());
        assert_eq!(cache.read("airport").unwrap(), links);
        assert!(!cache.is_due(&subscription, then + Duration::from_secs(60)));
        assert!(cache.is_due(&subscription, SystemTime::now()));
        assert!(!cache.store("airport", &links, SystemTime::now()).unwrap());
        assert!(!cache.is_due(&subscription, SystemTime::now()));
        assert_eq!(cache.prune(&["airport"]).unwrap(), 0);
        assert!(cache.store("gone", &links, SystemTime::now()).unwrap());
        assert_eq!(cache.prune(&["airport"]).unwrap(), 1);
        assert_eq!(cache.read("gone").unwrap(), Vec::<String>::new());
        let all = cache.read_all(std::slice::from_ref(&subscription)).unwrap();
        assert_eq!(all, [("airport", links)]);
    }
}
