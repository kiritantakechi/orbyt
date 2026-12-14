//! One terminal: the shell on its pseudo-terminal, its output notified to
//! the subscribers of its object, its input from calls.
//!
//! Output is read only while the object has a subscriber and the page has
//! acknowledged all but [`WINDOW`] bytes of it, so a page that stops reading
//! stops the shell rather than filling uhttpd's buffers.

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
use futures_util::{FutureExt, SinkExt, StreamExt, future, select_biased};
use rustix::process::{Pid, Signal};

use crate::{
    base64,
    pty::{self, Pty, Size},
    ubus::{BusError, Invocation, Outbox, Status, Table, Value},
};

/// How many bytes one read of the terminal takes.
const CHUNK: usize = 4096;

/// How many bytes of output are sent ahead of the page's acknowledgement.
const WINDOW: u64 = 256 * 1024;

/// How long a terminal waits for its first subscriber, or for the next.
const UNSUBSCRIBED_LIMIT: Duration = Duration::from_secs(30);

/// How long the output of a shell that exited is still read.
const DRAIN_LIMIT: Duration = Duration::from_secs(1);

/// How long a shell has to exit once its terminal hung up.
const HANGUP_LIMIT: Duration = Duration::from_secs(3);

/// How long a subscription goes without a notification: proxies in front
/// of uhttpd close a stream that is silent for long.
const HEARTBEAT: Duration = Duration::from_secs(30);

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
    /// The page has taken the output up to this `end` of a chunk.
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
enum Step {
    Command(Option<Command>),
    Output(Option<io::Result<Vec<u8>>>),
    Exited(Result<io::Result<ExitStatus>, compio::runtime::JoinError>),
    Timer,
}

/// Why a session ended, which decides how its shell is stopped.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum End {
    /// The shell exited with this code.
    Exited(i32),
    /// The shell runs on, and is hung up on.
    Running,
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
    let mut terminal = Terminal::new(object, Rc::clone(&master), outbox, input);
    let end = terminal.serve(&mut commands, &mut output, &mut exit).await;
    // Nothing is read or written from here on: the master closes with the
    // last of its owners, and the kernel hangs up the shell's terminal.
    let mut outbox = terminal.into_outbox();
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

/// The state of a session while its shell runs.
#[derive(Debug)]
struct Terminal {
    object: u32,
    master: Rc<AsyncFd<OwnedFd>>,
    outbox: Outbox,
    input: mpsc::Sender<(Vec<u8>, Invocation)>,
    subscribed: bool,
    sent: u64,
    acked: u64,
    output_open: bool,
    exited: Option<i32>,
    /// When the session ends unless a subscriber comes, or the shell's
    /// output stops.
    deadline: Option<Instant>,
    /// When the next heartbeat is due.
    heartbeat: Option<Instant>,
}

impl Terminal {
    fn new(
        object: u32,
        master: Rc<AsyncFd<OwnedFd>>,
        outbox: Outbox,
        input: mpsc::Sender<(Vec<u8>, Invocation)>,
    ) -> Self {
        Self {
            object,
            master,
            outbox,
            input,
            subscribed: false,
            sent: 0,
            acked: 0,
            output_open: true,
            exited: None,
            deadline: Some(Instant::now() + UNSUBSCRIBED_LIMIT),
            heartbeat: None,
        }
    }

    async fn serve(
        &mut self,
        commands: &mut mpsc::Receiver<Command>,
        output: &mut mpsc::Receiver<io::Result<Vec<u8>>>,
        exit: &mut JoinHandle<io::Result<ExitStatus>>,
    ) -> End {
        loop {
            let pumping = self.subscribed && self.output_open && self.sent - self.acked < WINDOW;
            let waiting = self.exited.is_none();
            let wake = [self.deadline, self.heartbeat].into_iter().flatten().min();
            let step = select_biased! {
                command = commands.next() => Step::Command(command),
                status = when(waiting, &mut *exit).fuse() => Step::Exited(status),
                read = when(pumping, output.next()).fuse() => Step::Output(read),
                () = when(wake.is_some(), sleep_until(wake.unwrap_or_else(Instant::now))).fuse() => Step::Timer,
            };
            let outcome = match step {
                Step::Command(command) => self.command(command).await,
                Step::Output(read) => self.output(read).await,
                Step::Exited(status) => Ok(self.exited(status)),
                Step::Timer => self.timer().await,
            };
            match outcome {
                Ok(None) => {}
                Ok(Some(end)) => return end,
                Err(error) => {
                    log::warn!("terminal {:08x} lost ubusd: {error}", self.object);
                    return self.exited.map_or(End::Running, End::Exited);
                }
            }
        }
    }

