//! Randomness from the kernel: message ids, and the delays that keep
//! responders on a link from answering at once.

use std::{io, ops::Range, time::Duration};

use rustix::rand::{GetRandomFlags, getrandom};

/// `N` random bytes.
///
/// # Errors
///
/// When the kernel gives fewer.
pub(crate) fn bytes<const N: usize>() -> io::Result<[u8; N]> {
    let mut bytes = [0; N];
    let filled = getrandom(&mut bytes, GetRandomFlags::empty())?;
    if filled == N {
        Ok(bytes)
    } else {
        Err(io::Error::other("the kernel gave too few random bytes"))
    }
}

/// A random delay in `range`, or its start when the kernel gives no
/// randomness: a delay spreads answers out, and an early one is still
/// correct.
pub(crate) fn delay(range: Range<Duration>) -> Duration {
    let span = range.end.saturating_sub(range.start);
    let Ok(span_ms) = u64::try_from(span.as_millis()) else {
        return range.start;
    };
    let offset = bytes::<8>()
        .map(u64::from_be_bytes)
        .map_or(0, |random| random % span_ms.max(1));
    range.start + Duration::from_millis(offset)
}

/// A random UUID (version 4), for a message's id.
///
/// # Errors
///
/// When the kernel gives no randomness.
pub(crate) fn uuid() -> io::Result<String> {
    let mut bytes = bytes::<16>()?;
    if let Some(version) = bytes.get_mut(6) {
        *version = (*version & 0x0f) | 0x40;
    }
    if let Some(variant) = bytes.get_mut(8) {
        *variant = (*variant & 0x3f) | 0x80;
    }
    Ok(format_uuid(bytes))
}

/// `bytes` as a UUID's text: 8-4-4-4-12 hexadecimal digits.
pub(crate) fn format_uuid(bytes: [u8; 16]) -> String {
    let hex = u128::from_be_bytes(bytes);
    format!(
        "{:08x}-{:04x}-{:04x}-{:04x}-{:012x}",
        hex >> 96,
        (hex >> 80) & 0xffff,
        (hex >> 64) & 0xffff,
        (hex >> 48) & 0xffff,
        hex & 0xffff_ffff_ffff
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn delay_stays_in_its_range() {
        for _ in 0..100 {
            let delay = delay(Duration::from_millis(20)..Duration::from_millis(120));
            assert!((Duration::from_millis(20)..Duration::from_millis(120)).contains(&delay));
        }
    }

    #[test]
    fn uuid_is_version_4() {
        let uuid = uuid().unwrap();
        assert_eq!(uuid.len(), 36);
        assert_eq!(uuid.chars().nth(14), Some('4'));
        assert!(matches!(uuid.chars().nth(19), Some('8' | '9' | 'a' | 'b')));
    }

    #[test]
    fn uuid_text_is_grouped() {
        let bytes = 0x0011_2233_4455_6677_8899_aabb_ccdd_eeff_u128.to_be_bytes();
        assert_eq!(format_uuid(bytes), "00112233-4455-6677-8899-aabbccddeeff");
    }
}
