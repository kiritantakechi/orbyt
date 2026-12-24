//! What is announced: the router's name, its workgroup, and the addresses
//! of the LAN interface the share is on.

use std::{
    fmt,
    net::{IpAddr, Ipv4Addr, Ipv6Addr},
};

use crate::random;

/// The router as the LAN sees it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Host {
    /// The interface everything is announced on, and listened for.
    pub(crate) interface: String,
    /// The router's name.
    pub(crate) name: HostName,
    /// The SMB workgroup Windows groups the router under.
    pub(crate) workgroup: Workgroup,
    /// The addresses announced, IPv4 or unique local, which stay.
    pub(crate) addresses: Vec<IpAddr>,
}

impl Host {
    /// The IPv4 addresses announced.
    pub(crate) fn ipv4(&self) -> impl Iterator<Item = Ipv4Addr> {
        self.addresses.iter().filter_map(|address| match address {
            IpAddr::V4(address) => Some(*address),
            IpAddr::V6(_) => None,
        })
    }

    /// The IPv6 addresses announced.
    pub(crate) fn ipv6(&self) -> impl Iterator<Item = Ipv6Addr> {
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
            .chain(self.name.as_str().to_ascii_lowercase().bytes())
            .fold(OFFSET, |hash, byte| {
                (hash ^ u128::from(byte)).wrapping_mul(PRIME)
            });
        let versioned = (hash & !(0xf << 76) & !(0x3 << 62)) | (0x8 << 76) | (0x2 << 62);
        random::format_uuid(versioned.to_be_bytes())
    }
}

/// A host's name of one DNS label, of letters, digits and inner hyphens, as
/// it has to be for `<name>.local`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct HostName(String);

/// A NetBIOS workgroup of 1 to 15 letters, digits, hyphens or underscores,
/// which no message it is sent in has to escape.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Workgroup(String);

impl HostName {
    pub(crate) fn as_str(&self) -> &str {
        &self.0
    }
}

impl Workgroup {
    pub(crate) fn as_str(&self) -> &str {
        &self.0
    }
}

impl TryFrom<String> for HostName {
    /// The text refused.
    type Error = String;

    fn try_from(name: String) -> Result<Self, Self::Error> {
        let fits = (1..=63).contains(&name.len())
            && name
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
            && !name.starts_with('-')
            && !name.ends_with('-');
        if fits { Ok(Self(name)) } else { Err(name) }
    }
}

impl TryFrom<String> for Workgroup {
    /// The text refused.
    type Error = String;

    fn try_from(name: String) -> Result<Self, Self::Error> {
        let fits = (1..=15).contains(&name.len())
            && name
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_');
        if fits { Ok(Self(name)) } else { Err(name) }
    }
}

impl fmt::Display for HostName {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

impl fmt::Display for Workgroup {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn host_name(name: &str) -> Result<HostName, String> {
        HostName::try_from(name.to_owned())
    }

    fn workgroup(name: &str) -> Result<Workgroup, String> {
        Workgroup::try_from(name.to_owned())
    }

    fn host(name: &str) -> Host {
        Host {
            interface: "br-lan".to_owned(),
            name: host_name(name).unwrap(),
            workgroup: workgroup("WORKGROUP").unwrap(),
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
    fn host_name_takes_letters_digits_and_inner_hyphens() {
        assert_eq!(host_name("Orbyt-R4S").unwrap().as_str(), "Orbyt-R4S");
        for name in ["", "-orbyt", "orbyt-", "orbyt.lan", &"a".repeat(64)] {
            assert_eq!(host_name(name), Err(name.to_owned()));
        }
    }

    #[test]
    fn workgroup_takes_what_needs_no_escaping() {
        assert_eq!(workgroup("HOME_LAN-2").unwrap().as_str(), "HOME_LAN-2");
        for name in ["", "A<B", "WORK&GROUP", "SIXTEENLETTERSXX"] {
            assert_eq!(workgroup(name), Err(name.to_owned()));
        }
    }
}
