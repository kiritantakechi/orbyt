//! One terminal: the shell on its pseudo-terminal, its output notified to
//! the subscribers of its object, its input from calls.
//!
//! Output is read only while the object has a subscriber and the page has
//! acknowledged all but a window of it, so a page that stops reading stops
//! the shell rather than filling uhttpd's buffers.

mod state;

use std::{
    io,
    os::fd::OwnedFd,
    process::ExitStatus,
    rc::Rc,
    time::{Duration, Instant},
};

use compio::{
    BufResult,
    io::{AsyncRead, AsyncWriteExt},
    process::Child,
    runtime::{JoinHandle, fd::AsyncFd, spawn},
    time::{sleep_until, timeout},
};
use futures_channel::mpsc;
use futures_util::{FutureExt, SinkExt, StreamExt, select_biased};
use orbyt_daemon::{Base64, OptionFutureExt as _};
use rustix::process::{Pid, Signal};

use self::state::{Due, End, State};
use crate::{
    pty::{self, Pty, Size},
    ubus::{BusError, Invocation, Outbox, Status, Table, Value},
};

/// How many bytes one read of the terminal takes.
const CHUNK: usize = 4096;

/// How long a shell has to exit once its terminal hung up.
const HANGUP_LIMIT: Duration = Duration::from_secs(3);

/// How many calls of the server wait for the session.
const COMMAND_CAPACITY: usize = 8;

/// How many inputs wait to be written.
const INPUT_CAPACITY: usize = 4;

/// How many reads wait to be sent.
const OUTPUT_CAPACITY: usize = 2;

/// What the server asks of a session.
#[derive(Debug)]
pub(crate) enum Command {
    /// The object gained its first subscriber, or lost its last.
    Subscribed(bool),
    /// Bytes for the shell; the session replies to `call` once they are
    /// written, so a page that waits for the reply never sends ahead.
    Input {
        /// The bytes.
        data: Vec<u8>,
        /// The call that carried them.
        call: Invocation,
    },
    /// The page's terminal changed size.
    Resize(Size),
    /// The page has taken the output up to here.
    Ack(u64),
    /// The page is done with the terminal.
    Close,
}

/// A session that ended, for the server to forget.
#[derive(Debug)]
pub(crate) struct Ended {
    /// The session's object.
    pub(crate) object: u32,
}

/// A running session, as the server holds it.
#[derive(Debug)]
pub(crate) struct Handle {
    /// Where the server's calls go.
    pub(crate) commands: mpsc::Sender<Command>,
    /// The session's task.
    pub(crate) task: JoinHandle<()>,
}

/// Starts `command` on a pseudo-terminal of `size` and serves it as
/// `object`. The session tells `ended` when it is over.
///
/// # Errors
///
/// When the pseudo-terminal cannot be opened or `command` cannot start.
pub(crate) fn start(
    object: u32,
    size: Size,
    command: &[std::ffi::OsString],
    outbox: Outbox,
    ended: mpsc::Sender<Ended>,
) -> io::Result<Handle> {
    let (master, child) = Pty::open(size)?.spawn(command)?;
    let master = Rc::new(AsyncFd::new(master)?);
    let (commands, receiver) = mpsc::channel(COMMAND_CAPACITY);
    let task = spawn(run(object, master, child, outbox, receiver, ended));
    Ok(Handle { commands, task })
}

/// What woke the session.
#[derive(Debug)]
enum Event {
    Command(Option<Command>),
    Output(Option<io::Result<Vec<u8>>>),
    Exited(Result<io::Result<ExitStatus>, compio::runtime::JoinError>),
    Timer,
}

