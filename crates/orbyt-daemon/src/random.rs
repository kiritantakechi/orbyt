//! Randomness from the kernel.

use std::io;

use rustix::rand::{GetRandomFlags, getrandom};

/// The kernel's randomness, which a daemon's ids and delays take. It has no
/// values; it names where the bytes come from.
#[derive(Debug)]
pub enum Random {}

impl Random {
    /// `N` random bytes.
    ///
    /// # Errors
    ///
    /// When the kernel gives fewer.
    pub fn bytes<const N: usize>() -> io::Result<[u8; N]> {
        let mut bytes = [0; N];
        let filled = getrandom(&mut bytes, GetRandomFlags::empty())?;
        if filled == N {
            Ok(bytes)
        } else {
            Err(io::Error::other("the kernel gave too few random bytes"))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bytes_are_as_many_as_asked() {
        assert_eq!(Random::bytes::<16>().unwrap().len(), 16);
    }
}
