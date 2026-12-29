//! Per-terminal PTY session task managing shell lifecycle, output streaming,
//! flow-control acknowledgements, and input writes.
//!
//! Output is read from the PTY master only while the session's `ubus` object
//! has at least one subscriber and unacknowledged output stays below the flow-
//! control window, applying kernel PTY backpressure to the child process
//! instead of buffering unbounded output in `uhttpd`.

mod state;

use std::{
    cell::Cell,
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
use futures_channel::{mpsc, oneshot};
use futures_util::{FutureExt, SinkExt, StreamExt, future::FusedFuture as _, select_biased};
use orbyt_daemon::{Base64, OptionFutureExt as _};
use rustix::process::{Pid, Signal};

use self::state::{Due, End, State};
use crate::{
    pty::{self, Pty, Size},
    ubus::{BusError, Invocation, Outbox, Status, Table, Value},
};

/// Maximum byte count read from the PTY master per `read` operation.
const CHUNK: usize = 4096;

/// Grace period after `SIGHUP` before escalating to `SIGKILL`.
const HANGUP_LIMIT: Duration = Duration::from_secs(3);

/// Channel capacity for commands forwarded from the `Server` loop.
const COMMAND_CAPACITY: usize = 8;

/// Channel capacity for pending PTY input writes.
const INPUT_CAPACITY: usize = 4;

/// Channel capacity for PTY output chunks awaiting notification.
const OUTPUT_CAPACITY: usize = 2;

/// Control command sent from the `Server` dispatcher to a running session.
#[derive(Debug)]
pub(crate) enum Command {
    /// Subscriber count transitioned between zero and non-zero.
    Subscribed(bool),
    /// Decoded terminal input bytes paired with the `ubus` `call` to reply to
    /// once written.
    Input { data: Vec<u8>, call: Invocation },
    /// New terminal dimensions requested by the client.
    Resize(Size),
    /// Cumulative byte offset acknowledged by the client page.
    Ack(u64),
    /// Explicit close request from the client or daemon shutdown.
    Close,
}

/// Completion notice sent back to the `Server` once a session exits.
#[derive(Debug)]
pub(crate) struct Ended {
    pub(crate) object: u32,
}

/// Handle retained by the `Server` for an active terminal session.
#[derive(Debug)]
pub(crate) struct Handle {
    pub(crate) commands: mpsc::Sender<Command>,
    pub(crate) task: JoinHandle<()>,
    pub(crate) pid: Option<Pid>,
    reaped: Rc<Cell<bool>>,
}

impl Handle {
    /// Forcefully terminates the session's child process group (or un-reaped
    /// child process) with `SIGKILL` when graceful shutdown times out.
    pub(crate) fn kill(&self) {
        signal(self.pid, Signal::KILL, !self.reaped.get());
    }
}

/// Spawned child process paired with its tracked `Pid` and reap flag.
struct Spawned {
    child: Child,
    pid: Option<Pid>,
    reaped: Rc<Cell<bool>>,
}

/// Allocates a PTY of `size`, spawns `command`, and launches the session task
/// serving `object`.
///
/// # Errors
///
/// Returns an [`io::Error`] if PTY allocation, `AsyncFd` registration, or child
/// spawning fails.
pub(crate) fn start(
    object: u32,
    size: Size,
    command: &[std::ffi::OsString],
    outbox: Outbox,
    ended: mpsc::Sender<Ended>,
) -> io::Result<Handle> {
    let (master, child) = Pty::open(size)?.spawn(command)?;
    let pid = i32::try_from(child.id()).ok().and_then(Pid::from_raw);
    let reaped = Rc::new(Cell::new(false));
    let master = Rc::new(AsyncFd::new(master)?);
    let (commands, receiver) = mpsc::channel(COMMAND_CAPACITY);
    let spawned = Spawned {
        child,
        pid,
        reaped: Rc::clone(&reaped),
    };
    let task = spawn(run(object, master, spawned, outbox, receiver, ended));
    Ok(Handle {
        commands,
        task,
        pid,
        reaped,
    })
}

/// Event waking a running `Session` loop.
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
    spawned: Spawned,
    outbox: Outbox,
    mut commands: mpsc::Receiver<Command>,
    mut ended: mpsc::Sender<Ended>,
) {
    let Spawned { child, pid, reaped } = spawned;
    let mut exit = spawn(async move {
        let status = child.wait().await;
        reaped.set(true);
        status
    });
    let (output_sender, mut output) = mpsc::channel(OUTPUT_CAPACITY);
    let (input, inputs) = mpsc::channel(INPUT_CAPACITY);
    let (stop_writer, writer_stop) = oneshot::channel();
    let reader = spawn(read_output(Rc::clone(&master), output_sender));
    let writer = spawn(write_input(
        Rc::clone(&master),
        inputs,
        writer_stop,
        outbox.clone(),
    ));
    let mut session = Session {
        object,
        master: Rc::clone(&master),
        outbox,
        input,
        state: State::new(Instant::now()),
    };
    let end = session.serve(&mut commands, &mut output, &mut exit).await;
    // Dropping `session` closes `session.input` and drops its `master` clone.
    let mut outbox = session.into_outbox();
    // Reply to any `Command::Input` calls still queued in `commands` or
    // `inputs` so no `uhttpd-mod-ubus` caller hangs waiting on an RPC timeout.
    commands.close();
    while let Some(command) = commands.next().await {
        if let Command::Input { call, .. } = command {
            let _closed = outbox.reply(&call, None, Status::NotFound).await;
        }
    }
    drop(commands);
    let _ = stop_writer.send(());
    _ = reader.cancel().await;
    _ = writer.await;
    // Dropping the final `Rc<AsyncFd<OwnedFd>>` closes the PTY master and
    // delivers kernel hangup to the slave's controlling session.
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
    let _gone = ended.send(Ended { object }).await;
}

