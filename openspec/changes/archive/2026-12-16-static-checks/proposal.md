# Proposal

## Why

`just check` runs seventeen checks, but four kinds of code in the repository go through none of them:

- **LuCI JavaScript.** The nine scripts of the LuCI apps and the theme are checked by nothing: a mistyped name shows only in a browser's console. ESLint's recommended rules find three assignments in two views that nothing reads.
- **Device ucode.** Seventeen programs, modules, rpcd plugins and templates run only on the router. A syntax error, or an import of a name a module no longer exports, shows when the router first runs the file, hours into a CI build or on a router.
- **The workflows' security.** actionlint checks the workflows' syntax and expressions, not their security: dangerous triggers, credentials a checkout leaves behind, template injection, unpinned actions.
- **The specs.** OpenSpec's strict validation (a requirement within 500 characters, a MODIFIED requirement keeping its scenarios) runs only when someone runs it; spec-coverage checks the tests' markers, not the specs.

And `openspec/config.yaml` holds only the project's context: the conventions every change follows (numbered decisions, a Verify for each group of tasks, CI as the last task) live in the archived changes alone, where a new change's author has to find them.

## What Changes

- Four checks join `just check`, and so CI's check job:
  - `zizmor`: zizmor's default audits of `.github`, offline, with one audit off and its reason in `.github/zizmor.yml`.
  - `eslint`: ESLint's recommended rules, every one an error, on `feed/luci`, each file linted inside the function LuCI wraps it in (`feed/luci/eslint.config.mjs`).
  - `ucode`: `ucode-check` compiles each ucode source of the device with the ucode OpenWrt pins, the router's native modules replaced by stand-ins. On macOS, where Nixpkgs builds no ucode, it reports itself skipped.
  - `openspec`: OpenSpec's strict validation of every spec and change, and of the project configuration.
- A check whose report matters only when it fails prints it only then.
- The quality devShell gains eslint, zizmor, the OpenSpec CLI and, on Linux, that ucode.
- The three unread assignments go. orbyt-metrics' rpcd plugin moves to the path it installs to, as the LuCI apps' plugins are kept, so the check finds it by its path.
- `openspec/config.yaml` gains rules for each artifact, guidance for applying and archiving, and a lifecycle action that runs `just check` once a change is applied and before it is archived. The OpenSpec skills as OpenSpec 2.4.1 writes them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality/code-standards`: "All static checks pass" names zizmor and OpenSpec's validation, with a scenario each; two new requirements, "LuCI JavaScript linted as LuCI loads it" and "Device ucode compiles as the router's".

## Impact

- `scripts/check.sh`, `flake.nix`, `.github/zizmor.yml`, `feed/luci/eslint.config.mjs`, `tests/orbyt_tests/model/ucode_check.py` (a `ucode-check` command of the tests' package), `openspec/config.yaml`, `.agents/skills/openspec*`.
- `feed/luci`: two views (LuCI's packages take their version from luci.mk); `feed/utils/orbyt-metrics`: the plugin's source path, its installed files unchanged.
- `tests/quality/test_code_standards.py`: a test for each new scenario; `docs/conventions.md`: the four checks.
- CI: the check job runs the new checks; the change touches the feed, so its pull request runs the full build.