    async fn command(&mut self, command: Option<Command>) -> Result<Option<End>, BusError> {
        let Some(command) = command else {
            return Ok(Some(self.end()));
        };
        match command {
            Command::Subscribed(active) => {
                self.subscribed = active;
                let now = Instant::now();
                self.heartbeat = active.then_some(now + HEARTBEAT);
                if self.exited.is_none() {
                    self.deadline = (!active).then_some(now + UNSUBSCRIBED_LIMIT);
                }
            }
            Command::Input { data, call } => {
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
            Command::Resize(size) => {
                if let Err(error) = pty::resize(&*self.master, size) {
                    log::warn!("cannot resize terminal {:08x}: {error}", self.object);
                }
            }
            Command::Ack(end) => self.acked = self.acked.max(end.min(self.sent)),
            Command::Close => return Ok(Some(self.end())),
        }
        Ok(None)
    }

    async fn output(&mut self, read: Option<io::Result<Vec<u8>>>) -> Result<Option<End>, BusError> {
        match read {
            Some(Ok(bytes)) => {
                self.sent = self
                    .sent
                    .saturating_add(u64::try_from(bytes.len()).unwrap_or(u64::MAX));
                // `end` is where the chunk ends in the terminal's output: the
                // page acknowledges it as it is, so a chunk no subscriber got
                // does not stay unacknowledged.
                let data = Table::default()
                    .with("data", Value::String(base64::encode(&bytes)))
                    .with(
                        "end",
                        Value::Int64(i64::try_from(self.sent).unwrap_or(i64::MAX)),
                    );
                self.outbox.notify(self.object, "output", &data).await?;
                self.heartbeat = Some(Instant::now() + HEARTBEAT);
                Ok(None)
            }
            Some(Err(error)) => {
                // EIO is how a master learns that every end of its slave is
                // closed: the shell is gone or going.
                if error.raw_os_error() != Some(rustix::io::Errno::IO.raw_os_error()) {
                    log::warn!("cannot read terminal {:08x}: {error}", self.object);
                }
                Ok(self.output_closed())
            }
            None => Ok(self.output_closed()),
        }
    }

    fn output_closed(&mut self) -> Option<End> {
        self.output_open = false;
        if self.exited.is_none() {
            self.deadline = Some(Instant::now() + HANGUP_LIMIT);
        }
        self.exited.map(End::Exited)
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
        self.exited = Some(code);
        if self.output_open {
            self.deadline = Some(Instant::now() + DRAIN_LIMIT);
            None
        } else {
            Some(End::Exited(code))
        }
    }

    async fn timer(&mut self) -> Result<Option<End>, BusError> {
        let now = Instant::now();
        if self.deadline.is_some_and(|deadline| deadline <= now) {
            return Ok(Some(self.end()));
        }
        if self.heartbeat.is_some_and(|heartbeat| heartbeat <= now) {
            self.outbox
                .notify(self.object, "ping", &Table::default())
                .await?;
            self.heartbeat = Some(now + HEARTBEAT);
        }
        Ok(None)
    }

    fn end(&self) -> End {
        self.exited.map_or(End::Running, End::Exited)
    }

    /// The session's outbox; the rest, its master among them, is dropped.
    fn into_outbox(self) -> Outbox {
        self.outbox
    }
}

/// `future` when `enabled`, else a future that never completes, so a
/// branch of `select_biased!` can be turned off.
async fn when<F: Future>(enabled: bool, future: F) -> F::Output {
    if enabled {
        future.await
    } else {
        future::pending().await
    }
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
