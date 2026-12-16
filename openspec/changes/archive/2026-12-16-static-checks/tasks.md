# Tasks

## 1. The checks (design D1, D4, D5)

- [x] 1.1 `scripts/check.sh`: `zizmor`, `eslint`, `ucode` and `openspec` in `CHECKS`; `quiet`, `skip` and `wanted`. `flake.nix`: eslint, zizmor and the OpenSpec CLI in the quality tools. `.github/zizmor.yml`.
- [x] 1.2 `docs/conventions.md`: the four checks in the table of rules.

  Verify: `just check` passes; zizmor's default audits find nothing; `openspec validate --all --strict` passes; `test_a_workflow_on_a_dangerous_trigger_fails` and `test_a_requirement_past_openspec_s_limit_fails` pass.

## 2. LuCI's JavaScript (design D2)

- [x] 2.1 `feed/luci/eslint.config.mjs`: ESLint 10's recommended rules, the require processor, LuCI's globals.
- [x] 2.2 The einat and tailscale views: the three assignments nothing reads.

  Verify: the eslint check passes on the nine scripts; `test_a_view_using_a_class_it_does_not_require_fails` passes.

## 3. The device's ucode (design D3)

- [x] 3.1 `flake.nix`: the ucode of OpenWrt's pin, on Linux. `ucode-check` (`tests/orbyt_tests/model/ucode_check.py`): the sources, their flags, the stand-ins.
- [x] 3.2 orbyt-metrics: the rpcd plugin at `files/usr/share/rpcd/ucode/`.

  Verify: the ucode check compiles the seventeen sources; with nixpkgs' ucode of 2025-05, `ab.uc` fails; `test_an_import_its_module_does_not_export_fails` and `test_a_host_without_ucode_skips_its_check` pass.

## 4. OpenSpec's configuration (design D6)

- [x] 4.1 `openspec/config.yaml`: rules for each artifact, guidance for apply and archive, the `check` lifecycle action. The skills as OpenSpec 2.4.1 writes them.

  Verify: `openspec lifecycle actions` lists `check` at `change.apply.completed` and `change.archive.before`; `openspec instructions tasks` shows the tasks rules; a lifecycle mode OpenSpec does not know fails the openspec check.

## 5. Verification

- [x] 5.1 CI on the branch: the check job, and every suite on both boards.

  Verify: every job passes; the run is recorded in `docs/ci.md`.
