//! The `orbyt.terminal` object: it opens terminals for callers, passes
//! their calls on, and removes each terminal's object when it ends.
//!
//! uhttpd checks every call against the caller's LuCI session and adds the
//! session's id as `ubus_rpc_session`; a terminal answers only the session
//! that opened it.

use std::{
    collections::HashMap, ffi::OsString, fmt::Write as _, io, path::PathBuf, pin::pin,
    time::Duration,
};

use compio::time::timeout;
use futures_channel::mpsc;
use futures_util::{FutureExt, SinkExt, StreamExt, future, select_biased};
use orbyt_daemon::{Random, Stop};

use crate::{
    pty::Size,
    session::{self, Command, Ended, Handle},
    ubus::{self, ArgType, Bus, BusError, Incoming, Invocation, Method, Status, Table, Value},
};

/// The object callers call, and the prefix of each terminal's object.
pub(crate) const OBJECT: &str = "orbyt.terminal";

/// How many terminals run at once.
const MAX_TERMINALS: usize = 8;

/// The most bytes one call of `input` carries.
const MAX_INPUT: usize = 64 * 1024;

/// How long the terminals have to end once the daemon is asked to stop.
const STOP_LIMIT: Duration = Duration::from_secs(5);

/// How many ended sessions wait to be forgotten.
const ENDED_CAPACITY: usize = MAX_TERMINALS;

/// The argument uhttpd adds to every call: the caller's LuCI session.
const SESSION_ARG: &str = "ubus_rpc_session";

/// The methods of [`OBJECT`].
const METHODS: &[Method] = &[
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

/// What the daemon serves.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Config {
    /// ubusd's socket.
    pub(crate) socket: PathBuf,
    /// The command each terminal starts.
    pub(crate) command: Vec<OsString>,
}

/// Why the daemon stopped serving.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ServeError {
    /// The connection to ubusd failed.
    #[error("lost ubusd")]
    Bus(#[from] BusError),
    /// The stop signals cannot be caught.
    #[error("cannot catch the stop signals")]
    Signal(#[source] io::Error),
}

/// Serves [`OBJECT`] on ubusd until SIGTERM or SIGINT, then ends every
/// terminal.
///
/// # Errors
///
/// When ubusd cannot be reached or refuses the object, or the connection
/// fails while serving.
pub(crate) async fn serve(config: &Config) -> Result<(), ServeError> {
    let stop = pin!(Stop::requested().fuse());
    let mut bus = Bus::connect(&config.socket).await?;
    let object = bus.add_first_object(OBJECT, METHODS).await?;
    log::info!("serving {OBJECT}");
    let (ended_sender, ended) = mpsc::channel(ENDED_CAPACITY);
    let mut server = Server {
        bus,
        object,
        command: &config.command,
        terminals: Terminals::default(),
        opening: HashMap::new(),
        ended_sender,
        ended,
    };
    let outcome = server.run(stop).await;
    server.stop().await;
    outcome
}

/// A terminal, as the server knows it.
#[derive(Debug)]
struct Terminal {
    /// The LuCI session that opened it.
    owner: Option<String>,
    handle: Handle,
}

/// The open terminals, by id and by object, the two kept in step.
#[derive(Debug, Default)]
struct Terminals {
    by_id: HashMap<String, Terminal>,
    /// The id of each terminal's object.
    ids: HashMap<u32, String>,
}

impl Terminals {
    fn len(&self) -> usize {
        self.by_id.len()
    }

    fn is_empty(&self) -> bool {
        self.by_id.is_empty()
    }

    fn insert(&mut self, id: String, object: u32, terminal: Terminal) {
        self.ids.insert(object, id.clone());
        self.by_id.insert(id, terminal);
    }

    fn by_id_mut(&mut self, id: &str) -> Option<&mut Terminal> {
        self.by_id.get_mut(id)
    }

    fn by_object_mut(&mut self, object: u32) -> Option<&mut Terminal> {
        self.ids.get(&object).and_then(|id| self.by_id.get_mut(id))
    }

    fn values_mut(&mut self) -> impl Iterator<Item = &mut Terminal> {
        self.by_id.values_mut()
    }

    /// Removes the terminal of `object`, once its session has ended, and
    /// waits for the session's task to finish.
    async fn forget(&mut self, object: u32) {
        if let Some(terminal) = self
            .ids
            .remove(&object)
            .and_then(|id| self.by_id.remove(&id))
        {
            // Telling the server was the session's last act.
            _ = terminal.handle.task.await;
        }
    }
}

/// A terminal whose object ubusd is adding.
#[derive(Debug)]
struct Opening {
    id: String,
    owner: Option<String>,
    size: Size,
    call: Invocation,
    object: Option<u32>,
}

/// What woke the server.
#[derive(Debug)]
enum Event {
    Stop(io::Result<()>),
    Ended(Option<Ended>),
    Message(Result<Incoming, BusError>),
}

#[derive(Debug)]
struct Server<'a> {
    bus: Bus,
    object: u32,
    command: &'a [OsString],
    terminals: Terminals,
    /// The terminals being opened, by the sequence number of their request.
    opening: HashMap<u16, Opening>,
    ended_sender: mpsc::Sender<Ended>,
    ended: mpsc::Receiver<Ended>,
}

