//! Merging the model's files (proxy-chains D4): a table key by key, the
//! entries that have a name by that name, every other list one after the
//! other in the files' order. A value is set once.

use std::{collections::HashSet, path::Path};

use serde::Deserialize;
use toml::Spanned;

use super::{
    ModelError,
    raw::{
        RawApi, RawDns, RawGeneral, RawGeodata, RawGroup, RawModel, RawRoute, RawServer,
        RawSubscription,
    },
};

/// A part of the model that every file may say something of.
pub(super) trait Merge {
    /// Takes in what a later file says of the part, which is `at` a place of
    /// the model.
    ///
    /// # Errors
    ///
    /// When the later file sets a value that is set already.
    fn merge(&mut self, later: Self, at: &At<'_>) -> Result<(), ModelError>;
}

/// A table with a name of its own among those of its kind.
trait Named {
    fn name(&self) -> &str;
}

/// Entries by their names: the files that name one each say a part of it.
#[derive(Debug, Deserialize)]
#[serde(transparent)]
pub(super) struct ByName<T>(Vec<T>);

/// Entries without a name, each with where it stands: in its file as it is
/// read, in the files put one after the other once they are merged.
#[derive(Debug, Deserialize)]
#[serde(transparent)]
pub(super) struct Entries<T>(Vec<Spanned<T>>);

/// The place in the model of what a file says, and the file.
#[derive(Debug)]
pub(super) struct At<'a> {
    path: &'a Path,
    /// How long the files before this one are together.
    offset: usize,
    place: String,
    /// What divides the place from a key in it.
    divider: &'static str,
}

impl<'a> At<'a> {
    /// The whole model, for the file at `path`, whose text starts at
    /// `offset` of the files put one after the other.
    pub(super) const fn model(path: &'a Path, offset: usize) -> Self {
        Self {
            path,
            offset,
            place: String::new(),
            divider: "",
        }
    }

    /// The place of `key` in the table here.
    fn key(&self, key: &str) -> Self {
        self.within(format!("{}{}{key}", self.place, self.divider), ".")
    }

    /// The place of the entry called `name` among those here.
    fn entry(&self, name: &str) -> Self {
        self.within(format!("{} {name:?}", self.place), ": ")
    }

    const fn within(&self, place: String, divider: &'static str) -> Self {
        Self {
            path: self.path,
            offset: self.offset,
            place,
            divider,
        }
    }

    /// That the file sets again what is set already.
    fn conflict(&self) -> ModelError {
        ModelError::Conflict {
            key: self.place.clone(),
            path: self.path.to_owned(),
        }
    }
}

/// A value.
impl<T> Merge for Option<T> {
    fn merge(&mut self, later: Self, at: &At<'_>) -> Result<(), ModelError> {
        if self.is_some() && later.is_some() {
            return Err(at.conflict());
        }
        *self = self.take().or(later);
        Ok(())
    }
}

/// A list of values.
impl<T> Merge for Vec<T> {
    fn merge(&mut self, later: Self, _: &At<'_>) -> Result<(), ModelError> {
        self.extend(later);
        Ok(())
    }
}

impl<T> Merge for Entries<T> {
    fn merge(&mut self, Self(later): Self, at: &At<'_>) -> Result<(), ModelError> {
        self.0.extend(later.into_iter().map(|entry| {
            let span = entry.span();
            Spanned::new(
                at.offset + span.start..at.offset + span.end,
                entry.into_inner(),
            )
        }));
        Ok(())
    }
}

impl<T: Merge + Named> Merge for ByName<T> {
    fn merge(&mut self, Self(later): Self, at: &At<'_>) -> Result<(), ModelError> {
        let mut names = HashSet::new();
        for entry in later {
            let at = at.entry(entry.name());
            if !names.insert(entry.name().to_owned()) {
                return Err(at.conflict());
            }
            match self.0.iter_mut().find(|known| known.name() == entry.name()) {
                Some(known) => known.merge(entry, &at)?,
                None => self.0.push(entry),
            }
        }
        Ok(())
    }
}

/// Implements [`Merge`] for tables, each given with its fields and, where a
/// field is not called as its key is, the key; and [`Named`] for those of
/// `by` a name.
macro_rules! merge_tables {
    ($($table:ident $(by $name:ident)? {
        $($field:ident $(as $key:literal)?),+ $(,)?
    })+) => {$(
        impl Merge for $table {
            fn merge(&mut self, later: Self, at: &At<'_>) -> Result<(), ModelError> {
                let Self { $($name: _,)? $($field),+ } = later;
                $(self.$field.merge($field, &at.key(merge_tables!(@key $field $($key)?)))?;)+
                Ok(())
            }
        }

        $(impl Named for $table {
            fn name(&self) -> &str {
                &self.$name
            }
        })?
    )+};
    (@key $field:ident) => { stringify!($field) };
    (@key $field:ident $key:literal) => { $key };
}

merge_tables! {
    RawModel { general, subscription, node, group, route, dns, api, geodata }
    RawGeneral { log_level, check_url, check_interval, bootstrap_resolver }
    RawSubscription by name { url, interval, user_agent }
    RawGroup by name { policy, nodes, members, via, default, fallback, tolerance }
    RawRoute { last as "final", rule }
    RawDns { prefer, last as "final", server, rule }
    RawServer by name { address, via }
    RawApi { listen, secret, ui, allowed_hosts }
    RawGeodata { via }
}

impl<T> ByName<T> {
    /// The entries, in the order the files first name them.
    pub(super) fn into_inner(self) -> Vec<T> {
        self.0
    }
}

impl<T> Entries<T> {
    /// The entries in the files' order, each with where it starts.
    pub(super) fn into_placed(self) -> impl Iterator<Item = (usize, T)> {
        self.0
            .into_iter()
            .map(|entry| (entry.span().start, entry.into_inner()))
    }
}

impl<T> Default for ByName<T> {
    fn default() -> Self {
        Self(Vec::new())
    }
}

impl<T> Default for Entries<T> {
    fn default() -> Self {
        Self(Vec::new())
    }
}
