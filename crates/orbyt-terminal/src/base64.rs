//! Base64 (RFC 4648, with padding), the form the terminal's output takes in
//! a notification: blobmsg strings, and the JSON uhttpd makes of them, carry
//! text, and a terminal's output is bytes.

const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/// `bytes` in base64.
pub(crate) fn encode(bytes: &[u8]) -> String {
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
    encoded.extend(std::iter::repeat_n('=', (3 - bytes.len() % 3) % 3));
    encoded
}

/// Pushes the first `count` characters that encode `triple`.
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rfc_4648_vectors_encode() {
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
            assert_eq!(encode(plain.as_bytes()), encoded, "{plain:?}");
        }
    }

    #[test]
    fn every_byte_encodes() {
        let bytes: Vec<u8> = (0..=255).collect();
        assert!(encode(&bytes).ends_with("/w=="));
    }
}
