//! What is announced: the router's name, its workgroup, and the addresses
//! of the LAN interface the share is on.

use std::net::{IpAddr, Ipv4Addr, Ipv6Addr};

use crate::random;

/// The router as the LAN sees it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Host {
    /// The interface everything is announced on, and listened for.
    pub(crate) interface: String,
    /// The router's name: one DNS label.
    pub(crate) name: String,
    /// The SMB workgroup Windows groups the router under.
    pub(crate) workgroup: String,
    /// The interface's addresses.
    pub(crate) addresses: Vec<IpAddr>,
}

impl Host {
    /// The interface's IPv4 addresses.
    pub(crate) fn ipv4(&self) -> impl Iterator<Item = Ipv4Addr> + '_ {
        self.addresses.iter().filter_map(|address| match address {
            IpAddr::V4(address) => Some(*address),
            IpAddr::V6(_) => None,
        })
    }

    /// The interface's IPv6 addresses.
    pub(crate) fn ipv6(&self) -> impl Iterator<Item = Ipv6Addr> + '_ {
        self.addresses.iter().filter_map(|address| match address {
            IpAddr::V4(_) => None,
            IpAddr::V6(address) => Some(*address),
        })
    }

    /// The router's WS-Discovery endpoint: a UUID that its name alone
    /// decides, so Windows knows it again after a restart. Version 8 (RFC
    /// 9562's custom version), from FNV-1a over the name.
    pub(crate) fn endpoint(&self) -> String {
        const OFFSET: u128 = 0x6c62_272e_07bb_0142_62b8_2175_6295_c58d;
        const PRIME: u128 = 0x0000_0000_0100_0000_0000_0000_0000_013b;
        let hash = "orbyt-discovery:"
            .bytes()
            .chain(self.name.to_ascii_lowercase().bytes())
            .fold(OFFSET, |hash, byte| {
                (hash ^ u128::from(byte)).wrapping_mul(PRIME)
            });
        let versioned = (hash & !(0xf << 76) & !(0x3 << 62)) | (0x8 << 76) | (0x2 << 62);
        random::format_uuid(versioned.to_be_bytes())
    }
}

/// Whether `name` is one DNS label of letters, digits and inner hyphens,
/// which a host name must be to be `name.local`.
pub(crate) fn is_host_label(name: &str) -> bool {
    (1..=63).contains(&name.len())
        && name
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
        && !name.starts_with('-')
        && !name.ends_with('-')
}

#[cfg(test)]
mod tests {
    use super::*;

    fn host(name: &str) -> Host {
        Host {
            interface: "br-lan".to_owned(),
            name: name.to_owned(),
            workgroup: "WORKGROUP".to_owned(),
            addresses: vec!["10.0.0.1".parse().unwrap(), "fd00::1".parse().unwrap()],
        }
    }

    #[test]
    fn endpoint_follows_the_name_alone() {
        assert_eq!(host("Orbyt").endpoint(), host("orbyt").endpoint());
        assert_ne!(host("Orbyt").endpoint(), host("Other").endpoint());
    }

    #[test]
    fn endpoint_is_version_8() {
        let endpoint = host("Orbyt").endpoint();
        assert_eq!(endpoint.chars().nth(14), Some('8'));
        assert!(matches!(
            endpoint.chars().nth(19),
            Some('8' | '9' | 'a' | 'b')
        ));
    }

    #[test]
    fn addresses_split_by_family() {
        let host = host("Orbyt");
        assert_eq!(
            host.ipv4().collect::<Vec<_>>(),
            [Ipv4Addr::new(10, 0, 0, 1)]
        );
        assert_eq!(host.ipv6().count(), 1);
    }

    #[test]
    fn host_label_takes_letters_digits_and_inner_hyphens() {
        assert!(is_host_label("Orbyt-R4S"));
        assert!(!is_host_label(""));
        assert!(!is_host_label("-orbyt"));
        assert!(!is_host_label("orbyt.lan"));
        assert!(!is_host_label(&"a".repeat(64)));
    }
}
