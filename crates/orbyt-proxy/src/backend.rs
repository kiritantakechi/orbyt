//! The backends: what each is called, where its service and configuration
//! are, and what it renders (sing-box-backend D2).

use std::{fmt, str::FromStr};

use crate::{honk, model::Model, nodes::Node, sing_box};

/// A backend of the proxy. Closed: the two the firmware ships.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Backend {
    Honk,
    SingBox,
}

/// What a rendering made: the configuration, and the nodes the backend
/// cannot dial, which it leaves out.
#[derive(Debug)]
pub(crate) struct Rendering {
    pub(crate) text: String,
    pub(crate) left_out: Vec<LeftOut>,
}

/// A node a rendering left out, and why.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct LeftOut {
    pub(crate) node: String,
    pub(crate) reason: String,
}

/// A name that is no backend's.
#[derive(Debug, thiserror::Error)]
#[error("{0:?} is no backend: honk or sing-box")]
pub(crate) struct UnknownBackend(pub(crate) String);

impl Backend {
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
        [Self::Honk, Self::SingBox]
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
        for backend in [Backend::Honk, Backend::SingBox] {
            assert_eq!(backend.name().parse::<Backend>().unwrap(), backend);
        }
        assert_eq!(
            "dae".parse::<Backend>().unwrap_err().to_string(),
            "\"dae\" is no backend: honk or sing-box"
        );
    }
}
