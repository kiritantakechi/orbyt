//! Cryptographically secure random bytes from the Linux kernel (`getrandom(2)`).

use std::io;

use rustix::{
    io::Errno,
    rand::{GetRandomFlags, getrandom},
};

/// Namespace for reading random bytes from the kernel CSPRNG.
#[derive(Debug)]
pub enum Random {}

impl Random {
    /// Fills and returns an array of `N` random bytes from the kernel.
    ///
    /// Retries automatically on `EINTR` and loops across partial reads when `N`
    /// exceeds a single `getrandom(2)` chunk.
    ///
    /// # Errors
    ///
    /// Returns an [`io::Error`] if `getrandom(2)` fails or returns zero bytes
    /// before filling the buffer.
    pub fn bytes<const N: usize>() -> io::Result<[u8; N]> {
        let mut bytes = [0; N];
        let mut filled = 0;
        while let Some(remaining) = bytes.get_mut(filled..) {
            if remaining.is_empty() {
                break;
            }
            match getrandom(remaining, GetRandomFlags::empty()) {
                Ok(0) => {
                    return Err(io::Error::other("the kernel returned zero random bytes"));
                }
                Ok(read) => filled += read,
                Err(Errno::INTR) => {}
                Err(error) => return Err(error.into()),
            }
        }
        Ok(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bytes_fills_small_empty_and_large_buffers() {
        assert_eq!(Random::bytes::<0>().unwrap(), []);
        assert_eq!(Random::bytes::<16>().unwrap().len(), 16);
        let large = Random::bytes::<512>().unwrap();
        assert_eq!(large.len(), 512);
        assert!(large.iter().any(|&byte| byte != 0));
    }
}
