//! The backends: what each is called, where its service and configuration
//! are, and what it renders (sing-box-backend D2).

use std::{fmt, str::FromStr};

use serde::Serialize;

use crate::{honk, model::Model, nodes::Node, sing_box};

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

/// A node a rendering left out, and why.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub(crate) struct LeftOut {
    pub(crate) node: String,
    pub(crate) reason: String,
}

/// A name that is no backend's.
#[derive(Debug, thiserror::Error)]
#[error("{0:?} is no backend: sing-box or honk")]
pub(crate) struct UnknownBackend(pub(crate) String);

impl Backend {
    /// Every backend.
    pub(crate) const ALL: [Self; 2] = [Self::SingBox, Self::Honk];

    /// The backend that runs the proxy until another is selected
    /// (sing-box-default D1).
    pub(crate) const DEFAULT: Self = Self::SingBox;

    /// The backend as its package, its service and the switch name it.
    pub(crate) const fn name(self) -> &'static str {
        match self {
            Self::Honk => "honk",
            Self::SingBox => "sing-box",
        }
    }

    /// The backend's service, which checks a configuration as it would run
    /// it, and reloads the backend.
    pub(crate) const fn service(self) -> &'static str {
        match self {
            Self::Honk => "/etc/init.d/honk",
            Self::SingBox => "/etc/init.d/sing-box",
        }
    }

    /// The configuration the backend's service reads.
    pub(crate) const fn configuration(self) -> &'static str {
        match self {
            Self::Honk => "/etc/honk/config.dae",
            Self::SingBox => "/etc/sing-box/config.json",
        }
    }

    /// Where the backend's API serves its web UI, when the model's `ui`
    /// asks for it: honk's doona, sing-box's dashboard.
    pub(crate) const fn web_ui(self) -> &'static str {
        match self {
            Self::Honk => "/ui/",
            Self::SingBox => "/dashboard/",
        }
    }

    /// The backend's configuration of `model`, with `nodes`.
    pub(crate) fn render(self, model: &Model, nodes: &[Node]) -> Rendering {
        match self {
            Self::Honk => honk::render(model, nodes),
            Self::SingBox => sing_box::render(model, nodes),
        }
    }
}

impl fmt::Display for Backend {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.name())
    }
}

impl FromStr for Backend {
    type Err = UnknownBackend;

    fn from_str(text: &str) -> Result<Self, Self::Err> {
        Self::ALL
            .into_iter()
            .find(|backend| backend.name() == text)
            .ok_or_else(|| UnknownBackend(text.to_owned()))
    }
}

impl fmt::Display for LeftOut {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "{} ({})", self.node, self.reason)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_round_trip() {
        for backend in Backend::ALL {
            assert_eq!(backend.name().parse::<Backend>().unwrap(), backend);
        }
        assert_eq!(
            "dae".parse::<Backend>().unwrap_err().to_string(),
            "\"dae\" is no backend: sing-box or honk"
        );
    }
}
