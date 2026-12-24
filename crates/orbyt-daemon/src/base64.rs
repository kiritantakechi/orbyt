//! Base64 (RFC 4648).

use std::iter;

const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// Base64, the text that bytes take where only text goes, as on ubus and in a
/// link. It has no values; it names the two ways between them. It writes the
/// standard alphabet with padding, and reads what others write: that alphabet
/// or the URL-safe one, padded or not, broken into lines or not.
#[derive(Debug)]
pub enum Base64 {}

impl Base64 {
    /// `bytes` in base64.
    #[must_use]
    pub fn encode(bytes: &[u8]) -> String {
        let (triples, rest) = bytes.as_chunks::<3>();
        let mut encoded = String::with_capacity(bytes.len().div_ceil(3) * 4);
        for &triple in triples {
            push(&mut encoded, triple, 4);
        }
        match *rest {
            [a] => push(&mut encoded, [a, 0, 0], 2),
            [a, b] => push(&mut encoded, [a, b, 0], 3),
            _ => {}
        }
        encoded.extend(iter::repeat_n('=', (3 - bytes.len() % 3) % 3));
        encoded
    }

    /// The bytes `text` holds, its ASCII whitespace ignored; `None` unless
    /// every other character is a symbol and the length is one base64 can
    /// have.
    #[must_use]
    pub fn decode(text: &str) -> Option<Vec<u8>> {
        let symbols: Vec<u8> = text
            .bytes()
            .filter(|byte| !byte.is_ascii_whitespace())
            .collect();
        let data = symbols
            .strip_suffix(b"==")
            .or_else(|| symbols.strip_suffix(b"="))
            .unwrap_or(&symbols);
        if data.len() % 4 == 1 || symbols.len() - data.len() > (4 - data.len() % 4) % 4 {
            return None;
        }
        let sextets: Vec<u8> = data
            .iter()
            .map(|&symbol| sextet(symbol))
            .collect::<Option<_>>()?;
        let mut decoded = Vec::with_capacity(sextets.len() * 3 / 4);
        for chunk in sextets.chunks(4) {
            let bits = chunk
                .iter()
                .fold(0_u32, |bits, &sextet| (bits << 6) | u32::from(sextet))
                << (6 * (4 - chunk.len()));
            let bytes = bits.to_be_bytes();
            decoded.extend(bytes.iter().skip(1).take(chunk.len() - 1));
        }
        Some(decoded)
    }

    /// The text that `text` holds; `None` when it is not base64, or not of a
    /// text.
    #[must_use]
    pub fn decode_text(text: &str) -> Option<String> {
        String::from_utf8(Self::decode(text)?).ok()
    }
}

/// Pushes the first `count` symbols that encode `triple`.
fn push(encoded: &mut String, [a, b, c]: [u8; 3], count: usize) {
    let sextets = [
        a >> 2,
        (a & 0x03) << 4 | b >> 4,
        (b & 0x0f) << 2 | c >> 6,
        c & 0x3f,
    ];
    encoded.extend(
        sextets
            .iter()
            .take(count)
            .filter_map(|&sextet| ALPHABET.get(usize::from(sextet)))
            .map(|&symbol| char::from(symbol)),
    );
}

/// The value of one symbol, in either alphabet.
fn sextet(symbol: u8) -> Option<u8> {
    match symbol {
        b'A'..=b'Z' => Some(symbol - b'A'),
        b'a'..=b'z' => Some(symbol - b'a' + 26),
        b'0'..=b'9' => Some(symbol - b'0' + 52),
        b'+' | b'-' => Some(62),
        b'/' | b'_' => Some(63),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rfc_4648_vectors_go_both_ways() {
        let vectors = [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foob", "Zm9vYg=="),
            ("fooba", "Zm9vYmE="),
            ("foobar", "Zm9vYmFy"),
        ];
        for (plain, encoded) in vectors {
            assert_eq!(Base64::encode(plain.as_bytes()), encoded, "{plain:?}");
            assert_eq!(Base64::decode_text(encoded).as_deref(), Some(plain));
        }
    }

    #[test]
    fn every_byte_goes_both_ways() {
        let bytes: Vec<u8> = (0..=255).collect();
        assert_eq!(Base64::decode(&Base64::encode(&bytes)), Some(bytes));
    }

    #[test]
    fn padding_lines_and_url_safe_symbols_are_taken() {
        assert_eq!(Base64::decode("Zm9vYg").unwrap(), b"foob");
        assert_eq!(Base64::decode("Zm9v\nYmFy\r\n").unwrap(), b"foobar");
        assert_eq!(Base64::decode("-_8=").unwrap(), [0xfb, 0xff]);
        assert_eq!(Base64::decode("+/8=").unwrap(), [0xfb, 0xff]);
    }

    #[test]
    fn other_text_is_refused() {
        for text in ["Zm9v!", "Z", "Zm9vY===", "vless://x@y:1"] {
            assert_eq!(Base64::decode(text), None, "{text:?}");
        }
        assert_eq!(Base64::decode_text("/w=="), None);
    }
}
