# services/web-terminal Specification

## Purpose
Define `orbyt-terminal`, the browser-based interactive `root` shell integrated directly behind LuCI session authentication with zero standalone network sockets, binary-clean byte forwarding, client-acknowledged flow control, deterministic session teardown, and full Simplified Chinese localization.

## Requirements

### Requirement: The shell behind the web interface's login
LuCI SHALL expose an interactive `root` PTY shell served exclusively through `uhttpd`'s authenticated endpoints without opening any extra TCP/UDP port or separate login prompt. Opening, reading/following, writing, resizing, and closing a terminal MUST require an active LuCI admin session, and mutating actions (input, resize, close) MUST be restricted strictly to the LuCI session that opened that terminal.

#### Scenario: A shell for a logged-in administrator
- **WHEN** an authenticated LuCI administrator opens the web terminal and enters a shell command
- **THEN** the command executes as `root` and streams its PTY output back to the browser

#### Scenario: Without a session
- **WHEN** unauthenticated HTTP/RPC calls attempt to open, write, resize, acknowledge, follow, or close a terminal
- **THEN** every unauthenticated call is rejected

#### Scenario: Another session's terminal
- **WHEN** a second authenticated LuCI session attempts to write to, resize, or close a terminal owned by the first session
- **THEN** every cross-session call is rejected while the owning session's terminal continues running uninterrupted

#### Scenario: No port of its own
- **WHEN** active listening sockets on the router are inspected while web terminals are open
- **THEN** `orbyt-terminal` holds zero network listening ports

### Requirement: Every byte typed arrives
Terminal input forwarding SHALL deliver arbitrary raw byte sequences—including `NUL` bytes and non-UTF-8 binary escape sequences—verbatim to the underlying PTY master.

#### Scenario: A key and a mouse report that are no text
- **WHEN** a client sends `Ctrl+Space` (`0x00`) followed by non-UTF-8 raw terminal mouse-tracking bytes and subsequent ASCII text
- **THEN** the PTY foreground process receives every byte in exact sequence

### Requirement: Output paced by the page
`orbyt-terminal` SHALL stream PTY output strictly while a browser tab follows the session and SHALL pause reading the PTY master once unacknowledged in-flight output reaches `260 KiB` (a `256 KiB` window plus one read buffer), applying kernel PTY backpressure to stalling commands rather than exhausting router RAM. Reconnecting after a dropped stream SHALL resynchronize byte offsets without deadlocking subsequent output.

#### Scenario: A page that stops drawing
- **WHEN** a shell command writes `1 MiB` of output while the browser withholds render acknowledgments
- **THEN** at most `260 KiB` streams before pausing, and the remaining bytes stream cleanly once acknowledgments resume

#### Scenario: Followed again while output flows
- **WHEN** a browser's SSE stream disconnects with a full unacknowledged output window and reconnects to follow the session
- **THEN** `orbyt-terminal` reports the current stream offset and resumes streaming once the reconnected client acknowledges it

### Requirement: A terminal ends with its shell or its page
A terminal session SHALL terminate automatically whenever its child shell exits, its owning page explicitly closes it, or zero clients follow its output stream for 30 consecutive seconds. Shell-initiated exits SHALL notify the connected page, while page-close or idle-timeout teardowns SHALL deliver `SIGHUP` followed by `SIGKILL` to reap the PTY process group.

#### Scenario: The shell exits
- **WHEN** the shell process inside an actively followed terminal exits
- **THEN** the browser receives an explicit session-ended event and the terminal instance is cleaned up

#### Scenario: The page goes
- **WHEN** a browser explicitly closes a terminal, or disconnects without reconnecting for 30 seconds
- **THEN** `orbyt-terminal` destroys the session and terminates its backing shell process

### Requirement: A call that ends no terminal
Malformed RPC calls carrying unreadable or invalid arguments (such as `null` fields, invalid UTF-8 strings, or excessively nested `ubus` tables) SHALL return a clean invalid-argument error without crashing `orbyt-terminal` or disrupting active terminal sessions.

#### Scenario: An argument without a type
- **WHEN** an RPC call passes `null`, non-UTF-8 string bytes, or deeply nested tables to `orbyt-terminal`
- **THEN** `orbyt-terminal` replies with an invalid-argument error while existing terminals continue operating normally

### Requirement: The terminal restarted when it ends
Unexpected termination of `orbyt-terminal` SHALL trigger automatic `procd` respawn so administrators can immediately open new web terminals without manual service intervention.

#### Scenario: The server killed
- **WHEN** `orbyt-terminal` is killed with `SIGKILL`
- **THEN** `procd` respawns `orbyt-terminal` automatically and LuCI opens new terminal sessions normally

### Requirement: The terminal in the web interface
LuCI SHALL expose the interactive web terminal page in the administrator menu with complete Simplified Chinese (`zh-cn`) translations.

#### Scenario: The pages
- **WHEN** an authenticated administrator navigates LuCI's menu in Simplified Chinese
- **THEN** the web terminal entry and view render with localized Simplified Chinese strings
