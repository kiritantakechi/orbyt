//! Messages due later: the repeats SOAP-over-UDP asks for, and the delays
//! that keep mDNS responders from answering at once.

use std::{cmp::Reverse, collections::BinaryHeap, time::Instant};

/// How many messages wait at most; a flood of requests is answered no
/// further than this.
const CAPACITY: usize = 256;

/// Items due at their times, the earliest first, and in the order they were
/// added when due at once.
#[derive(Debug)]
pub(crate) struct Schedule<T> {
    heap: BinaryHeap<Reverse<Entry<T>>>,
    added: u64,
}

#[derive(Debug)]
struct Entry<T> {
    at: Instant,
    order: u64,
    item: T,
}

impl<T> PartialEq for Entry<T> {
    fn eq(&self, other: &Self) -> bool {
        (self.at, self.order) == (other.at, other.order)
    }
}

impl<T> Eq for Entry<T> {}

impl<T> PartialOrd for Entry<T> {
    fn partial_cmp(&self, other: &Self) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

impl<T> Ord for Entry<T> {
    fn cmp(&self, other: &Self) -> std::cmp::Ordering {
        (self.at, self.order).cmp(&(other.at, other.order))
    }
}

impl<T> Default for Schedule<T> {
    fn default() -> Self {
        Self {
            heap: BinaryHeap::new(),
            added: 0,
        }
    }
}

impl<T> Schedule<T> {
    /// Adds `item`, due `at`. Returns whether it was taken: a full schedule
    /// drops it.
    pub(crate) fn add(&mut self, at: Instant, item: T) -> bool {
        if self.heap.len() >= CAPACITY {
            return false;
        }
        self.added += 1;
        self.heap.push(Reverse(Entry {
            at,
            order: self.added,
            item,
        }));
        true
    }

    /// When the next item is due.
    pub(crate) fn next_due(&self) -> Option<Instant> {
        self.heap.peek().map(|Reverse(entry)| entry.at)
    }

    /// The next item due by `now`.
    pub(crate) fn pop_due(&mut self, now: Instant) -> Option<T> {
        if self.next_due()? > now {
            return None;
        }
        self.heap.pop().map(|Reverse(entry)| entry.item)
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
