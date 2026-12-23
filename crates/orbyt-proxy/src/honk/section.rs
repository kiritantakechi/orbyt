//! honk's configuration as text: sections of lines and sections, each line
//! one setting or rule, indented.

use std::fmt;

/// What a level of sections indents its lines by.
const INDENT: &str = "    ";

/// A section, `name { … }`, under construction. A setting without a value is
/// not written: honk's default is what it has then.
#[derive(Debug)]
pub(super) struct Section {
    name: String,
    lines: Vec<String>,
}

impl Section {
    pub(super) fn new(name: impl Into<String>) -> Self {
        Self {
            name: name.into(),
            lines: Vec::new(),
        }
    }

    /// The section with `key` set to `values`, comma-separated, if there
    /// are any.
    #[must_use]
    pub(super) fn with(self, key: &str, values: impl IntoIterator<Item: fmt::Display>) -> Self {
        let setting = listed(values).map(|values| format!("{key}: {values}"));
        self.with_lines(setting)
    }

    /// The section with `lines` after its own.
    #[must_use]
    pub(super) fn with_lines(mut self, lines: impl IntoIterator<Item = String>) -> Self {
        self.lines.extend(lines);
        self
    }

    /// The section with `sections` in it, after its lines.
    #[must_use]
    pub(super) fn with_sections(self, sections: impl IntoIterator<Item = Self>) -> Self {
        let lines = sections
            .into_iter()
            .flat_map(|section| {
                section
                    .to_string()
                    .lines()
                    .map(str::to_owned)
                    .collect::<Vec<_>>()
            })
            .collect::<Vec<_>>();
        self.with_lines(lines)
    }

    /// Whether the section has nothing in it.
    pub(super) const fn is_empty(&self) -> bool {
        self.lines.is_empty()
    }

    /// What is in the section, line by line, without the indents.
    #[cfg(test)]
    pub(super) fn unindented(&self) -> Vec<&str> {
        self.lines.iter().map(|line| line.trim_start()).collect()
    }
}

impl fmt::Display for Section {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        writeln!(formatter, "{} {{", self.name)?;
        for line in &self.lines {
            writeln!(formatter, "{INDENT}{line}")?;
        }
        writeln!(formatter, "}}")
    }
}

/// `values`, comma-separated; `None` when there are none.
fn listed(values: impl IntoIterator<Item: fmt::Display>) -> Option<String> {
    values
        .into_iter()
        .map(|value| value.to_string())
        .reduce(|listed, value| format!("{listed}, {value}"))
}

/// `function` of `arguments`, as a rule or a filter has it; `None` when it
/// has none.
pub(super) fn call(
    function: &str,
    arguments: impl IntoIterator<Item: fmt::Display>,
) -> Option<String> {
    listed(arguments).map(|arguments| format!("{function}({arguments})"))
}

/// `value` between single quotes, which the model's checks and the nodes'
/// names keep out of it.
pub(super) fn quoted(value: impl fmt::Display) -> String {
    format!("'{value}'")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sections_nest_and_leave_out_what_has_no_value() {
        let section = Section::new("group")
            .with("none", None::<u8>)
            .with_sections([Section::new("hk")
                .with("filter", call("name", ["a", "b"]))
                .with("empty", call("name", [0; 0]))
                .with("tolerance", [80])]);
        assert_eq!(
            section.to_string(),
            "group {\n    hk {\n        filter: name(a, b)\n        tolerance: 80\n    }\n}\n"
        );
        assert!(Section::new("node").is_empty());
    }
}
