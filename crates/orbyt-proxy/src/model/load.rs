//! Reading the model's files.

use std::{
    fs, io,
    path::{Path, PathBuf},
};

use super::{
    Model,
    check::check,
    files::Files,
    merge::{At, Merge as _},
    raw::RawModel,
};

/// Why the model cannot be used.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ModelError {
    /// No directory holds a file of a model.
    #[error("no model (*.toml) in {}", listed(.0))]
    Missing(Vec<PathBuf>),
    /// A directory or a file of one cannot be read.
    #[error("cannot read {}", .path.display())]
    Read {
        path: PathBuf,
        #[source]
        source: io::Error,
    },
    /// A file is not TOML, or has a key the model does not know or a value
    /// of the wrong type.
    #[error("{} is no part of a model", .path.display())]
    Syntax {
        path: PathBuf,
        #[source]
        source: toml::de::Error,
    },
    /// Two files set one value, or one file names an entry twice.
    #[error("{key} is set again in {}", .path.display())]
    Conflict { key: String, path: PathBuf },
    /// The model is TOML of the right shape, and says something no backend
    /// can do: the message names where.
    #[error("{0}")]
    Invalid(String),
}

/// The model in the first of `directories` that holds one: its `*.toml`
/// files, merged in name order and checked.
///
/// # Errors
///
/// When no directory has such a file, one of them cannot be read, or the
/// model is not one.
pub(crate) fn load(directories: &[PathBuf]) -> Result<Model, ModelError> {
    for directory in directories {
        let files = read(directory)?;
        if !files.is_empty() {
            return parse(&files);
        }
    }
    Err(ModelError::Missing(directories.to_vec()))
}

/// The files of the model in `directory`, each a path and its text, in name
/// order: none when there is no directory.
fn read(directory: &Path) -> Result<Vec<(PathBuf, String)>, ModelError> {
    let read_error = |path: &Path| {
        let path = path.to_owned();
        move |source| ModelError::Read { path, source }
    };
    let entries = match fs::read_dir(directory) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        entries => entries.map_err(read_error(directory))?,
    };
    let mut paths = entries
        .map(|entry| entry.map(|entry| entry.path()))
        .collect::<io::Result<Vec<_>>>()
        .map_err(read_error(directory))?;
    paths.retain(|path| is_part(path));
    paths.sort();
    paths
        .into_iter()
        .map(|path| match fs::read_to_string(&path) {
            Ok(text) => Ok((path, text)),
            Err(source) => Err(ModelError::Read { path, source }),
        })
        .collect()
}

/// `paths`, for a message.
fn listed(paths: &[PathBuf]) -> String {
    paths
        .iter()
        .map(|path| path.display().to_string())
        .collect::<Vec<_>>()
        .join(" or ")
}

/// Whether the file at `path` is a part of the model: a `*.toml` that is not
/// hidden.
fn is_part(path: &Path) -> bool {
    let is_hidden = path
        .file_name()
        .is_some_and(|name| name.as_encoded_bytes().starts_with(b"."));
    let is_toml = path
        .extension()
        .is_some_and(|extension| extension == "toml");
    is_toml && !is_hidden && path.is_file()
}

