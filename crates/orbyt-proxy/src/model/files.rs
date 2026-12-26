//! The model's files, put one after the other: an entry without a name is
//! where its text starts among them, which a message says as its file and
//! line.

use std::path::{Path, PathBuf};

/// The files, each a path and its text, in their order.
#[derive(Debug, Clone, Copy)]
pub(super) struct Files<'a>(&'a [(PathBuf, String)]);

/// A file, and how long the ones before it are together.
#[derive(Debug, Clone, Copy)]
pub(super) struct File<'a> {
    pub(super) path: &'a Path,
    pub(super) text: &'a str,
    pub(super) offset: usize,
}

impl<'a> Files<'a> {
    pub(super) const fn new(files: &'a [(PathBuf, String)]) -> Self {
        Self(files)
    }

    /// The files in their order.
    pub(super) fn iter(self) -> impl Iterator<Item = File<'a>> {
        self.0.iter().scan(0, |offset, (path, text)| {
            let file = File {
                path,
                text,
                offset: *offset,
            };
            *offset += text.len();
            Some(file)
        })
    }

    /// The file and line of what starts at `offset`, `PATH:LINE`.
    pub(super) fn place(self, offset: usize) -> String {
        self.iter()
            .take_while(|file| file.offset <= offset)
            .last()
            .map_or_else(String::new, |file| {
                let before = file.text.bytes().take(offset - file.offset);
                let line = 1 + before.filter(|&byte| byte == b'\n').count();
                format!("{}:{line}", file.path.display())
            })
    }
}
