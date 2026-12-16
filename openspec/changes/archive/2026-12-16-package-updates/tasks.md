# Tasks

## 1. Packages (design D1–D3)

- [x] 1.1 Openwrt patches 0069 (libcap 2.78) and 0070 (util-linux 2.42.4), backports of OpenWrt's main branch.
- [x] 1.2 Packages patches 0049 (libseccomp 2.6.2), 0050 (btrfs-progs 7.3), 0051 (acme.sh 3.1.8, backport), 0053 (libcap-ng 0.9.6), 0054 (glib2 2.90.2), 0055 (gpgme 2.3.1); 0022's acme.sh patch refreshed for 3.1.8.

  Verify: each series applies with `just patch` on its pinned tree; each `PKG_HASH` matches the source and the independent hash of D3; each changed package compiles for the R4S.

## 2. Certificate keys (design D4)

- [x] 2.1 Packages patch 0052: acme-common's default key type `ec384`.
- [x] 2.2 `scripts/config-init.d/uci/acme.uci.tmpl`: `key_type` `ec384`.
- [x] 2.3 `tests/services/test_certificates.py`: the scenario's test.

  Verify: `just check` passes; services/certificates passes in CI on both boards.

## 3. Documents

- [x] 3.1 `docs/patches.md`: the write-ups of the `Pending` patches; `docs/services.md`: the key's type.

  Verify: `just check` (upstream-pinning reads the write-ups).

## 4. Verification

- [x] 4.1 CI on the branch: every suite passes on both boards.
- [x] 4.2 The run's row in `docs/ci.md`.