/// Sends `SIGHUP` to the shell, escalates to `SIGKILL` after [`HANGUP_LIMIT`],
/// and reaps the child process to obtain its exit code.
async fn stop(pid: Option<Pid>, exit: &mut JoinHandle<io::Result<ExitStatus>>) -> i32 {
    signal(pid, Signal::HUP, true);
    let status = if let Ok(status) = timeout(HANGUP_LIMIT, &mut *exit).await {
        status
    } else {
        signal(pid, Signal::KILL, true);
        exit.await
    };
    status.ok().and_then(Result::ok).map_or(-1, pty::exit_code)
}

/// Signals the process group led by `pid`, falling back to signaling the
/// un-reaped process `pid` directly when `allow_direct` is `true` and `ESRCH`
/// indicates the child has not created its own process group yet (or runs
/// without `setsid`).
fn signal(pid: Option<Pid>, signal: Signal, allow_direct: bool) {
    let Some(pid) = pid else {
        return;
    };
    match rustix::process::kill_process_group(pid, signal) {
        Err(rustix::io::Errno::SRCH) if allow_direct => {
            if let Err(error) = rustix::process::kill_process(pid, signal)
                && error != rustix::io::Errno::SRCH
            {
                log::warn!("cannot signal shell process {pid:?}: {error}");
            }
        }
        Ok(()) | Err(rustix::io::Errno::SRCH) => {}
        Err(error) => {
            log::warn!("cannot signal shell process group {pid:?}: {error}");
        }
    }
}

/// Active session state while the child shell is running or draining output.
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
                () = due.map(sleep_until).or_pending().fuse() => Event::Timer,
                status = waiting.then_some(&mut *exit).or_pending().fuse() => Event::Exited(status),
                command = commands.next() => Event::Command(command),
                read = reading.then_some(output.next()).or_pending().fuse() => Event::Output(read),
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
                // Linux PTY masters report `EIO` once every slave descriptor closes.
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
                    "cannot wait for terminal {:08x} shell: {error}",
                    self.object
                );
                -1
            }
            Err(error) => {
                log::warn!("lost terminal {:08x} shell task: {error}", self.object);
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

    fn into_outbox(self) -> Outbox {
        self.outbox
    }
}

