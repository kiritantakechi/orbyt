//! Reading the model's texts: each as the value it has to be, or an error that
//! says where it is and what is wrong there.

use std::{collections::HashSet, fmt::Display, time::Duration};

use regex::Regex;

use crate::{
    duration,
    http::Url,
    model::{ModelError, files::Files, merge::Entries},
    text,
    word::Word,
};

/// What is wrong at `place`, as an error.
pub(super) fn invalid(place: &str, problem: impl Display) -> ModelError {
    ModelError::Invalid(format!("{place}: {problem}"))
}

/// Every one of `values`, as `check` makes it, or the first error.
pub(super) fn each<T, U>(
    values: impl IntoIterator<Item = T>,
    check: impl FnMut(T) -> Result<U, ModelError>,
) -> Result<Vec<U>, ModelError> {
    values.into_iter().map(check).collect()
}

/// Every one of `entries`, as [`each`] does, with its place: the line of the
/// file it starts at, and its `kind`.
pub(super) fn placed<T, U>(
    files: Files<'_>,
    kind: &str,
    entries: Entries<T>,
    check: impl Fn(&str, T) -> Result<U, ModelError>,
) -> Result<Vec<U>, ModelError> {
    each(entries.into_placed(), |(offset, entry)| {
        check(&format!("{}: {kind}", files.place(offset)), entry)
    })
}

/// `value`, which some file has to set.
pub(super) fn required<T>(place: &str, value: Option<T>) -> Result<T, ModelError> {
    value.ok_or_else(|| invalid(place, "missing: no file sets it"))
}

/// `text` as `parse` reads it; `what` says what it has to be.
pub(super) fn read<T>(
    place: &str,
    what: &str,
    text: &str,
    parse: impl Fn(&str) -> Option<T>,
) -> Result<T, ModelError> {
    parse(text).ok_or_else(|| invalid(place, format_args!("{text:?} is no {what}")))
}

/// Every one of `texts`, as [`read`] does.
pub(super) fn read_all<T>(
    place: &str,
    what: &str,
    texts: Vec<String>,
    parse: impl Fn(&str) -> Option<T>,
) -> Result<Vec<T>, ModelError> {
    each(texts, |text| read(place, what, &text, &parse))
}

/// `text` as the value of a closed set whose word it is.
pub(super) fn read_word<T: Word>(place: &str, text: &str) -> Result<T, ModelError> {
    T::from_word(text)
        .ok_or_else(|| invalid(place, format_args!("{text:?} is none of {}", T::list())))
}

/// A reading of a text that keeps it as it is where `holds` is true of it.
pub(super) fn kept(holds: impl Fn(&str) -> bool) -> impl Fn(&str) -> Option<String> {
    move |text| holds(text).then(|| text.to_owned())
}

/// `text` as a URL.
pub(super) fn read_url(place: &str, text: &str) -> Result<Url, ModelError> {
    Url::parse(text).map_err(|error| invalid(place, error))
}

/// `text` as an interval of `shortest` or longer.
pub(super) fn read_interval(
    place: &str,
    text: &str,
    shortest: Duration,
) -> Result<Duration, ModelError> {
    let interval = duration::parse(text).map_err(|error| invalid(place, error))?;
    if interval < shortest {
        return Err(invalid(
            place,
            format_args!("at least {}s", shortest.as_secs()),
        ));
    }
    Ok(interval)
}

/// `pattern` as an expression.
pub(super) fn read_expression(place: &str, pattern: &str) -> Result<Regex, ModelError> {
    Regex::new(pattern).map_err(|error| invalid(place, error))
}

/// `text` as a node's name, which goes between a backend's quotes.
pub(super) fn read_node_name(place: &str, text: &str) -> Result<String, ModelError> {
    let what = "name without quotes, backslashes and control characters";
    read(place, what, text, kept(text::is_quotable))
}

/// The `names` of the entries of a `kind`, each of which may be one.
pub(super) fn read_names<'a>(
    kind: &str,
    names: impl Iterator<Item = &'a String>,
) -> Result<HashSet<String>, ModelError> {
    names
        .map(|name| {
            if text::is_name(name) {
                Ok(name.clone())
            } else {
                Err(invalid(
                    &format!("{kind} {name:?}"),
                    format_args!(
                        "a name is a letter, then letters, digits, - and _, and none of {}",
                        text::RESERVED.join(", ")
                    ),
                ))
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use crate::testing::assert_refused;

    #[test]
    fn names_are_checked() {
        assert_refused(&[
            ("[[group]]\nname = \"direct\"\n", "a name is a letter"),
            ("[[group]]\nname = \"a b\"\n", "a name is a letter"),
            (
                "[[group]]\nname = \"a\"\n[[group]]\nname = \"a\"\n",
                "group \"a\" is set again in 0.toml",
            ),
            (
                "[[subscription]]\nname = \"own\"\nurl = \"https://a.example/\"\n",
                "a name is a letter",
            ),
        ]);
    }
}
