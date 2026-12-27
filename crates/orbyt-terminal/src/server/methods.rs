//! `ubus` method signatures and argument extraction for `orbyt.terminal`.

use orbyt_daemon::Base64;

use crate::{
    pty::Size,
    session::Command,
    ubus::{ArgType, Invocation, Method, Status, Table, Value},
};

/// Maximum decoded byte length accepted in a single `input` RPC call.
const MAX_INPUT: usize = 64 * 1024;

/// Attribute name injected by `uhttpd-mod-ubus` carrying the caller's LuCI session ID.
const SESSION_ARG: &str = "ubus_rpc_session";

/// Registered method signatures advertised on [`OBJECT`](super::OBJECT).
pub(super) const METHODS: &[Method] = &[
    Method {
        name: "open",
        args: &[("rows", ArgType::Int32), ("cols", ArgType::Int32)],
    },
    Method {
        name: "input",
        args: &[("id", ArgType::String), ("data", ArgType::String)],
    },
    Method {
        name: "resize",
        args: &[
            ("id", ArgType::String),
            ("rows", ArgType::Int32),
            ("cols", ArgType::Int32),
        ],
    },
    Method {
        name: "ack",
        args: &[("id", ArgType::String), ("end", ArgType::Int64)],
    },
    Method {
        name: "close",
        args: &[("id", ArgType::String)],
    },
];

/// Extracts the caller's LuCI session ID injected by `uhttpd`, if present.
pub(super) fn owner(args: &Table) -> Option<&str> {
    args.get(SESSION_ARG).and_then(Value::as_str)
}

/// Parses and validates `rows` and `cols` from `args`.
pub(super) fn size(args: &Table) -> Option<Size> {
    let count = |name| args.get(name).and_then(Value::as_integer);
    Size::new(count("rows")?, count("cols")?)
}

/// Decodes Base64 `data` for an `input` call (`blobmsg` strings are UTF-8 and
/// NUL-terminated, whereas terminal input may contain arbitrary bytes).
fn input(args: &Table) -> Option<Vec<u8>> {
    args.get("data")
        .and_then(Value::as_str)
        .and_then(Base64::decode)
        .filter(|data| data.len() <= MAX_INPUT)
}

/// Translates an incoming RPC `call` and `args` into a session [`Command`],
/// returning `None` for the `Invocation` when the session task itself owns
/// sending the delayed reply (`input`).
pub(super) fn command(
    call: Invocation,
    args: &Table,
) -> Result<(Command, Option<Invocation>), (Invocation, Status)> {
    let command = match call.method.as_str() {
        "input" => match input(args) {
            Some(data) => return Ok((Command::Input { data, call }, None)),
            None => None,
        },
        "resize" => size(args).map(Command::Resize),
        "ack" => args
            .get("end")
            .and_then(Value::as_integer)
            .and_then(|end| u64::try_from(end).ok())
            .map(Command::Ack),
        "close" => Some(Command::Close),
        _ => return Err((call, Status::MethodNotFound)),
    };
    match command {
        Some(command) => Ok((command, Some(call))),
        None => Err((call, Status::InvalidArgument)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn owner_is_the_session_uhttpd_added() {
        let args = Table::default().with(SESSION_ARG, Value::String("abc".to_owned()));
        assert_eq!(owner(&args), Some("abc"));
        assert_eq!(owner(&Table::default()), None);
    }

    #[test]
    fn input_is_bytes_in_base64() {
        let data = |data: &str| Table::default().with("data", Value::String(data.to_owned()));
        assert_eq!(input(&data("YQDpcg==")), Some(b"a\0\xe9r".to_vec()));
        assert_eq!(input(&data("^C")), None);
        let most = Base64::encode(&vec![0; MAX_INPUT]);
        assert_eq!(input(&data(&most)).map(|data| data.len()), Some(MAX_INPUT));
        assert_eq!(input(&data(&Base64::encode(&vec![0; MAX_INPUT + 1]))), None);
    }

    #[test]
    fn size_needs_rows_and_cols() {
        let rows = Table::default().with("rows", Value::Int32(24));
        assert_eq!(size(&rows), None);
        assert_eq!(
            size(&rows.with("cols", Value::Int32(80))),
            Size::new(24, 80)
        );
    }
}
