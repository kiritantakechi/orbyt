//! Base64 (RFC 4648) as subscriptions and share links write it: the standard
//! alphabet or the URL-safe one, padded or not, broken into lines or not.

/// The text `encoded` holds; `None` when it is not base64, or not of a text.
pub(crate) fn decode_text(encoded: &str) -> Option<String> {
    String::from_utf8(decode(encoded)?).ok()
}

/// The bytes `text` holds, its ASCII whitespace ignored; `None` unless every
/// other character is a symbol and the length is one base64 can have.
fn decode(text: &str) -> Option<Vec<u8>> {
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
        .map(|&byte| sextet(byte))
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
    fn rfc_4648_vectors_decode() {
        let vectors = [
            ("", ""),
            ("Zg==", "f"),
            ("Zm8=", "fo"),
            ("Zm9v", "foo"),
            ("Zm9vYg==", "foob"),
            ("Zm9vYmE=", "fooba"),
            ("Zm9vYmFy", "foobar"),
        ];
        for (encoded, plain) in vectors {
            assert_eq!(decode(encoded).unwrap(), plain.as_bytes(), "{encoded:?}");
        }
    }

    #[test]
    fn padding_lines_and_url_safe_symbols_are_taken() {
        assert_eq!(decode("Zm9vYg").unwrap(), b"foob");
        assert_eq!(decode("Zm9v\nYmFy\r\n").unwrap(), b"foobar");
        assert_eq!(decode("-_8=").unwrap(), [0xfb, 0xff]);
        assert_eq!(decode("+/8=").unwrap(), [0xfb, 0xff]);
    }

    #[test]
    fn other_text_is_refused() {
        for text in ["Zm9v!", "Z", "Zm9vY===", "vless://x@y:1"] {
            assert!(decode(text).is_none(), "{text:?}");
        }
    }
}
