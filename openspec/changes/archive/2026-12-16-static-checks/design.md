# Design

## Context

- `just check` (`scripts/check.sh`) runs each check through `run`, which prints `ok` or `FAIL` and the check's own report; CI's check job runs it in the quality devShell on every push and pull request, before any build.
- LuCI loads a view or class by wrapping its source in a function whose parameters are `window`, `document`, `L` and the names its `'require <class> [as <name>]'` directives bind (`compileClass()` in luci-base's `luci.js`). LuCI's own repository lints with ESLint's recommended rules and a processor that adds the same wrapper (`eslint-plugin-luci.mjs`).
- The router's ucode imports native modules (`fs`, `uci`, `ubus`, `log`) that exist only there. `ucode -c` compiles without running; an import is resolved at compile time from the `-L` search path, and only for the file named on the command line, not for the modules it imports.
- nixpkgs' ucode is of 2025-05; it refuses statements the image's ucode, OpenWrt's pin of 2026-10-28, accepts (`ab.uc` fails to compile with it).

## Goals / Non-Goals

**Goals:**
- A mistake in LuCI's JavaScript, the device's ucode, a workflow's security or a spec fails `just check`, naming the file and the line.
- The conventions every change follows are written where OpenSpec gives them to whoever writes the next change.

**Non-Goals:**
- A formatter for JavaScript or ucode: the files follow `.editorconfig`, and no formatter for ucode exists.
- Running the device's ucode: the system suites do that on the emulated routers.
- zizmor's online audits, which need GitHub's API.

## Decisions

### D1. Four more checks, each as quiet as it can be

`zizmor`, `eslint`, `ucode` and `openspec` join `CHECKS`, after the checks they sit beside: zizmor after actionlint, ESLint and ucode after the Python checks, OpenSpec after spec-coverage. Each runs in the quality devShell, the same on a laptop and in CI.

`quiet <command...>` keeps a command's report and prints it only when the command fails: zizmor warns of YAML anchors on every run, and OpenSpec lists every item it validated. `skip <name> <why>` reports a requested check the host cannot run, as `skip  <name> (<why>)`, so a skipped check never reads as passed. `wanted <name>`, which `run` and `skip` share, tells whether a check was requested.

### D2. ESLint as LuCI lints

- `feed/luci/eslint.config.mjs` imports nothing, so the eslint of Nixpkgs runs it without a `node_modules`: it names the 64 rules of ESLint 10's recommended set (@eslint/js 10.0.1) and makes each an error, and it carries its own port of LuCI's processor. The processor reads the require directives as `luci.js` does, lints the file inside the same wrapper, then moves line 1's columns back and drops what it reports of the wrapper itself; a parse error there (a name required twice, which `luci.js` refuses too) stays.
- `sourceType: 'script'` and a global `return`, as LuCI evaluates the files; ES2026; LuCI's globals `_`, `N_`, `L` and `E`, and the browser's `window` and `document`, read-only.
- `no-useless-escape` allows an escaped `/` in a regular expression, as LuCI's configuration does, for gettext's scanner.
- An unused `eslint-disable` comment is an error.

### D3. ucode compiled as the router compiles it

- `ucode-check` (`tests/orbyt_tests/model/ucode_check.py`) takes the repository's files: every `.uc` and `.ut`, every file under `usr/share/rpcd/ucode/`, and every file of the device code (`feed/`, `files/`, `scripts/config-push.d/`) whose first line runs ucode. A module under `usr/share/ucode/` compiles with `-cmodule`, which allows `export`; a template with `-T`; anything else as a program.
- The search path is the feed's module directories (`feed/*/*/files/usr/share/ucode`), then a scratch directory of stand-ins: for each module the sources import that the repository does not have, a module exporting every name they import from it. An import of a name a repository module does not export stays an error. As ucode resolves imports only for the file it compiles, each module is also compiled on its own.
- The ucode is OpenWrt's pin, built in `flake.nix` from ucode-lang's commit: the image's syntax, not 2025's. Nixpkgs marks ucode broken on macOS, so the quality devShell has it on Linux alone and the check reports itself skipped elsewhere (D1).
- orbyt-metrics' rpcd plugin moves from `files/rpcd/` to `files/usr/share/rpcd/ucode/`, where the package installs it and where the LuCI apps keep theirs, so the check finds it by its path.

### D4. zizmor's default audits, offline

`zizmor --offline` with the default persona: the audits that need GitHub's API (known-vulnerable-actions, impostor-commit and the like) are off, so a laptop and CI need no token and see the same. Dependabot and the rule that pins every action to a commit cover the same ground. `.github/zizmor.yml` turns off one audit, self-repository: its `$/` syntax is refused by actionlint 1.7.12, and sign and publish take the repository's actions from main's checkout on purpose (release-chain-hardening D2), which `$/` would not.

### D5. OpenSpec's strict validation

`openspec validate --all --strict` validates every spec and change and the lifecycle block of `openspec/config.yaml`, and fails on a warning, such as a requirement past 500 characters. Telemetry is off. The CLI is Nixpkgs-unstable's; the skills in `.agents/skills` are what OpenSpec 2.4.1 writes, and read what an older CLI leaves out as absent.

### D6. The project's conventions in `openspec/config.yaml`

- `rules` for each artifact: a proposal's Impact says what CI runs; a delta's form, the 500 characters, MODIFIED keeping every scenario, one test per scenario; decisions numbered and cited as `<change> Dn`; tasks grouped by decision, each group with a `Verify:`, CI last.
- `operations`: tick a task once its Verify holds and push once a group is done; archive after CI has passed, and move archived requirements next to the ones they belong with.
- `lifecycle`: an action, `check`, that runs `just check`, automatically once a change is applied and before it is archived.

## Risks / Trade-offs

- [OpenWrt moves ucode] A bump of OpenWrt that moves package/utils/ucode leaves the check's ucode behind. → An older compiler refuses newer syntax loudly rather than passing it; the pin moves with the next change that meets it.
- [ESLint's recommended set changes] The rules are named in the configuration, so a new ESLint adds none by itself. → The list is ESLint 10's; a later major version is a reviewed change.
- [Stand-ins] A stand-in exports whatever the sources import, so a misspelt name of a native module passes the check. → The system suites run every program on the emulated routers.
