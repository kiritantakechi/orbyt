# Design

## Context

honk-core's connection pool (`crates/honk-core/src/pool.rs`, honk 0.1.0-beta.6) keeps two kinds of entries. A *bare* entry is a TCP connection to a proxy node before its handshake; any byte the node has sent makes it unusable, and its check refuses it. A *ready* entry is a connection dialed through a node to a target, handshake done: honk makes one in the background after each connection to a target that had two within a minute (`HOT_THRESHOLD`, `HOT_WINDOW`), keeps up to eight a target for 30 s, and gives one to the next client of that target instead of dialing.

A ready entry is checked when it is taken and by a janitor every 10 s (`is_ready_stream_alive`): `recv` with `MSG_PEEK | MSG_DONTWAIT` on its socket, where 0 (the peer's FIN) and a reset mean dead, and a byte or nothing pending mean alive. Its comment gives the intent: "the peer performed an orderly shutdown (FIN): the tunnel is dead; drop it and fall back to a normal dial". The peek returns pending bytes before it ever returns the 0 of a FIN behind them, so a target that spoke and closed is taken as alive.

The carrier's FIN is the target's: a SOCKS5 node closes the client's connection when the target closes, as Trojan's does with its TLS session; the pool holds no multiplexed carrier (their handlers never deposit a ready entry).

## Goals / Non-Goals

**Goals:**
- A ready entry its target has closed is never handed to a client, whatever is unread on it.
- The fix is in honk's pool, in a form its upstream could take, with tests that fail without it.
- The suites tell an answer of their own connection from an older one.

**Non-Goals:**
- Changing when honk dials ahead, or turning the ready pool off on the router (`HONK_POOL_DISABLE`): a feature switched off is no fix.
- A target that serves one client at a time and waits for it to speak: a silent spare holds it until honk uses or drops it. That is what dialing ahead means; the tests keep iperf3 away from the proxy (lan-services D10).
- Moving to honk 0.1.0-beta.7.

## Decisions

### D1: The check asks whether the peer has closed

`is_ready_stream_alive` polls the socket with a zero timeout for `POLLRDHUP`. Linux reports it from the moment the peer's FIN is received in order, whatever is unread before it (`tcp_poll`: `sk_shutdown & RCV_SHUTDOWN` sets `EPOLLRDHUP`), and `POLLHUP` or `POLLERR` for a reset or a socket not connected; any of them, or `POLLNVAL`, means dead. No event means alive, with or without pending bytes, as does a `poll` that fails or a stream without a socket (as before).

The peek goes: the poll answers everything it answered (a FIN alone, a reset), and the FIN behind bytes besides.

Alternatives:
- `TCP_INFO`'s state (`TCP_CLOSE_WAIT`): the same answer from a larger structure and a second code path for sockets that are not TCP.
- Reading the pending bytes at checkout to reach the end of the stream: the bytes are the client's, so the stream would need a buffer in front of it, and under a TLS carrier they are ciphertext.
- Refusing a ready entry with any pending byte, as for bare entries: it would take every target that speaks first (SSH, SMTP, FTP) out of the pool. Their greeting on an open connection is the client's to read, and stays so.

Under a TLS carrier the pending bytes may be a `close_notify`; with the node's FIN behind it the entry is now dead, and without one it is still taken as alive, the client's first read ending it, as upstream's comment already accepts.

### D2: Tests in honk-core

Two tests beside `test_pool_ready_dead_fin_evicted`, which covers a FIN alone:
- a peer that writes a refusal and closes: the check turns dead with the bytes still unread, and the pool does not hand the entry out (fails on the peek, which never sees the FIN);
- a peer that writes a greeting and waits: the entry is handed out and the greeting read from it (passes before and after: what the patch must not narrow).

### D3: The scenario on the emulator

The sandbox's TCP server on the emulated internet answers each connection with one JSON line and closes it: the kind of target the defect needs. Its answer gains `answered`, the time it was made (`time.time_ns()`); the sandbox's namespaces share one kernel and so one clock with the tests.

The test connects to the proxied target a few times, seconds apart, and compares each answer's `answered` with the time just before its own connection. The first two connections make the target hot; from then on honk has a spare, which the server answered and closed when it was made, just after the connection before. Without the patch the client reads that answer, older than its connection by the pause between two connections. With it, honk drops the spare and dials, and the answer is the connection's own.

The comparison allows an answer up to a second older than its connection: a spare made as the client connects is a connection honk may give it, its target's close still on its way. The pause between connections is several times that.

### D4: Where the change sits

The change branches from upnp-pcp's head and touches nothing the stack before it touches but `docs/patches.md`. It lands with that stack, as its sixth change (the maintainer's decision, 2026-11-29): its head is the stack's final head, verified locally on images built from it, and the stack's one release verification covers it.

## Risks / Trade-offs

- [A target that half-closes after its greeting and still reads] → honk dials it anew for each client instead of handing a spare over; the client's own connection sees the same greeting and close.
- [`POLLRDHUP` is Linux's] → honk runs on Linux alone (eBPF, 6.12+).
- [The test's times come from two processes] → one kernel, one clock; the test's time is taken before its probe starts, which only makes its own answer look younger.
