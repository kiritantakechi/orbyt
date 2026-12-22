//! Reading the model's files, and merging them.

use std::{
    fs, io,
    path::{Path, PathBuf},
};

use super::{Model, check::check, raw::RawModel};

/// Why the model cannot be used.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ModelError {
    /// The directory holds no file of a model.
    #[error("{} holds no model (*.toml)", .0.display())]
    Missing(PathBuf),
    /// The directory or a file of it cannot be read.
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
    /// Two files set one value.
    #[error("{key} is set again in {}", .path.display())]
    Conflict { key: String, path: PathBuf },
    /// The files are each a model, and merged they are not.
    #[error("the files merged are no model")]
    Merged(#[source] toml::de::Error),
    /// The model is TOML of the right shape, and says something no backend
    /// can do: the message names where.
    #[error("{0}")]
    Invalid(String),
}

/// The model in `directory`: its `*.toml` files, merged in name order and
/// checked.
///
/// # Errors
///
/// When the directory has no such file, it or one of them cannot be read,
/// or the model is not one.
pub(crate) fn load(directory: &Path) -> Result<Model, ModelError> {
    let read_error = |path: &Path| {
        let path = path.to_owned();
        move |source| ModelError::Read { path, source }
    };
    let mut paths = fs::read_dir(directory)
        .and_then(|entries| {
            entries
                .map(|entry| entry.map(|entry| entry.path()))
                .collect::<io::Result<Vec<_>>>()
        })
        .map_err(read_error(directory))?;
    paths.retain(|path| is_part(path));
    if paths.is_empty() {
        return Err(ModelError::Missing(directory.to_owned()));
    }
    paths.sort();
    let files = paths
        .into_iter()
        .map(|path| {
            fs::read_to_string(&path)
                .map(|text| (path.clone(), text))
                .map_err(read_error(&path))
        })
        .collect::<Result<Vec<_>, _>>()?;
    parse(&files)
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
    let mut merged = toml::Table::new();
    for (path, text) in files {
        let syntax = |source| ModelError::Syntax {
            path: path.clone(),
            source,
        };
        // Each file is a model of its own, which locates its errors.
        toml::from_str::<RawModel>(text).map_err(syntax)?;
        let table = text.parse::<toml::Table>().map_err(syntax)?;
        merge(&mut merged, table, "", path)?;
    }
    let raw: RawModel = toml::Value::Table(merged)
        .try_into()
        .map_err(ModelError::Merged)?;
    check(raw)
}

/// Merges `from` into `into`: tables key by key, arrays one after the
/// other; any other value `into` has already is a conflict.
fn merge(
    into: &mut toml::Table,
    from: toml::Table,
    prefix: &str,
    path: &Path,
) -> Result<(), ModelError> {
    for (key, value) in from {
        let name = if prefix.is_empty() {
            key.clone()
        } else {
            format!("{prefix}.{key}")
        };
        match (into.get_mut(&key), value) {
            (None, value) => {
                into.insert(key, value);
            }
            (Some(toml::Value::Table(table)), toml::Value::Table(more)) => {
                merge(table, more, &name, path)?;
            }
            (Some(toml::Value::Array(array)), toml::Value::Array(more)) => array.extend(more),
            (Some(_), _) => {
                return Err(ModelError::Conflict {
                    key: name,
                    path: path.to_owned(),
                });
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        model::LogLevel,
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
    fn a_directory_s_toml_files_are_the_model() {
        let directory = Scratch::new("model");
        assert!(matches!(
            load(&directory).unwrap_err(),
            ModelError::Read { .. }
        ));
        fs::create_dir_all(&*directory).unwrap();
        fs::write(directory.join("notes.txt"), "not a model").unwrap();
        fs::write(directory.join(".hidden.toml"), "not = [a model").unwrap();
        assert!(matches!(
            load(&directory).unwrap_err(),
            ModelError::Missing(path) if path == *directory
        ));
        fs::write(directory.join("20-dns.toml"), DNS).unwrap();
        fs::write(
            directory.join("10-general.toml"),
            "[general]\nlog_level = \"warn\"\n",
        )
        .unwrap();
        let model = load(&directory).unwrap();
        assert_eq!(model.general.log_level, LogLevel::Warn);
    }
}
