# Design

## Context

The 2026-12-18 review held each patch to its upstream's conventions: OpenWrt's commit checks and `make package/<name>/refresh` for the OpenWrt series, Conventional Commits for honk, and each upstream's own idioms for code.

## Decisions

### D1. Package patches in OpenWrt's refresh form

A package patch is regenerated with quilt at the pinned source, with the options OpenWrt's quilt.mk uses (`QUILT_DIFF_OPTS=-p`, `refresh -p ab --no-index --no-timestamps`), under a header of From, Date and Subject, its message, `---`, and the diff. A patch written here takes its series patch's date where it had none. A backport (the two kconfig patches from Linux) keeps upstream's header. The header still lets the patch be taken with `git am` by its own project.

### D2. One form for the series, numbers kept

Every series patch is git format-patch output of its series commit (`--zero-commit --no-signature`, abbreviation 7), as `scripts/lib/upstream.sh` applies it. A shorter subject renames the file; the number, the patch's identity, stays.

### D3. Upstream's idiom first

Code in a patch follows the file it changes. procd uses `pipe()` and `fcntl()` where a newer program would call `pipe2()`, honk's netlink parser `try_into().expect("four bytes")`, ddns-scripts one-line awk programs: the patches keep those. procd.sh already calls `jsonfilter -s`, so the patches do too.

### D4. The maintainer's real name

A patch written here names its author Takechi Kiritan, the maintainer's name, at the same address, in From and Signed-off-by, and the kernel patches' `[name: note]` lines name the same person; so does `PKG_MAINTAINER` of every package in Orbyt's feed. OpenWrt's packages and LuCI ask for a real name, LuCI a first and a last. A patch by someone else keeps its author. The series is exported anew (D2), so the `index` lines of the package patches it adds follow their new text.
