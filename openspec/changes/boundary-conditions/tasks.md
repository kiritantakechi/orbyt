# Tasks

## 1. Subscriptions (design D1, D2)

- [x] 1.1 Encode a link's transport, and omit a node whose server cannot be written in quotes, in `crates/orbyt-proxy/src/honk/node.rs`.
- [x] 1.2 Pass over interim responses in `crates/orbyt-proxy/src/http/response.rs`.

  Verify: `cargo test -p orbyt-proxy` passes with a case for each.

## 2. File sharing (design D3)

- [x] 2.1 Add `patches/packages/0019-ksmbd-tools-let-the-kernel-say-who-holds-the-lock.patch`, move the patches after it up by one, and describe it in `docs/patches.md`.
- [x] 2.2 Cover `@spec("services/file-sharing", "No other process taken for the server", "Its PID another process's")`.

  Verify: `just patch` applies the series, and the `containers` suite passes.

## 3. Interruptions (design D4, D5)

- [x] 3.1 Sync each file of the DERP server before it takes its name.
- [x] 3.2 Create the missing subvolumes on adoption, and list disks with a medium alone.
- [x] 3.3 Cover `@spec("storage/data-disk", "An interrupted set-up is completed by adoption", "Set-up cut short by a power cut")`.

  Verify: `just unit-test` passes with `tests/unit/test_data_disk.py` and the new case of `tests/unit/tailscale/test_derper.py`, and so does the `storage` suite.

## 4. Pages (design D6, D7)

- [x] 4.1 Tell a shell its size when the page begins to follow it.
- [x] 4.2 Warn of a data disk that is almost full, offer to stop a degraded Pod, fold the omitted nodes, and give the settings of every page the same spacing.
- [x] 4.3 Translate the new strings into Simplified Chinese.
- [x] 4.4 Cover the scenarios of `services/web-terminal` and `firmware/web-pages` in a browser.

  Verify: `just check` passes, and so do the `services` suite and the suite of the web pages.

## 5. Verification

- [ ] 5.1 Pass CI on the pull request across `check` and every system-test suite on both boards, and record the workflow run.

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
