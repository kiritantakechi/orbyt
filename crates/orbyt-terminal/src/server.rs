//! `orbyt.terminal` `ubus` object dispatcher and terminal session registry.
//!
//! `uhttpd-mod-ubus` validates each RPC call against the caller's LuCI ACLs and
//! injects `ubus_rpc_session`; every terminal session accepts calls only from
//! the LuCI session that opened it.

mod methods;
mod terminals;

use std::{collections::HashMap, ffi::OsString, io, path::PathBuf, pin::pin, time::Duration};

use compio::time::timeout;
use futures_channel::mpsc;
use futures_util::{FutureExt, SinkExt, StreamExt, future, select_biased};
use orbyt_daemon::{Random, Stop};

use self::{
    methods::{METHODS, command, owner, size},
    terminals::{Terminal, Terminals},
};
use crate::{
    pty::Size,
    session::{self, Command, Ended},
    ubus::{self, Bus, BusError, FormatError, Incoming, Invocation, Status, Table, Value},
};

/// Root `ubus` object name and prefix for per-session objects.
pub(crate) const OBJECT: &str = "orbyt.terminal";

/// Maximum concurrent terminal sessions permitted at once.
const MAX_TERMINALS: usize = 8;

/// Grace period allowed for open terminals to terminate on daemon shutdown.
const STOP_LIMIT: Duration = Duration::from_secs(5);

/// Channel capacity for session completion notifications.
const ENDED_CAPACITY: usize = MAX_TERMINALS;

/// Daemon runtime configuration.
#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct Config {
    /// Path to `ubusd`'s Unix domain socket.
    pub(crate) socket: PathBuf,
    /// Command and arguments executed in each newly opened PTY.
    pub(crate) command: Vec<OsString>,
}

/// Fatal failure terminating `orbyt-terminal`.
#[derive(Debug, thiserror::Error)]
pub(crate) enum ServeError {
    /// Connection to `ubusd` failed or closed.
    #[error("lost ubusd")]
    Bus(#[from] BusError),
    /// Signal handlers could not be installed.
    #[error("cannot catch the stop signals")]
    Signal(#[source] io::Error),
}

/// Registers [`OBJECT`] on `ubusd` and serves terminal sessions until `SIGTERM`
/// or `SIGINT`, closing all active sessions before returning.
///
/// # Errors
///
/// Returns [`ServeError`] if connecting to `ubusd`, registering [`OBJECT`],
/// installing signal handlers, or serving messages fails.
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

/// Pending `open` call awaiting `ADD_OBJECT` confirmation from `ubusd`.
#[derive(Debug)]
struct Opening {
    id: String,
    owner: Option<String>,
    size: Size,
    call: Invocation,
    object: Option<u32>,
}

/// Event waking the main `Server` loop.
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
    /// In-flight `ADD_OBJECT` requests keyed by `ubus` sequence number.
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
            Incoming::Invoke { call, args } if call.object == self.object => {
                self.call(call, args).await
            }
            Incoming::Invoke { call, .. } => self.reply(&call, None, Status::MethodNotFound).await,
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
                    // Ignore send errors when the session task is already exiting.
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

    async fn call(
        &mut self,
        call: Invocation,
        args: Result<Table, FormatError>,
    ) -> Result<(), BusError> {
        let args = match args {
            Ok(args) => args,
            Err(error) => {
                log::debug!(
                    "cannot decode arguments for call {:?}: {error}",
                    call.method
                );
                return self.reply(&call, None, Status::InvalidArgument).await;
            }
        };
        match call.method.as_str() {
            "open" => self.open(call, &args).await,
            "input" | "resize" | "ack" | "close" => self.forward(call, &args).await,
            _ => self.reply(&call, None, Status::MethodNotFound).await,
        }
    }

    fn next_open_seq(&mut self) -> u16 {
        loop {
            let seq = self.bus.next_seq();
            if !self.opening.contains_key(&seq) {
                return seq;
            }
        }
    }

    async fn open(&mut self, call: Invocation, args: &Table) -> Result<(), BusError> {
        let Some(size) = size(args) else {
            return self.reply(&call, None, Status::InvalidArgument).await;
        };
        if self.terminals.len() + self.opening.len() >= MAX_TERMINALS {
            return self.reply(&call, None, Status::NoMemory).await;
        }
        let id = match random_id() {
            Ok(id) => id,
            Err(error) => {
                log::warn!("cannot generate terminal ID: {error}");
                return self.reply(&call, None, Status::UnknownError).await;
            }
        };
        let seq = self.next_open_seq();
        let request =
            ubus::add_object(seq, &format!("{OBJECT}.{id}"), &[]).map_err(BusError::Encode)?;
        self.bus.send(request).await?;
        let owner = owner(args).map(str::to_owned);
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
            log::warn!("ubusd refused object for terminal {id} (status {status})");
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
                log::warn!("cannot start terminal session: {error}");
                self.remove_object(object).await?;
                self.reply(&call, None, Status::UnknownError).await
            }
        }
    }

    async fn forward(&mut self, call: Invocation, args: &Table) -> Result<(), BusError> {
        let mut commands = match self.owned_terminal(args) {
            Ok(terminal) => terminal.handle.commands.clone(),
            Err(status) => return self.reply(&call, None, status).await,
        };
        let (command, call) = match command(call, args) {
            Ok(command) => command,
            Err((call, status)) => return self.reply(&call, None, status).await,
        };
        // `Command::Input` carries `call` into the session task so the RPC
        // reply is sent only after the bytes reach the PTY master.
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

    /// Requests graceful closure of every active session within [`STOP_LIMIT`];
    /// `ubusd` removes registered objects automatically when the connection closes.
    async fn stop(&mut self) {
        let terminals = &mut self.terminals;
        let ended = &mut self.ended;
        let shutdown = async {
            for terminal in terminals.values_mut() {
                let _ending = terminal.handle.commands.send(Command::Close).await;
            }
            while !terminals.is_empty() {
                let Some(ended) = ended.next().await else {
                    return;
                };
                terminals.forget(ended.object).await;
            }
        };
        if timeout(STOP_LIMIT, shutdown).await.is_err() {
            log::warn!("{} terminals did not end in time", self.terminals.len());
            self.terminals.cancel_all().await;
        }
    }
}

/// Enqueues `command` onto `commands` with backpressure, returning `Err(command)`
/// if the session receiver has already closed.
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

/// Generates a 128-bit lowercase hexadecimal session identifier.
fn random_id() -> io::Result<String> {
    Random::bytes::<16>().map(|bytes| format!("{:032x}", u128::from_be_bytes(bytes)))
}
