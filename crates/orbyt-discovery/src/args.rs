//! The command line: the interface, and the name, the workgroup and the
//! addresses announced on it.

use std::{ffi::OsString, net::IpAddr};

use lexopt::{Arg, Parser, ValueExt as _};
use orbyt_daemon::{Flags, Request};

use crate::host::{Host, HostName, Workgroup};

/// The workgroup Windows puts a share in unless told otherwise.
const WORKGROUP: &str = "WORKGROUP";

/// What `--help` prints.
pub(crate) const HELP: &str = "\
orbyt-discovery: announces the router's file share on one interface, to
Windows by WS-Discovery and to Apple devices by mDNS/DNS-SD.

Usage: orbyt-discovery [OPTIONS] --interface NAME --hostname NAME --address IP...

Options:
      --interface NAME   the interface to announce on, as br-lan
      --hostname NAME    the router's name: one DNS label, as OpenWrt
      --workgroup NAME   the SMB workgroup [default: WORKGROUP]
      --address IP       an address of the interface to announce, IPv4 or
                         unique local; repeat for each
      --syslog           log to the system log, not to standard error
  -v, --verbose          log debug records too
  -h, --help             print this help
  -V, --version          print the version

Exit status: 0 once stopped by SIGTERM or SIGINT, 1 on a failure,
2 on a usage error.

Example: orbyt-discovery --syslog --interface br-lan --hostname OpenWrt
         --workgroup WORKGROUP --address 10.0.0.1
";

/// The daemon's own flags, as parsed: one field per flag, beside the flags
/// every daemon takes.
#[derive(Debug, Default)]
struct LowArgs {
    flags: Flags,
    interface: Option<String>,
    hostname: Option<String>,
    workgroup: Option<String>,
    addresses: Vec<IpAddr>,
}

/// Why the command line is wrong.
#[derive(Debug, thiserror::Error)]
pub(crate) enum UsageError {
    /// A flag is unknown, lacks its value, or its value is no address.
    #[error(transparent)]
    Flag(#[from] lexopt::Error),
    /// A flag every run needs is missing.
    #[error("--{0} is missing")]
    Missing(&'static str),
    /// The host name is no DNS label.
    #[error("--hostname {0:?} is not one label of letters, digits and inner hyphens")]
    Hostname(String),
    /// The workgroup is empty, longer than NetBIOS allows, or holds a
    /// character an XML attribute or a DNS label would have to escape.
    #[error("--workgroup {0:?} is not 1 to 15 letters, digits, hyphens or underscores")]
    Workgroup(String),
}

/// Reads `args`, which follow the program's name.
///
/// # Errors
///
/// When a flag is unknown or lacks its value, a flag every run needs is
/// missing, or a name is not one the LAN can be told.
pub(crate) fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Request<Host>, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    low.flags.request(|| {
        let interface = low.interface.ok_or(UsageError::Missing("interface"))?;
        let name = low.hostname.ok_or(UsageError::Missing("hostname"))?;
        let name = HostName::try_from(name).map_err(UsageError::Hostname)?;
        let workgroup = low.workgroup.unwrap_or_else(|| WORKGROUP.to_owned());
        let workgroup = Workgroup::try_from(workgroup).map_err(UsageError::Workgroup)?;
        if low.addresses.is_empty() {
            return Err(UsageError::Missing("address"));
        }
        Ok(Host {
            interface,
            name,
            workgroup,
            addresses: low.addresses,
        })
    })
}

impl LowArgs {
    fn parse(mut parser: Parser) -> Result<Self, lexopt::Error> {
        let mut low = Self::default();
        while let Some(arg) = parser.next()? {
            if low.flags.take(&arg) {
                continue;
            }
            match arg {
                Arg::Long("interface") => low.interface = Some(parser.value()?.string()?),
                Arg::Long("hostname") => low.hostname = Some(parser.value()?.string()?),
                Arg::Long("workgroup") => low.workgroup = Some(parser.value()?.string()?),
                Arg::Long("address") => low.addresses.push(parser.value()?.parse()?),
                Arg::Short(_) | Arg::Long(_) | Arg::Value(_) => return Err(arg.unexpected()),
            }
        }
        Ok(low)
    }
}

#[cfg(test)]
mod tests {
    use std::net::{Ipv4Addr, Ipv6Addr};

