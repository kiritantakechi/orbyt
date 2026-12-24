//! The backends: what each is called, where its service and configuration
//! are, and what it renders (sing-box-backend D2).

use std::{fmt, str::FromStr};

use crate::{
    honk,
    model::Model,
    nodes::{LeftOut, Node},
    sing_box,
    word::Word,
};

/// A backend of the proxy. Closed: the two the firmware ships.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Backend {
    SingBox,
    Honk,
}

/// What a rendering made: the configuration, and the nodes the backend
/// cannot dial, which it leaves out.
#[derive(Debug)]
pub(crate) struct Rendering {
    pub(crate) text: String,
    pub(crate) left_out: Vec<LeftOut>,
}

/// A name that is no backend's.
#[derive(Debug, thiserror::Error)]
#[error("{0:?} is no backend: sing-box or honk")]
pub(crate) struct UnknownBackend(pub(crate) String);

impl Backend {
    /// The backend that runs the proxy until another is selected
    /// (sing-box-default D1).
    pub(crate) const DEFAULT: Self = Self::SingBox;

    /// The backend's service, which checks a configuration as it would run
    /// it, and reloads the backend.
    pub(crate) const fn service(self) -> &'static str {
        match self {
            Self::SingBox => "/etc/init.d/sing-box",
            Self::Honk => "/etc/init.d/honk",
        }
    }

    /// The configuration the backend's service reads.
    pub(crate) const fn configuration(self) -> &'static str {
        match self {
            Self::SingBox => "/etc/sing-box/config.json",
            Self::Honk => "/etc/honk/config.dae",
        }
    }

    /// Where the backend's API serves its web UI, when the model's `ui`
    /// asks for it: sing-box's dashboard, honk's doona.
    pub(crate) const fn web_ui(self) -> &'static str {
        match self {
            Self::SingBox => "/dashboard/",
            Self::Honk => "/ui/",
        }
    }

    /// The backend's configuration of `model`, with `nodes`.
    pub(crate) fn render(self, model: &Model, nodes: &[Node]) -> Rendering {
        match self {
            Self::SingBox => sing_box::render(model, nodes),
            Self::Honk => honk::render(model, nodes),
        }
    }
}

/// The backend as its package, its service and the switch name it.
impl Word for Backend {
    const ALL: &'static [Self] = &[Self::SingBox, Self::Honk];

    fn as_str(self) -> &'static str {
        match self {
            Self::SingBox => "sing-box",
            Self::Honk => "honk",
        }
    }
}

impl fmt::Display for Backend {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

impl FromStr for Backend {
    type Err = UnknownBackend;

    fn from_str(text: &str) -> Result<Self, Self::Err> {
        Self::from_word(text).ok_or_else(|| UnknownBackend(text.to_owned()))
    }
}

#[cfg(test)]
mod tests {
    use serde::Deserialize;

    use super::*;
    use crate::{
        link::Link,
        nodes,
        testing::{self, DNS},
    };

    #[derive(Deserialize)]
    struct Corpus {
        #[serde(rename = "link")]
        cases: Vec<Case>,
    }

    /// A link, and why each backend leaves its node out, if it does.
    #[derive(Deserialize)]
    #[serde(rename_all = "kebab-case", deny_unknown_fields)]
    struct Case {
        link: String,
        honk: Option<String>,
        sing_box: Option<String>,
    }

    #[test]
    fn a_node_is_dialed_or_left_out_with_the_reason() {
        let Corpus { cases } = toml::from_str(include_str!("testing/links.toml")).unwrap();
        let model = testing::model(DNS);
        let links = cases.iter().map(|case| case.link.clone()).collect();
        let nodes = nodes::assemble(&model, &[("corpus", links)]);
        assert_eq!(nodes.len(), cases.len(), "a link is listed twice");
        for &backend in Backend::ALL {
            let left_out = backend.render(&model, &nodes).left_out;
            for case in &cases {
                let name = Link::parse(&case.link).unwrap().name();
                let reason = left_out
                    .iter()
                    .find(|left_out| Some(&left_out.node) == name.as_ref())
                    .map(|left_out| &left_out.reason);
                let expected = match backend {
                    Backend::SingBox => &case.sing_box,
                    Backend::Honk => &case.honk,
                };
                assert_eq!(reason, expected.as_ref(), "{backend}: {}", case.link);
            }
        }
    }

    #[test]
    fn names_round_trip() {
        for backend in Backend::ALL {
            assert_eq!(backend.to_string().parse::<Backend>().unwrap(), *backend);
        }
        assert_eq!(
            "dae".parse::<Backend>().unwrap_err().to_string(),
            "\"dae\" is no backend: sing-box or honk"
        );
    }
}