async fn run(
    object: u32,
    master: Rc<AsyncFd<OwnedFd>>,
    child: Child,
    outbox: Outbox,
    mut commands: mpsc::Receiver<Command>,
    mut ended: mpsc::Sender<Ended>,
) {
    let pid = i32::try_from(child.id()).ok().and_then(Pid::from_raw);
    let mut exit = spawn(child.wait());
    let (output_sender, mut output) = mpsc::channel(OUTPUT_CAPACITY);
    let (input, inputs) = mpsc::channel(INPUT_CAPACITY);
    let reader = spawn(read_output(Rc::clone(&master), output_sender));
    let writer = spawn(write_input(Rc::clone(&master), inputs, outbox.clone()));
    let mut session = Session {
        object,
        master: Rc::clone(&master),
        outbox,
        input,
        state: State::new(Instant::now()),
    };
    let end = session.serve(&mut commands, &mut output, &mut exit).await;
    // Nothing is read or written from here on: the master closes with the
    // last of its owners, and the kernel hangs up the shell's terminal.
    let mut outbox = session.into_outbox();
    drop(commands);
    _ = reader.cancel().await;
    _ = writer.cancel().await;
    drop(master);
    let code = match end {
        End::Exited(code) => code,
        End::Running => stop(pid, &mut exit).await,
    };
    log::info!("terminal {object:08x} ended with status {code}");
    let report = Table::default().with("code", Value::Int32(code));
    if let Err(error) = outbox.notify(object, "exit", &report).await {
        log::debug!("exit of terminal {object:08x} not notified: {error}");
    }
    // A server that is gone has nothing left to forget.
    let _gone = ended.send(Ended { object }).await;
}

/// Hangs up on the shell whose process group is `pid`, kills it if it does
/// not exit in time, and returns its code.
async fn stop(pid: Option<Pid>, exit: &mut JoinHandle<io::Result<ExitStatus>>) -> i32 {
    signal(pid, Signal::HUP);
    let status = if let Ok(status) = timeout(HANGUP_LIMIT, &mut *exit).await {
        status
    } else {
        signal(pid, Signal::KILL);
        exit.await
    };
    status.ok().and_then(Result::ok).map_or(-1, pty::exit_code)
}

/// Sends `signal` to the process group `pid` leads. A group that is already
/// gone needs no signal.
fn signal(pid: Option<Pid>, signal: Signal) {
    if let Some(pid) = pid
        && let Err(error) = rustix::process::kill_process_group(pid, signal)
        && error != rustix::io::Errno::SRCH
    {
        log::warn!("cannot signal the shell's group {pid:?}: {error}");
    }
}

/// A session while its shell runs.
#[derive(Debug)]
struct Session {
    object: u32,
    master: Rc<AsyncFd<OwnedFd>>,
    outbox: Outbox,
    input: mpsc::Sender<(Vec<u8>, Invocation)>,
    state: State,
}

impl Session {
    async fn serve(
        &mut self,
        commands: &mut mpsc::Receiver<Command>,
        output: &mut mpsc::Receiver<io::Result<Vec<u8>>>,
        exit: &mut JoinHandle<io::Result<ExitStatus>>,
    ) -> End {
        loop {
            let reading = self.state.is_reading();
            let waiting = self.state.is_running();
            let due = self.state.next_due();
            let event = select_biased! {
                command = commands.next() => Event::Command(command),
                status = waiting.then_some(&mut *exit).or_pending().fuse() => Event::Exited(status),
                read = reading.then_some(output.next()).or_pending().fuse() => Event::Output(read),
                () = due.map(sleep_until).or_pending().fuse() => Event::Timer,
            };
            let outcome = match event {
                Event::Command(command) => self.command(command).await,
                Event::Output(read) => self.output(read).await,
                Event::Exited(status) => Ok(self.exited(status)),
                Event::Timer => self.timer().await,
            };
            match outcome {
                Ok(None) => {}
                Ok(Some(end)) => return end,
                Err(error) => {
                    log::warn!("terminal {:08x} lost ubusd: {error}", self.object);
                    return self.state.end();
                }
            }
        }
    }

