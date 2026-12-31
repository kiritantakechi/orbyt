//! REALITY's part of a link, the same for both backends.

use crate::{nodes::Unsupported, text, uri::Uri};

/// The settings that a link has of a REALITY server alone: its public key,
/// its short ID and where its crawler starts.
const SETTINGS: [&str; 3] = ["pbk", "sid", "spx"];

/// What a client needs to know of a REALITY server.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Reality<'a> {
    /// The server's public key, 32 bytes, in base64 as [`text::url_safe`]
    /// writes it.
    pub(crate) public_key: String,
    /// The short ID, 8 bytes at most in hexadecimal, if the server has one.
    pub(crate) short_id: Option<&'a str>,
}

impl<'a> Reality<'a> {
    /// Whether `uri` has a setting of REALITY's.
    pub(crate) fn is_in(uri: &Uri<'_>) -> bool {
        SETTINGS.iter().any(|name| uri.query(name).is_some())
    }

    /// The settings of a link that has `public_key` and `short_id`.
    ///
    /// # Errors
    ///
    /// When the key is missing, or either cannot be read.
    pub(crate) fn parse(
        public_key: Option<&str>,
        short_id: Option<&'a str>,
    ) -> Result<Self, Unsupported> {
        let public_key = public_key
            .and_then(|key| text::parse_key(key, 32))
            .ok_or(Unsupported::Malformed("REALITY without its public key"))?;
        if !short_id.is_none_or(is_short_id) {
            return Err(Unsupported::Malformed(
                "a REALITY short ID that cannot be read",
            ));
        }
        Ok(Self {
            public_key: text::url_safe(&public_key),
            short_id,
        })
    }
}

fn is_short_id(text: &str) -> bool {
    text.len() <= 16
        && text.len().is_multiple_of(2)
        && text.bytes().all(|byte| byte.is_ascii_hexdigit())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A key whose base64 differs between the two alphabets.
    const KEY: &str = "jNXHt1yRo0vDuchQlIP6Z0ZvjT3KtzVI-T4E7RoLJS0";

    #[test]
    fn keys_are_32_bytes_in_any_base64() {
        let standard = format!("{}=", KEY.replace('-', "+"));
        for text in [KEY, &standard] {
            let reality = Reality::parse(Some(text), None).unwrap();
            assert_eq!(reality.public_key, KEY);
        }
        for text in [None, Some("KEY"), Some("AAAAAAAAAAAAAAAAAAAAAA==")] {
            assert!(Reality::parse(text, None).is_err(), "{text:?}");
        }
    }

    #[test]
    fn short_ids_are_8_bytes_at_most() {
        for id in ["ab", "0123456789abcdef"] {
            let reality = Reality::parse(Some(KEY), Some(id)).unwrap();
            assert_eq!(reality.short_id, Some(id));
        }
        for id in ["abc", "zz", "0123456789abcdef01"] {
            assert!(Reality::parse(Some(KEY), Some(id)).is_err(), "{id}");
        }
    }
}
