//! The methods callers call, and what their arguments ask for.

use orbyt_daemon::Base64;

use crate::{
    pty::Size,
    session::Command,
    ubus::{ArgType, Invocation, Method, Status, Table, Value},
};

/// The most bytes one call of `input` carries.
const MAX_INPUT: usize = 64 * 1024;

/// The argument uhttpd adds to every call: the caller's LuCI session.
const SESSION_ARG: &str = "ubus_rpc_session";

/// The methods of [`OBJECT`](super::OBJECT).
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

/// The LuCI session a call came from, as uhttpd added it.
pub(super) fn owner(args: &Table) -> Option<&str> {
    args.get(SESSION_ARG).and_then(Value::as_str)
}

/// The size a call asks for.
pub(super) fn size(args: &Table) -> Option<Size> {
    let count = |name| args.get(name).and_then(Value::as_integer);
    Size::new(count("rows")?, count("cols")?)
}

/// The bytes of a call of `input`, which come in base64: a string of ubus's
/// is text and ends at a NUL, and a key or a mouse report may be neither.
fn input(args: &Table) -> Option<Vec<u8>> {
    args.get("data")
        .and_then(Value::as_str)
        .and_then(Base64::decode)
        .filter(|data| data.len() <= MAX_INPUT)
}

/// The command `call`, with `args`, asks a terminal for, with the call when
/// the server answers it; or the call back with the status it gets.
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
