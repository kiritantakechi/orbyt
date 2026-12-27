# Design

## Context

nlbwmon keeps the counts. It learns a connection's bytes in two ways: from a dump of the connection table every 30 s, which returns each connection's counters and zeroes them, and from the event of a connection's end, which carries what has come since. The kernel answers the dump in messages of 16 KiB, some 70 entries. An entry that does not fit in what is left of one is taken back and written again at the start of the next.

## Goals / Non-Goals

**Goals:**
- Every byte that conntrack counts reaches the reader of a zeroing dump once.

**Non-Goals:**
- Traffic the proxy takes past the connection table, as honk does, which stays uncounted.

## Decisions

### D1. The fault is the kernel's, and is fixed there

The kernel zeroes a counter as it reads it, and only then writes it to the message. The patch asks for the room first, and writes the counters last in an entry, so that nothing after them can have it taken back.

nlbwmon could read the counters without zeroing them and subtract what it saw last. That would mend one reader, and would need a memory of every connection in a program that has none.

The kernel's spec allowed no kernel patch but BBRv3's, which keeps the kernel close to upstream's and forwarding patches out. This one mends a fault in the kernel's own code, touches one file outside the forwarding path, and goes once the kernel has it. The rule names it, so that a next one is a decision again.

### D2. The test fills messages with entries of two sizes

A client opens 400 connections over each of IPv4 and IPv6, a datagram of 1000 bytes each, and the counts have to hold every one. An IPv6 entry is longer than an IPv4 one, so a message's end falls at another place of an entry each time. Entries of one size can miss the fault in every message. In the write-up's runs of this size, without the patch, every dump lost some.

## Risks / Trade-offs

- [A datagram the emulated router drops before it counts it fails the test] → 50 new connections a second, a quarter of what the tests of honk's queue send.
- [The counters come after the other attributes of an entry] → netlink readers go by an attribute's type, as nlbwmon and conntrack-tools do.
