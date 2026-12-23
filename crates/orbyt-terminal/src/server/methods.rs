//! The methods callers call, and what their arguments ask for.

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

/// The command a call of a terminal's method asks for, with the call when
/// the server answers it; or the call back with the status it gets.
pub(super) fn command(
    call: Invocation,
) -> Result<(Command, Option<Invocation>), (Invocation, Status)> {
    let command = match call.method.as_str() {
        "input" => match call.args.get("data").and_then(Value::as_str) {
            Some(data) if data.len() <= MAX_INPUT => {
                let data = data.as_bytes().to_vec();
                return Ok((Command::Input { data, call }, None));
            }
            Some(_) | None => None,
        },
        "resize" => size(&call.args).map(Command::Resize),
        "ack" => call
            .args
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
    fn size_needs_rows_and_cols() {
        let rows = Table::default().with("rows", Value::Int32(24));
        assert_eq!(size(&rows), None);
        assert_eq!(
            size(&rows.with("cols", Value::Int32(80))),
            Size::new(24, 80)
        );
    }
}
