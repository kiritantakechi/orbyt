//! What the tests share: a directory of their own, and models from text.

use std::{
    env, fs,
    ops::Deref,
    path::{Path, PathBuf},
    process,
};

use crate::model::{self, Model, ModelError};

/// The DNS server a model needs, for the tests that look at something else.
pub(crate) const DNS: &str = r#"
    [[dns.server]]
    name = "isp"
    address = "udp://203.0.113.53:53"
"#;

/// The path of a directory of a test's own, which the test makes; it goes
/// with this.
#[derive(Debug)]
pub(crate) struct Scratch(PathBuf);

impl Scratch {
    /// The directory of the test called `name`, not there yet.
    pub(crate) fn new(name: &str) -> Self {
        let directory = env::temp_dir().join(format!("orbyt-proxy-{name}-{}", process::id()));
        let _ = fs::remove_dir_all(&directory);
        Self(directory)
    }
}

impl Deref for Scratch {
    type Target = Path;

    fn deref(&self) -> &Path {
        &self.0
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// The model of `texts`, each a file's, `0.toml` and on.
pub(crate) fn parse(texts: &[&str]) -> Result<Model, ModelError> {
    let files: Vec<_> = texts
        .iter()
        .enumerate()
        .map(|(index, text)| (PathBuf::from(format!("{index}.toml")), (*text).to_owned()))
        .collect();
    model::parse(&files)
}

/// The model of `text`, which is one.
pub(crate) fn model(text: &str) -> Model {
    parse(&[text]).unwrap()
}

/// What is wrong with the model of `text` and a DNS server.
pub(crate) fn refused(text: &str) -> String {
    match parse(&[text, DNS]) {
        Ok(model) => panic!("{text:?} was taken: {model:?}"),
        Err(error) => error.to_string(),
    }
}

/// Fails unless the model of each text and a DNS server is refused with
/// what goes with it.
pub(crate) fn assert_refused(cases: &[(&str, &str)]) {
    for (text, said) in cases {
        let error = refused(text);
        assert!(error.contains(said), "{text:?}: {error}");
    }
}