    use super::*;

    const REQUIRED: [&str; 6] = [
        "--interface",
        "br-lan",
        "--hostname",
        "OpenWrt",
        "--address",
        "10.0.0.1",
    ];

    fn parse_str(args: &[&str]) -> Result<Request<Host>, UsageError> {
        parse(args.iter().map(OsString::from))
    }

    /// What the required flags and `extra` ask for.
    fn serve(extra: &[&str]) -> Request<Host> {
        let args: Vec<&str> = REQUIRED.iter().chain(extra).copied().collect();
        parse_str(&args).unwrap()
    }

    fn host(extra: &[&str]) -> Host {
        let Request::Serve { settings, .. } = serve(extra) else {
            panic!("{extra:?} asks for no daemon");
        };
        settings
    }

    fn usage_error(args: &[&str]) -> UsageError {
        let Err(error) = parse_str(args) else {
            panic!("{args:?} is taken");
        };
        error
    }

    #[test]
    fn required_flags_make_the_host() {
        assert_eq!(
            host(&[]),
            Host {
                interface: "br-lan".to_owned(),
                name: HostName::try_from("OpenWrt".to_owned()).unwrap(),
                workgroup: Workgroup::try_from(WORKGROUP.to_owned()).unwrap(),
                addresses: vec![IpAddr::V4(Ipv4Addr::new(10, 0, 0, 1))],
            }
        );
    }

    #[test]
    fn address_flag_repeats() {
        assert_eq!(
            host(&["--address", "fd00::1"]).addresses,
            [
                IpAddr::V4(Ipv4Addr::new(10, 0, 0, 1)),
                IpAddr::V6(Ipv6Addr::new(0xfd00, 0, 0, 0, 0, 0, 0, 1)),
            ]
        );
    }

    #[test]
    fn workgroup_flag_sets_the_workgroup() {
        assert_eq!(host(&["--workgroup", "HOME"]).workgroup.as_str(), "HOME");
    }

    #[test]
    fn common_flags_mix_with_the_daemon_s_own() {
        let Request::Serve { logging, settings } = serve(&["--syslog", "-v"]) else {
            panic!("the common flags ask for no daemon");
        };
        let Request::Serve {
            logging: default, ..
        } = serve(&[])
        else {
            panic!("the required flags ask for no daemon");
        };
        assert_ne!(logging, default);
        assert_eq!(settings, host(&[]));
    }

    #[test]
    fn help_and_version_need_nothing_else() {
        assert_eq!(parse_str(&["--help"]).unwrap(), Request::Help);
        assert_eq!(parse_str(&["-V"]).unwrap(), Request::Version);
    }

    #[test]
    fn each_required_flag_is_required() {
        for (flag, name) in [
            ("--interface", "interface"),
            ("--hostname", "hostname"),
            ("--address", "address"),
        ] {
            let args: Vec<&str> = REQUIRED
                .chunks(2)
                .filter(|pair| pair.first() != Some(&flag))
                .flatten()
                .copied()
                .collect();
            assert!(
                matches!(usage_error(&args), UsageError::Missing(missing) if missing == name),
                "without {flag}"
            );
        }
    }

    #[test]
    fn hostname_must_be_one_label() {
        let mut args = REQUIRED;
        args[3] = "router.lan";
        assert!(matches!(usage_error(&args), UsageError::Hostname(name) if name == "router.lan"));
    }

    #[test]
    fn workgroup_must_need_no_escaping() {
        for workgroup in ["", "A<B", "SIXTEEN-LETTERS!", "SIXTEENLETTERSXX"] {
            let args: Vec<&str> = REQUIRED
                .iter()
                .copied()
                .chain(["--workgroup", workgroup])
                .collect();
            assert!(
                matches!(usage_error(&args), UsageError::Workgroup(_)),
                "{workgroup:?}"
            );
        }
    }

    #[test]
    fn address_must_be_an_address() {
        assert!(matches!(
            usage_error(&["--address", "lan"]),
            UsageError::Flag(_)
        ));
    }

    #[test]
    fn stray_value_is_a_usage_error() {
        assert!(matches!(usage_error(&["br-lan"]), UsageError::Flag(_)));
    }
}
