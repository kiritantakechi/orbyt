//! The open terminals, found by their ids in calls and by their objects in
//! ubusd's messages.

use std::collections::HashMap;

use crate::session::Handle;

/// A terminal, as the server knows it.
#[derive(Debug)]
pub(super) struct Terminal {
    /// The LuCI session that opened it.
    pub(super) owner: Option<String>,
    pub(super) handle: Handle,
}

/// The open terminals, by id and by object, the two kept in step.
#[derive(Debug, Default)]
pub(super) struct Terminals {
    by_id: HashMap<String, Terminal>,
    /// The id of each terminal's object.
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

    /// Removes the terminal of `object`, once its session has ended, and
    /// waits for the session's task to finish.
    pub(super) async fn forget(&mut self, object: u32) {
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
