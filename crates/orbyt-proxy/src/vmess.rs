//! A VMess link's payload: v2rayN's JSON object, in base64, which holds the
//! whole node.

use orbyt_daemon::Base64;
use serde_json::{Map, Value};

use crate::{
    text,
    uri::{INSECURE, Uri},
};

/// The payload of a VMess link.
#[derive(Debug)]
pub(crate) struct Payload(Map<String, Value>);

impl Payload {
    /// The payload of `uri`; `None` when it has none, as another scheme's
    /// link and a VMess link written as a URI do.
    pub(crate) fn of(uri: &Uri<'_>) -> Option<Self> {
        (uri.scheme() == "vmess")
            .then(|| uri.encoded_body())
            .flatten()
            .and_then(|json| serde_json::from_str(&json).ok())
            .map(Self)
    }

    /// The server's port.
    pub(crate) fn port(&self) -> Option<u16> {
        self.field("port").as_deref().and_then(text::parse_port)
    }

    /// The payload as a link has it, over the transport called `network` and
    /// without the node's name.
    pub(crate) fn nameless(&self, network: &str) -> String {
        let Self(fields) = self;
        let mut fields = fields.clone();
        fields.remove("ps");
        fields.insert("net".to_owned(), network.into());
        Base64::encode(Value::Object(fields).to_string().as_bytes())
    }

    /// Whether the server's certificate is to be left unchecked.
    pub(crate) fn is_insecure(&self) -> bool {
        INSECURE
            .iter()
            .any(|key| self.field(key).as_deref().and_then(text::parse_flag) == Some(true))
    }

    /// The value of `key`, trimmed: a string, or a number or a boolean as
    /// some providers write them; `None` when it is blank or not there.
    pub(crate) fn field(&self, key: &str) -> Option<String> {
        let text = match self.0.get(key)? {
            Value::String(text) => text.trim().to_owned(),
            Value::Number(number) => number.to_string(),
            Value::Bool(flag) => flag.to_string(),
            Value::Null | Value::Array(_) | Value::Object(_) => return None,
        };
        Some(text).filter(|text| !text.is_empty())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fields_are_text_whatever_their_type() {
        // {"ps":" US 01 ","port":443,"tls":"","allowInsecure":true,"x":null}
        let uri = Uri::parse(
            "vmess://eyJwcyI6IiBVUyAwMSAiLCJwb3J0Ijo0NDMsInRscyI6IiIsImFsbG93SW5zZWN1cmUiOnRydWUsIngiOm51bGx9",
        )
        .unwrap();
        let payload = Payload::of(&uri).unwrap();
        assert_eq!(payload.field("ps").as_deref(), Some("US 01"));
        assert_eq!(payload.field("port").as_deref(), Some("443"));
        assert_eq!(payload.field("allowInsecure").as_deref(), Some("true"));
        for key in ["tls", "x", "add"] {
            assert_eq!(payload.field(key), None, "{key}");
        }
    }

    #[test]
    fn other_links_have_none() {
        for link in ["vmess://id@v.example:443", "ss://e30=", "vmess://W10="] {
            assert!(Payload::of(&Uri::parse(link).unwrap()).is_none(), "{link}");
        }
    }
}