/// Builds a `blobmsg` table reporting cumulative output byte offset `end`.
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
    writer_stop: oneshot::Receiver<()>,
    mut outbox: Outbox,
) {
    let mut stopped = writer_stop.fuse();
    while let Some((data, call)) = inputs.next().await {
        if stopped.is_terminated() {
            if outbox.reply(&call, None, Status::NotFound).await.is_err() {
                return;
            }
            continue;
        }
        let mut fd = &*master;
        let status = select_biased! {
            _ = stopped => Status::NotFound,
            BufResult(written, _) = fd.write_all(data).fuse() => match written {
                Ok(()) => Status::Ok,
                Err(error) => {
                    log::debug!("input not written: {error}");
                    Status::UnknownError
                }
            },
        };
        if outbox.reply(&call, None, status).await.is_err() {
            return;
        }
        if status != Status::Ok && !stopped.is_terminated() {
            inputs.close();
            while let Some((_, pending)) = inputs.next().await {
                if outbox
                    .reply(&pending, None, Status::NotFound)
                    .await
                    .is_err()
                {
                    return;
                }
            }
            return;
        }
    }
}

#[cfg(test)]
mod tests {
    use std::ffi::OsString;

    use compio::runtime::Runtime;

    use super::*;

    #[test]
    fn stop_terminates_child_without_own_process_group() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let size = Size::new(24, 80).unwrap();
            let command = [OsString::from("sleep"), OsString::from("60")];
            let (master, child) = Pty::open(size).unwrap().spawn(&command).unwrap();
            drop(master);
            let pid = i32::try_from(child.id()).ok().and_then(Pid::from_raw);
            let mut exit = spawn(child.wait());
            let code = stop(pid, &mut exit).await;
            // `sleep` terminates on `SIGHUP` (128 + 1 = 129) via the `kill_process` fallback.
            assert_eq!(code, 129);
        });
    }

    #[test]
    fn queued_inputs_receive_replies_when_session_closes() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let size = Size::new(24, 80).unwrap();
            let command = [OsString::from("sleep"), OsString::from("60")];
            let (out_sender, mut out_receiver) = mpsc::channel(32);
            let outbox = Outbox::for_test(out_sender);
            let (ended_sender, mut ended_receiver) = mpsc::channel(1);
            let mut handle = start(7, size, &command, outbox, ended_sender).unwrap();

            // Queue `Close` immediately followed by a queued `Input` in `commands`.
            handle.commands.try_send(Command::Close).unwrap();
            handle
                .commands
                .try_send(Command::Input {
                    data: b"ls\n".to_vec(),
                    call: Invocation::for_test(42),
                })
                .unwrap();

            let ended = ended_receiver.next().await.unwrap();
            assert_eq!(ended.object, 7);
            _ = handle.task.await;
            drop(handle.commands);

            let mut saw_reply = false;
            while let Ok(packet) = out_receiver.try_recv() {
                // Reply frame header: version=0, kind=STATUS(1), seq=42 (0x002a).
                if packet.get(..4) == Some(&[0, 1, 0, 42]) {
                    saw_reply = true;
                }
            }
            assert!(saw_reply, "queued input call received no ubus STATUS reply");
        });
    }

    #[test]
    fn output_flood_and_continuous_acks_do_not_starve_drain_limit() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let size = Size::new(24, 80).unwrap();
            let command = [
                OsString::from("setsid"),
                OsString::from("-c"),
                OsString::from("sh"),
                OsString::from("-c"),
                OsString::from("trap '' HUP; (yes &); exit 0"),
            ];
            let (out_sender, mut out_receiver) = mpsc::channel(64);
            let outbox = Outbox::for_test(out_sender);
            let (ended_sender, mut ended_receiver) = mpsc::channel(1);
            let handle = start(9, size, &command, outbox, ended_sender).unwrap();
            let mut ack_sender = handle.commands.clone();
            ack_sender.try_send(Command::Subscribed(true)).unwrap();

            let drainer = spawn(async move {
                while out_receiver.next().await.is_some() {
                    let _ = ack_sender.try_send(Command::Ack(u64::MAX));
                }
            });

            let ended = timeout(Duration::from_secs(5), ended_receiver.next()).await;
            handle.kill();
            assert!(
                matches!(ended, Ok(Some(Ended { object: 9 }))),
                "DRAIN_LIMIT was starved by PTY output and Ack flood: {ended:?}"
            );
            _ = handle.task.await;
            drop(handle.commands);
            _ = drainer.await;
        });
    }
}
