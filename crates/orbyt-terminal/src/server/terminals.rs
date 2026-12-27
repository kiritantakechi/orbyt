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

    /// Cancels and awaits all remaining terminal session tasks on shutdown timeout.
    pub(super) async fn cancel_all(&mut self) {
        self.ids.clear();
        for (_, terminal) in self.by_id.drain() {
            _ = terminal.handle.task.cancel().await;
        }
    }
}
