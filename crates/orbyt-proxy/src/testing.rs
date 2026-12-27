//! What the tests share: a directory of their own, the other end of a stream,
//! and models from text.

use std::{
    env, fs,
    io::{self, Read, Write},
    ops::Deref,
    path::{Path, PathBuf},
    process,
    sync::atomic::{AtomicU32, Ordering},
};

use crate::model::{self, Model, ModelError};

/// The DNS server a model needs, for the tests that look at something else.
pub(crate) const DNS: &str = r#"
    [[dns.server]]
    name = "isp"
    address = "udp://203.0.113.53:53"
"#;

/// Temporary per-test scratch directory removed automatically on drop.
#[derive(Debug)]
pub(crate) struct Scratch(PathBuf);

impl Scratch {
    /// Returns a unique, non-existent temporary directory path for `name`.
    pub(crate) fn new(name: &str) -> Self {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        let directory = env::temp_dir().join(format!("orbyt-proxy-{name}-{}-{id}", process::id()));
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

/// The other end of a stream: it says what it was made with, a byte at a time,
/// so that every read boundary is tried, and keeps what it hears.
#[derive(Debug)]
pub(crate) struct Peer {
    says: io::Cursor<Vec<u8>>,
    pub(crate) heard: Vec<u8>,
}

impl Peer {
    pub(crate) fn new(says: impl Into<Vec<u8>>) -> Self {
        Self {
            says: io::Cursor::new(says.into()),
            heard: Vec::new(),
        }
    }
}

impl Read for Peer {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        self.says.read(buffer.get_mut(..1).unwrap_or_default())
    }
}

impl Write for Peer {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        self.heard.write(buffer)
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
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
