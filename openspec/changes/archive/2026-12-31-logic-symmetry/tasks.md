# Tasks

## 1. A node as its link asks for it (design D1, D2)

- [x] 1.1 Read a link's security, its TLS flags and its server name in `stream.rs`, for both backends.
- [x] 1.2 Leave out, under `sing-box`, a node of any protocol whose link pins a certificate or sets ECH.
- [x] 1.3 Read flags and authorities in `text.rs` alone, and take a parameter's first value that is not empty.
- [x] 1.4 Walk the model's groups by one pair of methods, `Group::inside` and `Group::find`, and drop what guarded against cycles that the model's check refuses.
- [x] 1.5 Extend `testing/links.toml`, which CI also gives to both backends' own configuration checks.

  Verify: `cargo test` passes for `orbyt-proxy`.

## 2. The name in mDNS (design D3)

- [x] 2.1 Answer a probe with a record multicast 250 ms ago or earlier.

  Verify: `cargo test` passes for `orbyt-discovery`.

## 3. The device and the push (design D4, D5)

- [x] 3.1 Remove `/etc/fw_env.config` when the preinit hook cannot write it, and say so in the kernel log.
- [x] 3.2 Undo a cut-off push of the Pods in `orbyt-containers serve` alone, which runs once the data disk is mounted.
- [x] 3.3 Refuse `uci/orbyt-proxy.uci.tmpl`, and check every secret by one helper that prints one line.
- [x] 3.4 Correct `docs/ab-layout.md` and `docs/ops.md` where they said otherwise than the code.

  Verify: `just unit-test` passes with `test_ab_environment.py` and the new cases of `test_config_push.py`.

## 4. The tests' own code

- [x] 4.1 Run host commands through `orbyt_tests.model.process`, so a failure shows the command's output.
- [x] 4.2 Flatten the check of the paths that documents name.

  Verify: `just check` passes.

## 5. Verification

- [x] 5.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number (PR #98: `build` run `#52936440759`).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