impl Server<'_> {
    async fn run(
        &mut self,
        mut stop: impl future::FusedFuture<Output = io::Result<()>> + Unpin,
    ) -> Result<(), ServeError> {
        loop {
            let event = select_biased! {
                stopped = stop => Event::Stop(stopped),
                ended = self.ended.next() => Event::Ended(ended),
                message = self.bus.next().fuse() => Event::Message(message),
            };
            match event {
                Event::Stop(stopped) => return stopped.map_err(ServeError::Signal),
                Event::Ended(ended) => {
                    if let Some(ended) = ended {
                        self.forget(ended).await?;
                    }
                }
                Event::Message(message) => self.handle(message?).await?,
            }
        }
    }

    async fn handle(&mut self, message: Incoming) -> Result<(), BusError> {
        match message {
            Incoming::Invoke(call) if call.object == self.object => self.call(call).await,
            Incoming::Invoke(call) => self.reply(&call, None, Status::MethodNotFound).await,
            Incoming::Data { seq, object } => {
                if let Some(opening) = self.opening.get_mut(&seq) {
                    opening.object = object;
                }
                Ok(())
            }
            Incoming::Status { seq, status } => match self.opening.remove(&seq) {
                Some(opening) => self.opened(opening, status).await,
                None => Ok(()),
            },
            Incoming::Subscribers { object, active } => {
                if let Some(terminal) = self.terminals.by_object_mut(object) {
                    // A session that is ending takes no more commands.
                    let _ending = terminal
                        .handle
                        .commands
                        .send(Command::Subscribed(active))
                        .await;
                }
                Ok(())
            }
            Incoming::Hello { .. } | Incoming::Ignored { .. } => {
                log::debug!("ignored {message:?}");
                Ok(())
            }
        }
    }

    async fn call(&mut self, call: Invocation) -> Result<(), BusError> {
        match call.method.as_str() {
            "open" => self.open(call).await,
            "input" | "resize" | "ack" | "close" => self.forward(call).await,
            _ => self.reply(&call, None, Status::MethodNotFound).await,
        }
    }

    async fn open(&mut self, call: Invocation) -> Result<(), BusError> {
        let Some(size) = size(&call.args) else {
            return self.reply(&call, None, Status::InvalidArgument).await;
        };
        if self.terminals.len() + self.opening.len() >= MAX_TERMINALS {
            return self.reply(&call, None, Status::NoMemory).await;
        }
        let id = match random_id() {
            Ok(id) => id,
            Err(error) => {
                log::warn!("cannot name a terminal: {error}");
                return self.reply(&call, None, Status::UnknownError).await;
            }
        };
        let seq = self.bus.next_seq();
        let request =
            ubus::add_object(seq, &format!("{OBJECT}.{id}"), &[]).map_err(BusError::Encode)?;
        self.bus.send(request).await?;
        let owner = owner(&call.args).map(str::to_owned);
        self.opening.insert(
            seq,
            Opening {
                id,
                owner,
                size,
                call,
                object: None,
            },
        );
        Ok(())
    }

    async fn opened(&mut self, opening: Opening, status: i32) -> Result<(), BusError> {
        let Opening {
            id,
            owner,
            size,
            call,
            object,
        } = opening;
        let Some(object) = object.filter(|_| status == 0) else {
            log::warn!("ubusd refused terminal {id}'s object (status {status})");
            return self.reply(&call, None, Status::UnknownError).await;
        };
        match session::start(
            object,
            size,
            self.command,
            self.bus.outbox(),
            self.ended_sender.clone(),
        ) {
            Ok(handle) => {
                log::info!("opened terminal {object:08x}");
                self.terminals
                    .insert(id.clone(), object, Terminal { owner, handle });
                let data = Table::default().with("id", Value::String(id));
                self.reply(&call, Some(&data), Status::Ok).await
            }
            Err(error) => {
                log::warn!("cannot start a terminal: {error}");
                self.remove_object(object).await?;
                self.reply(&call, None, Status::UnknownError).await
            }
        }
    }

    async fn forward(&mut self, call: Invocation) -> Result<(), BusError> {
        let mut commands = match self.owned_terminal(&call.args) {
            Ok(terminal) => terminal.handle.commands.clone(),
            Err(status) => return self.reply(&call, None, status).await,
        };
        let (command, call) = match command(call) {
            Ok(command) => command,
            Err((call, status)) => return self.reply(&call, None, status).await,
        };
        // The session answers an input itself, once it is written.
        match (deliver(&mut commands, command).await, call) {
            (Ok(()), Some(call)) => self.reply(&call, None, Status::Ok).await,
            (Err(Command::Input { call, .. }), _) | (Err(_), Some(call)) => {
                self.reply(&call, None, Status::NotFound).await
            }
            (Ok(()) | Err(_), None) => Ok(()),
        }
    }

    fn owned_terminal(&mut self, args: &Table) -> Result<&mut Terminal, Status> {
        let id = args
            .get("id")
            .and_then(Value::as_str)
            .ok_or(Status::InvalidArgument)?;
        let terminal = self.terminals.by_id_mut(id).ok_or(Status::NotFound)?;
        if terminal.owner.as_deref() == owner(args) {
            Ok(terminal)
        } else {
            Err(Status::PermissionDenied)
        }
    }

    async fn forget(&mut self, ended: Ended) -> Result<(), BusError> {
        self.terminals.forget(ended.object).await;
        self.remove_object(ended.object).await
    }

    async fn remove_object(&mut self, object: u32) -> Result<(), BusError> {
        let seq = self.bus.next_seq();
        self.bus
            .send(ubus::remove_object(seq, object).map_err(BusError::Encode)?)
            .await
    }

    async fn reply(
        &mut self,
        call: &Invocation,
        data: Option<&Table>,
        status: Status,
    ) -> Result<(), BusError> {
        self.bus.outbox().reply(call, data, status).await
    }

    /// Closes every terminal and waits, for a while, for them to end; ubusd
    /// removes the objects with the connection.
    async fn stop(&mut self) {
        for terminal in self.terminals.values_mut() {
            let _ending = terminal.handle.commands.send(Command::Close).await;
        }
        let terminals = &mut self.terminals;
        let ended = &mut self.ended;
        let all_ended = async {
            while !terminals.is_empty() {
                let Some(ended) = ended.next().await else {
                    return;
                };
                terminals.forget(ended.object).await;
            }
        };
        if timeout(STOP_LIMIT, all_ended).await.is_err() {
            log::warn!("{} terminals did not end in time", self.terminals.len());
        }
    }
}

