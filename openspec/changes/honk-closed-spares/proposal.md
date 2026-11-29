# Proposal

## Why

honk dials a proxied target ahead of its next client: once two connections have gone to a target through a node within a minute, it keeps a spare connection to that target, the proxy's handshake done, for up to 30 s, and hands it as it is to the next client. Before it hands a spare over, it checks that the spare is alive by peeking one byte from its socket, and takes any pending byte as alive.

A target that answers a connection at once and closes it leaves bytes and a FIN pending on the spare, and the peek sees the bytes alone. honk then gives the next client a connection its target closed seconds ago, and the client reads an answer made before it connected:

- Seen 2026-11-29 on the emulated R4S, in lan-services' test of a proxied download (its tasks 1.2 and workflow follow-up): iperf3's server, which serves one test at a time, refused honk's spare while a test ran; the next iperf3 client read "the server is busy running a test" 20 ms after it started, 140 ms before any connection of its own reached the server (a capture on the emulated internet).
- Any server that refuses over a connection it then closes does the same: one at its connection limit ("too many connections"), a rate limiter, a greeting followed by a close.
- The sandbox's own TCP server answers each connection and closes it, so every later probe of a proxied target in the suites may read the answer of a spare; they compare the address it reports, which is the same.

Upstream's main branch has the same check (read 2026-11-29); honk 0.1.0-beta.7 is out and is not this change's matter.

## What Changes

- **honk's patch series gains 008:** the pool's check of a spare asks the kernel whether the peer has closed its side (`poll` for `POLLRDHUP`), which it reports whether or not bytes sent before the close are still unread. A spare its target has closed is dropped and the client's connection dialed anew; a spare whose target spoke first and waits (SSH, SMTP) is handed over with its greeting, as before. `Upstream-Status: Pending`, written up in `docs/patches.md`; nothing is submitted upstream.
- **A requirement of network/transparent-proxy** says what the patch keeps: a client never gets a connection its target has closed.
- **The sandbox's TCP server reports when it answered a connection**, which lets a test tell an answer made for its own connection from one made seconds before it.

Not changed: honk still dials hot targets ahead, so a target still sees connections no client has asked for yet. A server that serves one client at a time and waits for it to speak (iperf3) is held by such a spare until honk uses or drops it; the tests keep iperf3 away from the proxy for that reason (lan-services D10).

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `network/transparent-proxy`: a new requirement, "A client never gets a connection its target has closed".

## Impact

- `feed/net/honk/patches/008`: honk-core's pool (`crates/honk-core/src/pool.rs`), with two unit tests beside the pool's own, and honk's outbound design in both languages; its write-up in `docs/patches.md`.
- Tests: `tests/network/test_transparent_proxy.py` (the new scenario); `tests/orbyt_tests/sandbox/netprobe.py` (the time of the answer, in the TCP and HTTP answers) and its unit test.
- The image: honk-core is rebuilt on both boards; nothing else changes.
- CI: none of its own. The change is verified locally and lands with the stack before it, whose one release verification covers it (2026-11-19: CI runs only to verify a release).
