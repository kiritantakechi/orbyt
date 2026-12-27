# Tasks

## 1. The model (design D1, D4, D5)

- [x] 1.1 Every key optional in a file; the files merged value by value, named entries by their names, each entry without one with its place in its file.
- [x] 1.2 `via` in `[[group]]`; the check of what a group reaches: cycles, four nodes, eight groups.
- [x] 1.3 Errors after the merge name the entry, or the file and the line.

  Verify: `cargo test -p orbyt-proxy`: the tests of `model/`.

## 2. The plan and the renderers (design D2, D3)

- [x] 2.1 `plan.rs`: the nodes by their ways, each group's choices and default, the nodes left out; `Dialer` for what a backend says of its own.
- [x] 2.2 honk: an entry equal to another by what honk knows a node by; the nodes that go behind another; a group with an `exit` for each.
- [x] 2.3 sing-box: an outbound with a `detour` for each.

  Verify: `cargo test`, `cargo clippy --all-targets -- -D warnings`, `cargo fmt --check` in `crates/`; honk's and sing-box's own checks of the links of `testing/links.toml` behind thirteen kinds of node, as the second node and as the third.

## 3. The firmware's model (design D6)

- [x] 3.1 `/usr/share/orbyt-proxy` in the image, four files; `/etc/orbyt-proxy` empty; the engine's order of the two.
- [x] 3.2 `scripts/config-init.sh` starts the private repository with them.
- [x] 3.3 `feed/utils/orbyt-daemons` up a release.

  Verify: `tests/unit`; `config-init.sh` in a scratch directory: each file decrypts to the firmware's.

## 4. Tests (design D7)

- [x] 4.1 The sandbox's second exit; the chain and the corpus behind a group against each backend; an entry in two files; the firmware's model.
- [x] 4.2 The upgrade drill compares the model's directory.

  Verify: `just check`; `just unit-test`; the suites `sing-box-engine` and `honk-engine` in CI.

## 5. Documents

- [x] 5.1 `docs/ops.md`: the model's files, `via`, chains and where the backends differ; `docs/patches.md`: honk's patch 011.

## 6. Verification

- [x] 6.1 CI on the branch: every suite passes on both boards.
- [x] 6.2 The run recorded here.

  Seen: build 51988291824 on a6a2aa02 (2026-12-26), every suite and both drills, each job on its first attempt.
