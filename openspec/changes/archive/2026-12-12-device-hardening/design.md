# Design

## Context

- The health check (`orbyt-healthcheck`) decides whether a trial boot stays. Its built-in checks look for listening TCP sockets in `/proc/net/tcp` and `tcp6`, on the LAN address or every address.
- honk (v0.1.0-beta.7) routes the router's own traffic at the WAN's egress. A packet whose mark is honk's socket mark (`so_mark_from_dae`, 0x100 by default) is honk's own and leaves as it is; patch 009 lets it on to the next program of the hook, qosify's. A forwarded packet was routed at the LAN side's ingress, where its mark is the host's (none).
- The kernel's WireGuard gives each packet it sends the interface's `fwmark` (`skb->mark`, `send4`/`send6`); netifd passes `option fwmark` through as `FwMark`. No policy rule of the router matches 0x100: honk's tproxy rule is 0x8000000, Tailscale's mask 0xff0000.
- honk's rules have no matcher for a packet the router itself sends, nor for a mark: `pname` names a process, which kernel WireGuard is not, and `sip` cannot tell the tailnet's 100.64.0.0/10 from a carrier-grade NAT's WAN address.
- `config/marks.tsv` gives each mark bit one owner, and `scripts/marks.sh` refuses a mark in a template of another package.

## Goals / Non-Goals

**Goals:**
- An upgrade stays on a router whose configuration moves the web interface.
- Only WireGuard's own packets skip honk's rules.
- No file root reads or writes can be put in its way by another user.
- No forced upgrade writes an image the router does not trust.

**Non-Goals:**
- The release manifest's version, channel and rollback protection: the release chain's change.
- Migrating configurations kept through an upgrade: the maintainer waived compatibility.

## Decisions

### D1. The health check reads the servers' ports

The ports are those of every enabled dropbear instance (`Port`, 22 when unset) and of `uhttpd.main`'s `listen_http` and `listen_https` (an entry's port after its last colon: `80`, `0.0.0.0:80`, `[::]:80`), 22 and 80 when none is configured. A server passes when it listens on one of its ports: uhttpd binds every address at its start, so one bound shows it up, and an address the administrator binds elsewhere (loopback) does not fail the LAN. Read on each round of checks, as the limits are.

### D2. WireGuard by honk's bypass mark

`wg0` carries `fwmark` 0x100, which honk's WAN egress passes as its own connections. The mark is honk's (`config/marks.tsv`), so its value lives in honk's package: `honk.sh` publishes `HONK_BYPASS_MARK`, and `92-orbyt-services` sources it, as it sources orbyt-data's paths. honk's entry loses the port rule, so it no longer reads the network configuration, and honk no longer reloads on its change; the config push reloads the network alone.

Alternatives considered: `!sip(<tailnet>)` beside the port (a carrier-grade NAT WAN in 100.64.0.0/10 is the tailnet's range); an nftables rule marking the router's output from the ports (a port list to keep in step and a firewall reload for each change); a uci-defaults of honk's package marking every WireGuard interface (it would run before 92 makes wg0, or depend on the order of names, and still miss an interface added later).

### D3. zsh's dump in the user's cache

`${XDG_CACHE_HOME:-${HOME}/.cache}/zsh/zcompdump`, its directory made 700: no one else writes there. compinit writes the dump only when the completion functions change, so the overlay takes a write per package change, against the history file's every command.

### D4. The push's copy in /var/run

`/var/run` (`/tmp/run`) is root's, 755: no other user makes an entry there, so removing the last copy and making the new one cannot be raced. The workstation's side is unchanged.

### D5. A missing or bad signature is broken

`orbyt_ab_check_image`, the platform's image check, runs `fwtool_check_signature` first and returns 74 on its failure, which `validate_firmware_image` reports as not forceable; sysupgrade and LuCI then refuse it with or without force. `fwtool_check_signature` honours `REQUIRE_IMAGE_SIGNATURE` (`orbyt-release.sh`), so an image built without the requirement checks as before. A dev image goes onto a router that runs a release once the router trusts the dev build's key, as an explicit act, or by its factory image.

### D6. The data disk nosuid,nodev

Added to `ORBYT_DATA_OPTIONS`, which orbyt-data writes into `fstab.orbytdata.options`. A container's root filesystem is an overlay mount of its own, which the flags of the disk's mount do not reach; its volumes are bind mounts, which take them.

## Risks / Trade-offs

- [A WireGuard interface added later without the mark] → its packets go by the rules, as any of the router's traffic; `docs/ops.md` names the option.
- [A setuid program in a container's volume] → it runs with its caller's rights; images' own programs, in the overlay, are unaffected.
- [Forcing a dev image onto a release router] → refused; trusting the dev key, or the factory image, replaces it (`docs/release-flow.md`).
- [A configuration kept through an upgrade] → keeps the old wg0 and mount options until it is made fresh.
