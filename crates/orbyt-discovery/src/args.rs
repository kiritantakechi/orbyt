//! The command line: the interface, the name and workgroup announced on it,
//! and its addresses.

use std::{ffi::OsString, net::IpAddr};

use lexopt::{Arg, Parser, ValueExt as _};
use log::LevelFilter;
use orbyt_daemon::Sink;

use crate::host::{self, Host};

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
      --address IP       an address of the interface; repeat for each
      --syslog           log to the system log, not to standard error
  -v, --verbose          log debug records too
  -h, --help             print this help
  -V, --version          print the version

Exit status: 0 once stopped by SIGTERM or SIGINT, 1 on a failure,
2 on a usage error.

Example: orbyt-discovery --syslog --interface br-lan --hostname OpenWrt
         --workgroup WORKGROUP --address 10.0.0.1
";

/// What the command line asks for.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Request {
    /// Announce the router.
    Serve(HiArgs),
    /// Print the help.
    Help,
    /// Print the version.
    Version,
}

/// The arguments as parsed: one field per flag.
#[derive(Debug, Default)]
#[expect(
    clippy::struct_excessive_bools,
    reason = "one field per flag, as the parsed arguments are"
)]
struct LowArgs {
    interface: Option<String>,
    hostname: Option<String>,
    workgroup: Option<String>,
    addresses: Vec<IpAddr>,
    syslog: bool,
    verbose: bool,
    help: bool,
    version: bool,
}

/// The arguments resolved into what the daemon does.
#[derive(Debug, PartialEq, Eq)]
pub(crate) struct HiArgs {
    /// What is announced, and where.
    pub(crate) host: Host,
    /// Where records go.
    pub(crate) sink: Sink,
    /// Which records are kept.
    pub(crate) level: LevelFilter,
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
pub(crate) fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Request, UsageError> {
    let low = LowArgs::parse(Parser::from_args(args))?;
    if low.help {
        return Ok(Request::Help);
    }
    if low.version {
        return Ok(Request::Version);
    }
    let interface = low.interface.ok_or(UsageError::Missing("interface"))?;
    let name = low.hostname.ok_or(UsageError::Missing("hostname"))?;
    if !host::is_host_label(&name) {
        return Err(UsageError::Hostname(name));
    }
    let workgroup = low.workgroup.unwrap_or_else(|| WORKGROUP.to_owned());
    if !is_workgroup(&workgroup) {
        return Err(UsageError::Workgroup(workgroup));
    }
    if low.addresses.is_empty() {
        return Err(UsageError::Missing("address"));
    }
    Ok(Request::Serve(HiArgs {
        host: Host {
            interface,
            name,
            workgroup,
            addresses: low.addresses,
        },
        sink: if low.syslog {
            Sink::Syslog
        } else {
            Sink::Stderr
        },
        level: if low.verbose {
            LevelFilter::Debug
        } else {
            LevelFilter::Info
        },
    }))
}

/// Whether `name` is a NetBIOS workgroup that needs no escaping anywhere it
/// is sent.
fn is_workgroup(name: &str) -> bool {
    (1..=15).contains(&name.len())
        && name
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')
}

impl LowArgs {
    fn parse(mut parser: Parser) -> Result<Self, lexopt::Error> {
        let mut low = Self::default();
        while let Some(arg) = parser.next()? {
            match arg {
                Arg::Long("interface") => low.interface = Some(parser.value()?.string()?),
                Arg::Long("hostname") => low.hostname = Some(parser.value()?.string()?),
                Arg::Long("workgroup") => low.workgroup = Some(parser.value()?.string()?),
                Arg::Long("address") => low.addresses.push(parser.value()?.parse()?),
                Arg::Long("syslog") => low.syslog = true,
                Arg::Short('v') | Arg::Long("verbose") => low.verbose = true,
                Arg::Short('h') | Arg::Long("help") => low.help = true,
                Arg::Short('V') | Arg::Long("version") => low.version = true,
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

    fn parse_str(args: &[&str]) -> Result<Request, UsageError> {
        parse(args.iter().map(OsString::from))
    }

    fn serve(extra: &[&str]) -> HiArgs {
        let args: Vec<&str> = REQUIRED.iter().chain(extra).copied().collect();
        let Ok(Request::Serve(hi)) = parse_str(&args) else {
            panic!("{args:?} asks for no daemon");
        };
        hi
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
            serve(&[]).host,
            Host {
                interface: "br-lan".to_owned(),
                name: "OpenWrt".to_owned(),
                workgroup: WORKGROUP.to_owned(),
                addresses: vec![IpAddr::V4(Ipv4Addr::new(10, 0, 0, 1))],
            }
        );
    }

    #[test]
    fn defaults_log_info_to_standard_error() {
        let hi = serve(&[]);
        assert_eq!(hi.sink, Sink::Stderr);
        assert_eq!(hi.level, LevelFilter::Info);
    }

    #[test]
    fn address_flag_repeats() {
        assert_eq!(
            serve(&["--address", "fe80::1"]).host.addresses,
            [
                IpAddr::V4(Ipv4Addr::new(10, 0, 0, 1)),
                IpAddr::V6(Ipv6Addr::new(0xfe80, 0, 0, 0, 0, 0, 0, 1)),
            ]
        );
    }

    #[test]
    fn workgroup_flag_sets_the_workgroup() {
        assert_eq!(serve(&["--workgroup", "HOME"]).host.workgroup, "HOME");
    }

    #[test]
    fn syslog_and_verbose_flags_are_taken() {
        let hi = serve(&["--syslog", "-v"]);
        assert_eq!(hi.sink, Sink::Syslog);
        assert_eq!(hi.level, LevelFilter::Debug);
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
        assert!(matches!(usage_error(&args), UsageError::Hostname(_)));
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
