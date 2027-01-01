# Design

## Context

See `proposal.md` for motivation and scope. Each finding was reproduced before it was repaired: the links with a mutation run over the corpus in `testing/links.toml`, `ksmbd`'s lock with the program itself, the pages in a browser with answers at their limits.

## Goals / Non-Goals

**Goals:**
- Hold every state that an interruption can leave, and every value that an outsider can send, to what the specifications already promise.
- Repair each cause where it arises, once for every path that leads to it.

**Non-Goals:**
- New functions.
- Limits for what an administrator configures on purpose, such as equal ports of two relays of which one is off.

## Decisions

### D1. Links are checked as they are written

`Link` refuses a link that holds a quote, a backslash, or a control character in the clear. `honk`'s renderer writes other text than it read: it decodes the server part of a Shadowsocks link, and the value of `type`. It therefore encodes what it writes as a parameter and checks the finished link by the same rule. The rule is one function, which the quoted strings of `sing-box`'s and `honk`'s other settings extend.

A node whose server holds such a character is omitted like any other malformed node. No server has one in its name.

### D2. Interim responses are dropped as they arrive

The reader of a response's head drops a `1xx` head from its buffer and reads on. The limit on a head's size and the deadline of the fetch hold for all of them together. A `101` ends HTTP on the connection, so it stays an error.

### D3. The kernel knows who holds `ksmbd`'s lock

`ksmbd.mountd` takes an `fcntl` write lock on its PID file for as long as it runs, and the tools ask for the holder with `F_GETLK`. The kernel releases the lock with the process, whichever way it ends, and names a live holder alone. The file still contains the PID for whoever reads it.

Alternative considered: removing the file when the service stops leaves it in place after a crash, which is when `procd` starts the next server.

### D4. `sync` before a file takes its name

The overlay is an `f2fs`, which may write a rename before the content of the renamed file. `orbyt-derper-prepare` runs `sync` between the two, as `config-push` does for the files it replaces. It happens when a key or certificate changes, so its cost does not matter.

### D5. Adoption completes a disk

`init` writes the filesystem's label first and its subvolumes afterwards, so a disk with the label may lack some. `adopt` runs the same step as `init`, which creates what is missing. Formatting such a disk again stays possible, and remains the only way for one that does not mount.

### D6. A shell is told its size when it is followed

The size of a terminal changes while the page has no shell to tell: when the notice that a shell has ended disappears, or while the connection is down. The page therefore states the size each time it begins to follow a shell, and on each change after that.

### D7. Attention has one threshold

The Data disk page decides once whether the disk is almost full, at less than 5 % available, and passes the tone to the summary and to the usage bar alike. `page.meter` in `luci-lib-page` takes the tone from the page, because what counts as full depends on what is measured.

## Risks / Trade-offs

- `btrfs subvolume show` in `lay_out` fails for a plain directory with a subvolume's name, and creating the subvolume then fails as well. Adoption ends with that message. Such a disk was not made by `orbyt-data`.
- The lock of `ksmbd.mountd` is advisory: another program could take it. None does.
