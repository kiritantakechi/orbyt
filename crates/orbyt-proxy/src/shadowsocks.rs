//! A Shadowsocks link's parts, whichever of its forms it has: SIP002's, or the
//! legacy one, `method:password@host:port` in base64 as a whole.

use orbyt_daemon::Base64;

use crate::{
    nodes::{Unsupported, lacking},
    text,
    uri::{self, Uri},
};

/// The server a Shadowsocks link names, and how it is spoken to.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct Shadowsocks {
    /// The cipher, by its own name.
    pub(crate) method: String,
    /// The password, or for a cipher of 2022 its key in base64, or a chain of
    /// them.
    pub(crate) password: String,
    /// A name, or an address without brackets.
    pub(crate) host: String,
    pub(crate) port: u16,
}

impl Shadowsocks {
    /// The parts of `uri`.
    ///
    /// # Errors
    ///
    /// When one is missing, or the cipher cannot make a key of the password.
    pub(crate) fn of(uri: &Uri<'_>) -> Result<Self, Unsupported> {
        let (user, (host, port)) = match uri.encoded_body() {
            Some(body) => {
                let (user, address) = body
                    .rsplit_once('@')
                    .ok_or(Unsupported::Malformed("no server"))?;
                let address = format!("ss://{address}");
                let address = Uri::parse(&address).ok_or(Unsupported::Malformed("no server"))?;
                (uri::pair(user), server(&address)?)
            }
            None => (uri.user_pair(), server(uri)?),
        };
        let (method, password) = user.ok_or(Unsupported::Malformed("no method:password"))?;
        let method = match method.to_ascii_lowercase() {
            alias if alias == "chacha20-poly1305" => "chacha20-ietf-poly1305".to_owned(),
            alias if alias == "plain" => "none".to_owned(),
            method => method,
        };
        Ok(Self {
            password: secret(&method, password)?,
            method,
            host,
            port,
        })
    }
}

/// The server and the port `uri` names.
fn server(uri: &Uri<'_>) -> Result<(String, u16), Unsupported> {
    if uri.host().is_empty() {
        return Err(Unsupported::Malformed("no server"));
    }
    let port = uri.port().ok_or(Unsupported::Malformed("no port"))?;
    Ok((uri.host().to_owned(), port))
}

/// What `method` makes its key from: any password, or for a cipher of 2022 a
/// key of its length, or with AES a chain of them.
fn secret(method: &str, password: String) -> Result<String, Unsupported> {
    let length = match method {
        "none" => return Ok(password),
        "2022-blake3-aes-128-gcm" => 16,
        "2022-blake3-aes-256-gcm" | "2022-blake3-chacha20-poly1305" => 32,
        _ if password.is_empty() => return Err(Unsupported::Malformed("no password")),
        _ => return Ok(password),
    };
    let keys: Vec<String> = password
        .split(':')
        .map(|key| text::parse_key(key, length).map(|key| Base64::encode(&key)))
        .collect::<Option<_>>()
        .ok_or(Unsupported::Malformed(
            "a key of another length than its cipher's",
        ))?;
    if keys.len() > 1 && method == "2022-blake3-chacha20-poly1305" {
        return lacking(format!("chain of keys for {method}"));
    }
    Ok(keys.join(":"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parts(link: &str) -> Result<Shadowsocks, Unsupported> {
        Shadowsocks::of(&Uri::parse(link).unwrap())
    }

    #[test]
    fn forms_name_one_server() {
        let server = Shadowsocks {
            method: "aes-256-gcm".to_owned(),
            password: "p:w".to_owned(),
            host: "s.example".to_owned(),
            port: 8388,
        };
        for link in [
            "ss://AES-256-GCM:p%3Aw@s.example:8388/?plugin=x#n",
            // base64(aes-256-gcm:p:w)
            "ss://YWVzLTI1Ni1nY206cDp3@s.example:8388#n",
            // base64(aes-256-gcm:p:w@s.example:8388)
            "ss://YWVzLTI1Ni1nY206cDp3QHMuZXhhbXBsZTo4Mzg4#n",
        ] {
            assert_eq!(parts(link).as_ref(), Ok(&server), "{link}");
        }
    }

    #[test]
    fn keys_of_2022_have_their_cipher_s_length() {
        let password = |link: &str| parts(link).map(|parts| parts.password);
        // base64url(16 bytes), without padding, once and twice.
        assert_eq!(
            password("ss://2022-blake3-aes-128-gcm:-_v7-_v7-_v7-_v7-_v7-w@[2001:db8::1]:1"),
            Ok("+/v7+/v7+/v7+/v7+/v7+w==".to_owned())
        );
        assert_eq!(
            password(
                "ss://2022-blake3-aes-128-gcm:AAAAAAAAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAA@a.example:1"
            ),
            Ok("AAAAAAAAAAAAAAAAAAAAAA==:AAAAAAAAAAAAAAAAAAAAAA==".to_owned())
        );
        assert_eq!(
            password("ss://2022-blake3-aes-256-gcm:AAAAAAAAAAAAAAAAAAAAAA@a.example:1"),
            Err(Unsupported::Malformed(
                "a key of another length than its cipher's"
            ))
        );
    }
}