/// The model of `files`, each a path and its text, merged in their order.
///
/// # Errors
///
/// When a file is not a model, two set one value, or the merged model says
/// what no backend can do.
pub(crate) fn parse(files: &[(PathBuf, String)]) -> Result<Model, ModelError> {
    let files = Files::new(files);
    let mut merged = RawModel::default();
    for file in files.iter() {
        let part = toml::from_str(file.text).map_err(|source| ModelError::Syntax {
            path: file.path.to_owned(),
            source,
        })?;
        merged.merge(part, &At::model(file.path, file.offset))?;
    }
    check(merged, files)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        model::{LogLevel, Target},
        testing::{self, DNS, Scratch},
    };

    #[test]
    fn files_merge_in_order() {
        let model = testing::parse(&[
            r#"
            [general]
            log_level = "debug"

            [[group]]
            name = "proxy"

            [[subscription]]
            name = "a"
            url = "https://a.example/s"
            "#,
            r#"
            [[subscription]]
            name = "b"
            url = "https://b.example/s"

            [[node]]
            link = "socks5://198.51.100.53:1080"
            "#,
            DNS,
        ])
        .unwrap();
        assert_eq!(model.general.log_level, LogLevel::Debug);
        let subscriptions: Vec<_> = model
            .subscriptions
            .iter()
            .map(|subscription| subscription.name.as_str())
            .collect();
        assert_eq!(subscriptions, ["a", "b"]);
        assert_eq!(model.nodes.len(), 1);
    }

    #[test]
    fn value_set_twice_is_a_conflict() {
        let error = testing::parse(&[
            "[general]\nlog_level = \"debug\"\n",
            "[general]\nlog_level = \"info\"\n",
        ])
        .unwrap_err();
        assert!(
            matches!(&error, ModelError::Conflict { key, path } if key == "general.log_level" && path == Path::new("1.toml")),
            "{error:?}"
        );
    }

    #[test]
    fn unknown_keys_are_refused_with_their_file() {
        // The firmware's settings, and the API's password login, are keys no
        // model has.
        for text in [
            "[general]\nlan_interface = \"br-lan\"\n",
            "[general]\ndata_dir = \"/etc\"\n",
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\npassword_auth = true\n",
            "[api]\nlisten = \"127.0.0.1:9527\"\nsecret = \"orbyt-test-native-api-token-0123456789\"\nconfig_write = true\n",
            "[[route.rule]]\ndomain = [\"a.example\"]\nto = \"direct\"\nmust = true\n",
            "routing { fallback: direct }\n",
        ] {
            let error = testing::parse(&[DNS, text]).unwrap_err();
            assert!(
                matches!(&error, ModelError::Syntax { path, .. } if path == Path::new("1.toml")),
                "{text:?}: {error:?}"
            );
        }
    }

    #[test]
    fn a_concern_has_a_file_of_its_own() {
        let model = testing::parse(&[
            r#"
            [[subscription]]
            name = "a"
            interval = "6h"

            [[group]]
            name = "proxy"
            nodes = [{ from = ["a"] }]

            [api]
            listen = "127.0.0.1:9527"

            [[route.rule]]
            domain = ["first.example"]
            to = "proxy"
            "#,
            r#"
            [[subscription]]
            name = "a"
            url = "https://a.example/s"

            [api]
            secret = "orbyt-test-native-api-token-0123456789"
            "#,
            r#"
            [[group]]
            name = "proxy"
            nodes = [{ name = "^HK" }]
            members = ["direct"]

            [[route.rule]]
            domain = ["second.example"]
            to = "direct"
            "#,
            DNS,
        ])
        .unwrap();
        let [subscription] = model.subscriptions.as_slice() else {
            panic!("{:?}", model.subscriptions);
        };
        assert_eq!(subscription.interval.as_secs(), 6 * 3600);
        let [group] = model.groups.as_slice() else {
            panic!("{:?}", model.groups);
        };
        assert_eq!(group.filters.len(), 2);
        assert_eq!(group.members, [Target::Direct]);
        assert!(model.api.is_some());
        let ways: Vec<_> = model.route.rules.iter().map(|rule| &rule.to).collect();
        assert_eq!(ways, [&Target::Group("proxy".to_owned()), &Target::Direct]);
    }

    #[test]
    fn a_value_no_file_sets_is_named() {
        for (text, said) in [
            (
                "[[subscription]]\nname = \"a\"\n",
                "subscription \"a\": url: missing: no file sets it",
            ),
            (
                "[api]\nlisten = \"127.0.0.1:9527\"\n",
                "api.secret: missing: no file sets it",
            ),
        ] {
            assert_eq!(testing::refused(text), said);
        }
    }

    #[test]
    fn the_first_directory_with_toml_files_has_the_model() {
        let [own, shipped] = ["own", "shipped"].map(Scratch::new);
        let directories = [&own, &shipped].map(|directory| directory.to_path_buf());
        let log_level = || load(&directories).unwrap().general.log_level;
        assert_eq!(
            load(&directories).unwrap_err().to_string(),
            format!(
                "no model (*.toml) in {} or {}",
                own.display(),
                shipped.display()
            )
        );
        for directory in &directories {
            fs::create_dir_all(directory).unwrap();
        }
        fs::write(own.join("notes.txt"), "not a model").unwrap();
        fs::write(own.join(".hidden.toml"), "not = [a model").unwrap();
        fs::write(shipped.join("proxy.toml"), DNS).unwrap();
        assert_eq!(log_level(), LogLevel::Info);
        fs::write(own.join("20-dns.toml"), DNS).unwrap();
        fs::write(
            own.join("10-general.toml"),
            "[general]\nlog_level = \"warn\"\n",
        )
        .unwrap();
        assert_eq!(log_level(), LogLevel::Warn);
    }
}