    async fn command(&mut self, command: Option<Command>) -> Result<Option<End>, BusError> {
        match command {
            Some(Command::Subscribed(active)) => self.state.subscribed(active, Instant::now()),
            Some(Command::Input { data, call }) => {
                if let Err(refused) = self.input.try_send((data, call)) {
                    let status = if refused.is_full() {
                        Status::Timeout
                    } else {
                        Status::UnknownError
                    };
                    let (_, call) = refused.into_inner();
                    self.outbox.reply(&call, None, status).await?;
                }
            }
            Some(Command::Resize(size)) => {
                if let Err(error) = pty::resize(&*self.master, size) {
                    log::warn!("cannot resize terminal {:08x}: {error}", self.object);
                }
            }
            Some(Command::Ack(end)) => self.state.acknowledged(end),
            Some(Command::Close) | None => return Ok(Some(self.state.end())),
        }
        Ok(None)
    }

    async fn output(&mut self, read: Option<io::Result<Vec<u8>>>) -> Result<Option<End>, BusError> {
        match read {
            Some(Ok(bytes)) => {
                let end = self.state.sent(bytes.len(), Instant::now());
                let data = position(end).with("data", Value::String(Base64::encode(&bytes)));
                self.outbox.notify(self.object, "output", &data).await?;
                Ok(None)
            }
            Some(Err(error)) => {
                // EIO is how a master learns that every end of its slave is
                // closed: the shell is gone or going.
                if error.raw_os_error() != Some(rustix::io::Errno::IO.raw_os_error()) {
                    log::warn!("cannot read terminal {:08x}: {error}", self.object);
                }
                Ok(self.state.closed(Instant::now()))
            }
            None => Ok(self.state.closed(Instant::now())),
        }
    }

    fn exited(
        &mut self,
        status: Result<io::Result<ExitStatus>, compio::runtime::JoinError>,
    ) -> Option<End> {
        let code = match status {
            Ok(Ok(status)) => pty::exit_code(status),
            Ok(Err(error)) => {
                log::warn!(
                    "cannot wait for terminal {:08x}'s shell: {error}",
                    self.object
                );
                -1
            }
            Err(error) => {
                log::warn!("lost terminal {:08x}'s shell: {error}", self.object);
                -1
            }
        };
        self.state.exited(code, Instant::now())
    }

    async fn timer(&mut self) -> Result<Option<End>, BusError> {
        match self.state.pop_due(Instant::now()) {
            Some(Due::End(end)) => return Ok(Some(end)),
            Some(Due::Ping(end)) => {
                self.outbox
                    .notify(self.object, "ping", &position(end))
                    .await?;
            }
            None => {}
        }
        Ok(None)
    }

    /// The session's outbox; the rest, its master among them, is dropped.
    fn into_outbox(self) -> Outbox {
        self.outbox
    }
}

/// Where a terminal's output is: at `end` bytes, which its page acknowledges
/// as it is once it has drawn what came before.
fn position(end: u64) -> Table {
    Table::default().with("end", Value::Int64(i64::try_from(end).unwrap_or(i64::MAX)))
}

async fn read_output(master: Rc<AsyncFd<OwnedFd>>, mut output: mpsc::Sender<io::Result<Vec<u8>>>) {
    loop {
        let mut fd = &*master;
        let BufResult(read, buffer) = fd.read(Vec::with_capacity(CHUNK)).await;
        let (item, last) = match read {
            Ok(0) => return,
            Ok(_) => (Ok(buffer), false),
            Err(error) => (Err(error), true),
        };
        if output.send(item).await.is_err() || last {
            return;
        }
    }
}

async fn write_input(
    master: Rc<AsyncFd<OwnedFd>>,
    mut inputs: mpsc::Receiver<(Vec<u8>, Invocation)>,
    mut outbox: Outbox,
) {
    while let Some((data, call)) = inputs.next().await {
        let mut fd = &*master;
        let BufResult(written, _) = fd.write_all(data).await;
        let status = match &written {
            Ok(()) => Status::Ok,
            Err(error) => {
                log::debug!("input not written: {error}");
                Status::UnknownError
            }
        };
        if outbox.reply(&call, None, status).await.is_err() || written.is_err() {
            return;
        }
    }
}
