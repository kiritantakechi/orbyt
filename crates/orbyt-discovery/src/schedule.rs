//! Bounded priority queue of delayed outbound messages for SOAP-over-UDP
//! retransmissions and mDNS shared-record response jitter.

use std::{collections::BTreeMap, time::Instant};

/// Maximum number of pending scheduled items to bound memory under request floods.
const CAPACITY: usize = 256;

/// Bounded time-ordered queue breaking ties in insertion order.
#[derive(Debug)]
pub(crate) struct Schedule<T> {
    due: BTreeMap<(Instant, u64), T>,
    added: u64,
}

impl<T> Default for Schedule<T> {
    fn default() -> Self {
        Self {
            due: BTreeMap::new(),
            added: 0,
        }
    }
}

impl<T> Schedule<T> {
    /// Enqueues `item` to fire at `at`, returning `false` and dropping `item`
    /// if the queue is at [`CAPACITY`].
    pub(crate) fn add(&mut self, at: Instant, item: T) -> bool {
        if self.due.len() >= CAPACITY {
            return false;
        }
        self.added += 1;
        self.due.insert((at, self.added), item);
        true
    }

    /// Returns the earliest scheduled deadline, if any.
    pub(crate) fn next_due(&self) -> Option<Instant> {
        self.due.first_key_value().map(|(&(at, _), _)| at)
    }

    /// Removes and returns the earliest item whose deadline is `<= now`.
    pub(crate) fn pop_due(&mut self, now: Instant) -> Option<T> {
        if self.next_due()? > now {
            return None;
        }
        self.due.pop_first().map(|(_, item)| item)
    }
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use super::*;

    #[test]
    fn items_come_due_in_time_order_then_added_order() {
        let now = Instant::now();
        let mut schedule = Schedule::default();
        schedule.add(now + Duration::from_secs(2), "late");
        schedule.add(now, "first");
        schedule.add(now, "second");
        assert_eq!(schedule.pop_due(now), Some("first"));
        assert_eq!(schedule.pop_due(now), Some("second"));
        assert_eq!(schedule.pop_due(now), None);
        assert_eq!(schedule.next_due(), Some(now + Duration::from_secs(2)));
    }

    #[test]
    fn full_schedule_drops_more() {
        let now = Instant::now();
        let mut schedule = Schedule::default();
        assert!((0..CAPACITY).all(|item| schedule.add(now, item)));
        assert!(!schedule.add(now, CAPACITY));
    }
}
