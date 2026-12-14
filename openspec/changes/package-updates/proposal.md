# Proposal

## Why

On 2026-12-14 the maintainer asked which of OpenWrt's packages in the image lag far behind their upstream, as fortify-headers did ("openwrt还有哪些像fortify-headers一样非常老的没有跟进上游的"). The survey, at the pins of 2026-12-07, found eight libraries and tools whose OpenWrt package has not followed a year or more of upstream releases, several of them with security fixes:

- **libseccomp** 2.5.5 (2023-12), crun's and podman's seccomp filters: 2.6.1 and 2.6.2 fix seven advisories, three of them filters that act otherwise than their rules say; 2.5.5's system call table ends at Linux 6.7.
- **btrfs-progs** 6.11 (2024-09), the data disk's mkfs, subvolumes and checker.
- **acme.sh** 3.1.4: 3.1.7 stops values a CA sends from running as shell code. 3.1.8 refuses to make a new ec-256 key without `--force`, which OpenWrt's wrapper asks for by default.
- **util-linux** 2.42.2 (libmount, libblkid, nsenter) and **libcap** 2.69: CVEs that OpenWrt's main branch fixed after the pin.
- **libcap-ng** 0.8.4 (miniupnpd), **glib2** 2.88.1 (conmon) and **gpgme** 2.1.2 (podman): memory safety, a denial of service and a double free.
- **libuv** 1.48 (ttyd): ttyd and with it libuv leave the image in the change that replaces ttyd (2026-12-14), so libuv is left as it is.

Asked whether acme.sh 3.1.8 makes P-384 keys by default, the maintainer decided: "全部升级，证书密钥用ec-384吧" (upgrade them all, and ECDSA P-384 for the certificates' keys).

## What Changes

- **Each package at its latest stable release**, one patch of the series each: openwrt 0069 (libcap 2.78) and 0070 (util-linux 2.42.4), backports of OpenWrt's main branch; packages 0049 (libseccomp 2.6.2), 0050 (btrfs-progs 7.3), 0051 (acme.sh 3.1.8, a backport), 0053 (libcap-ng 0.9.6), 0054 (glib2 2.90.2) and 0055 (gpgme 2.3.1). Packages 0022's patch to acme.sh is refreshed for 3.1.8.
- **Certificate keys on ECDSA P-384**: acme-common's default key type is `ec384` (packages 0052), and the config push's template sets `key_type` to `ec384` for its certificate.
- **Left out, with reasons in the design**: what OpenWrt's weekly bump brings within days (dropbear 2026.95, ucode, binutils 2.47), packages whose upstream itself stopped (wsdd2, ttyd, lzo), and libuv, which only ttyd uses.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `services/certificates`: keys on ECDSA P-384 (new requirement).

## Impact

- `patches/openwrt/0069`, `0070`; `patches/packages/0049`–`0055`, `0022` (its acme.sh patch refreshed).
- `scripts/config-init.d/uci/acme.uci.tmpl`: `key_type` `ec384`.
- Tests: `tests/services/test_certificates.py` (one scenario).
- `docs/patches.md` (the write-ups of the `Pending` patches), `docs/services.md` (Certificates).
- CI: a change to the series starts the full build. The host stage's cache key stays: no patch touches `tools/`, `toolchain/`, Go or Rust (tools/util-linux, a host tool, stays at 2.42.2).
- The private repository's template, `uci/acme.uci.tmpl` in orbyt-config, sets `key_type` `ec384` the same way, in a change of its own.
