# Design

## Context

OpenWrt's packages follow their upstream as their maintainers find time, and some have none: libseccomp's and btrfs-progs' last bumps are of 2024. The image takes OpenWrt's trees at weekly pins (`upstream.lock`), so a package OpenWrt leaves behind stays behind in the image too, however the pins move.

## Goals / Non-Goals

**Goals:** every package of the survey at its upstream's latest stable release, in a form OpenWrt could take; the certificates' keys on P-384, which acme.sh 3.1.8 requires for a new key.

**Non-Goals:** packages that OpenWrt's weekly bump brings within days, or whose upstream itself stopped; host tools (`tools/`), whose versions do not reach the image.

## Decisions

### D1. One patch per package, a backport where OpenWrt moved

Each update is a patch of the series for the tree that holds the package, so that each can be checked, dropped or taken upstream on its own. Where OpenWrt's main branch already moved past the pin (libcap e2bc806f, util-linux 9622fcd5, acme.sh 68508b4), the patch is that commit, `Backport`; the weekly bump that reaches it drops the patch, as with other backports (`docs/patches.md`). The others are `Pending`, with a write-up each.

Alternative: waiting for OpenWrt. Rejected for these: libseccomp and btrfs-progs have no active maintainer, and the backports fix CVEs that would wait for a pin that may take a week or more.

### D2. The latest stable release, also across a minor series

Each package goes to its upstream's latest release, not the last of its old series: glib2 to 2.90.2, GLib's current stable series, API- and ABI-compatible with 2.88, whose 2.90.2 is a security release; btrfs-progs to 7.3. libcap-ng goes to 0.9.6, not 1.0 of 2026-12-01, which no distribution carries yet.

### D3. Sources whose hash anyone can check

Each `PKG_HASH` is checked against a source other than the tarball itself: nixpkgs, Buildroot, FreeBSD or Void hold the same hash for libseccomp, btrfs-progs, libcap-ng, glib2 and gpgme; acme.sh's, libcap's and util-linux's are OpenWrt's own. libcap-ng is taken as GitHub's archive of its release tag, as acme.sh already is: its bytes follow from the tag (`git archive | gzip -n`), and its releases are tags alone. The tag lacks NEWS, which automake requires; preparing the source makes it, as the project's `autogen.sh` does.

### D4. Certificate keys on ECDSA P-384

acme.sh 3.1.8 refuses `--keylength ec-256` without `--force`, after Let's Encrypt's advice to default to P-384, and OpenWrt's wrapper passes the configured key type, `ec256` when none is set. So acme-common's default goes to `ec384` (packages 0052), which makes a certificate without `key_type`, as LuCI's new ones are, issuable again; and the config push's template sets `key_type` to `ec384`, so that the router's certificate does not rest on a default. A certificate issued on P-256 before keeps its key until its renewal, when acme.sh 3.1.8 moves it to a new P-384 key by itself; the account's key, made on the first issuance, is P-384 by acme.sh's default.

Alternative: `--force` for P-256. Rejected: it keeps the key size Let's Encrypt advises against, and `--force` also renews a certificate that is not due.

### D5. What waits

dropbear 2026.95 (2026-12-09), ucode's master and binutils 2.47 are days or weeks ahead of the pin: OpenWrt's weekly bump brings them sooner than a patch here would be reviewed. wsdd2 (its repository deleted), ttyd 1.7.7 and lzo 2.10 have no newer upstream release to take. libuv 1.53.0 was prepared and left out: ttyd, its only user in the image, leaves the image in the change that replaces it with a daemon of the project's own, and libuv with it.

## Risks / Trade-offs

- [glib2 2.90 is a new minor series] → its API and ABI are 2.88's; conmon, its one user in the image, starts every container in the containers' suite.
- [btrfs-progs 7.x makes the block group tree by default] → the kernel (6.18) mounts it since 6.1; a data disk made before keeps its features; the data disk's tests make and mount one.
- [libcap 2.78's flags] → OpenWrt reverted 2.77 for a link failure on powerpc 464fp alone; 2.78's package takes its flags from the make environment, which is how the sanitizer builds pass theirs.