/// The LuCI session a call came from, as uhttpd added it.
fn owner(args: &Table) -> Option<&str> {
    args.get(SESSION_ARG).and_then(Value::as_str)
}

/// The size a call asks for.
fn size(args: &Table) -> Option<Size> {
    let count = |name| args.get(name).and_then(Value::as_integer);
    Size::new(count("rows")?, count("cols")?)
}

/// The command a call of a terminal's method asks for, with the call when
/// the server answers it; or the call back with the status it gets.
fn command(call: Invocation) -> Result<(Command, Option<Invocation>), (Invocation, Status)> {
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

/// Queues `command` for a session, waiting while its queue is full, or gives
/// it back when the session has ended.
async fn deliver(commands: &mut mpsc::Sender<Command>, command: Command) -> Result<(), Command> {
    if future::poll_fn(|context| commands.poll_ready(context))
        .await
        .is_err()
    {
        return Err(command);
    }
    commands
        .try_send(command)
        .map_err(mpsc::TrySendError::into_inner)
}

/// 128 random bits in hexadecimal: a terminal's id, which names its object.
fn random_id() -> io::Result<String> {
    Ok(Random::bytes::<16>()?
        .iter()
        .fold(String::with_capacity(32), |mut id, byte| {
            // Writing to a String cannot fail.
            let _infallible = write!(id, "{byte:02x}");
            id
        }))
}
