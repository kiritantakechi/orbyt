//! Dual-indexed map of active terminal sessions keyed by session ID and
//! `ubus` object ID.

use std::collections::HashMap;

use crate::session::Handle;

/// Active terminal entry tracked by the server.
#[derive(Debug)]
pub(super) struct Terminal {
    /// Owning LuCI session ID (`ubus_rpc_session`).
    pub(super) owner: Option<String>,
    pub(super) handle: Handle,
}

/// Active terminals indexed both by 128-bit hex ID (for RPC calls) and by
/// 32-bit `ubus` object ID (for subscriber notifications).
#[derive(Debug, Default)]
pub(super) struct Terminals {
    by_id: HashMap<String, Terminal>,
    ids: HashMap<u32, String>,
}

impl Terminals {
    pub(super) fn len(&self) -> usize {
        self.by_id.len()
    }

    pub(super) fn is_empty(&self) -> bool {
        self.by_id.is_empty()
    }

    pub(super) fn insert(&mut self, id: String, object: u32, terminal: Terminal) {
        self.ids.insert(object, id.clone());
        self.by_id.insert(id, terminal);
    }

    pub(super) fn by_id_mut(&mut self, id: &str) -> Option<&mut Terminal> {
        self.by_id.get_mut(id)
    }

    pub(super) fn by_object_mut(&mut self, object: u32) -> Option<&mut Terminal> {
        self.ids.get(&object).and_then(|id| self.by_id.get_mut(id))
    }

    pub(super) fn values_mut(&mut self) -> impl Iterator<Item = &mut Terminal> {
        self.by_id.values_mut()
    }

    /// Removes the terminal registered under `object` and awaits its session task.
    pub(super) async fn forget(&mut self, object: u32) {
        if let Some(terminal) = self
            .ids
            .remove(&object)
            .and_then(|id| self.by_id.remove(&id))
        {
            _ = terminal.handle.task.await;
        }
    }

    /// Force-kills any surviving child shells and cancels all remaining terminal
    /// session tasks on shutdown timeout.
    pub(super) async fn cancel_all(&mut self) {
        self.ids.clear();
        for (_, terminal) in self.by_id.drain() {
            terminal.handle.kill();
            _ = terminal.handle.task.cancel().await;
        }
    }
}

#[cfg(test)]
mod tests {
    use std::{ffi::OsString, time::Duration};

    use compio::{runtime::Runtime, time::sleep};
    use futures_channel::mpsc;
    use rustix::{io::Errno, process::test_kill_process_group};

    use super::*;
    use crate::{
        pty::Size,
        session::{self, Command},
        ubus::Outbox,
    };

    #[test]
    fn cancel_all_kills_hangup_ignoring_child_process_group() {
        let runtime = Runtime::new().unwrap();
        runtime.block_on(async {
            let size = Size::new(24, 80).unwrap();
            let command = [
                OsString::from("setsid"),
                OsString::from("sh"),
                OsString::from("-c"),
                OsString::from("trap '' HUP; sleep 60"),
            ];
            let (out_sender, _out_receiver) = mpsc::channel(0);
            let outbox = Outbox::for_test(out_sender);
            let (ended_sender, _ended_receiver) = mpsc::channel(1);
            let mut handle = session::start(11, size, &command, outbox, ended_sender).unwrap();
            let pid = handle.pid.unwrap();

            // Wait for `setsid` to establish its process group, then stall the
            // session task on `outbox` by triggering its initial `ping`.
            for _ in 0..40 {
                if test_kill_process_group(pid).is_ok() {
                    break;
                }
                sleep(Duration::from_millis(25)).await;
            }
            assert_eq!(test_kill_process_group(pid), Ok(()));
            handle.commands.try_send(Command::Subscribed(true)).unwrap();
            sleep(Duration::from_millis(25)).await;

            let mut terminals = Terminals::default();
            terminals.insert(
                "0123456789abcdef0123456789abcdef".to_owned(),
                11,
                Terminal {
                    owner: None,
                    handle,
                },
            );
            terminals.cancel_all().await;
            assert!(terminals.is_empty());

            for _ in 0..40 {
                if test_kill_process_group(pid) == Err(Errno::SRCH) {
                    break;
                }
                sleep(Duration::from_millis(25)).await;
            }
            assert_eq!(test_kill_process_group(pid), Err(Errno::SRCH));
        });
    }
}
