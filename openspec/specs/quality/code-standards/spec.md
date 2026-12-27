# quality/code-standards Specification

## Purpose
Define uniform, enforced standards across the repository—consistent formatting, passing static checks, common script structure, strict module layering, and symmetric naming—verified by a single command locally and in CI.

## Requirements

### Requirement: Uniform formatting
Code in the repository SHALL use fixed formatters and be committed in formatted form:
- shell scripts use `shfmt` (POSIX dialect);
- Nix expressions use `nixfmt`;
- Python code uses `ruff format`;
- Rust code uses `rustfmt`;
- all text files follow `.editorconfig`.

Any difference from the formatter output MUST fail the check.

#### Scenario: Unformatted code committed
- **WHEN** the indentation of a shell script differs from shfmt's output
- **THEN** the format check fails and shows the diff that needs to be applied

### Requirement: All static checks pass
Code in the repository SHALL pass all static checks:
- `shellcheck` (including optional checks enabled in `.shellcheckrc`);
- `ruff check` (all rules enabled, with documented exclusions only);
- `ty` and `tach`;
- `actionlint` and `zizmor` workflow audits;
- strict OpenSpec validation of specs, changes, and project configuration;
- `forbidden-patterns` checks, including rejecting historical `<change> Dn` decision citations outside `openspec/changes/archive/`.

#### Scenario: New static check warning
- **WHEN** a script gains a new shellcheck warning
- **THEN** the check fails and names the file, line number, and rule code

#### Scenario: A workflow on a dangerous trigger
- **WHEN** a workflow runs on `pull_request_target`
- **THEN** the zizmor check fails and names the workflow, the line and the audit

#### Scenario: A requirement past OpenSpec's limit
- **WHEN** a requirement's text grows past 500 characters
- **THEN** the openspec check fails and names the spec

#### Scenario: Historical design citation outside the archive
- **WHEN** a file outside `openspec/changes/archive/` cites a design decision in `<change> Dn` form
- **THEN** the forbidden-patterns check fails and names the file and line

### Requirement: No secret in what is committed
`just check` SHALL scan the repository's git history and every tracked or staged file for secrets. It SHALL fail if any secret is detected or if the history or file set cannot be scanned completely.

#### Scenario: A secret in a new file
- **WHEN** a file that is neither committed nor ignored holds a secret
- **THEN** `just check` fails and names the file, without printing the secret

#### Scenario: Files that cannot be scanned
- **WHEN** the files about to be committed cannot be read or copied for the scan
- **THEN** `just check` fails

#### Scenario: A history that cannot be read
- **WHEN** a commit of the history is missing from the repository
- **THEN** `just check` fails

### Requirement: LuCI JavaScript linted as LuCI loads it
LuCI application and theme JavaScript SHALL pass ESLint's recommended ruleset with every rule enforced as an error. Each file SHALL be linted inside the wrapper function LuCI uses at load time so `'require ...'` directives declare their bound identifiers and undeclared names fail as undefined.

#### Scenario: A view uses a class it does not require
- **WHEN** a LuCI view uses `form` without its `'require form'` directive
- **THEN** the eslint check fails and names the view, the line and the rule

### Requirement: Device ucode compiles as the router's
All device `ucode` files (feed programs, modules, `rpcd` plugins, theme templates, and the device side of `config-push`) SHALL compile cleanly with the `ucode` version pinned by OpenWrt. Any import from a repository module SHALL reference only symbols exported by that module. On hosts lacking that `ucode` binary, the check SHALL report skipped rather than passed.

#### Scenario: A program imports a name its module does not export
- **WHEN** a device program imports from `orbyt.ab` a name the module does not export
- **THEN** the ucode check fails and names the program and the missing name

#### Scenario: A host without the router's ucode
- **WHEN** the ucode check runs where no ucode is on the path
- **THEN** it reports the check skipped, and the checks pass

### Requirement: Common script skeleton
Every shell script under `scripts/` SHALL follow a fixed opening structure:
1. a one-line purpose comment and a `# Usage:` line;
2. `set -eu` strict mode;
3. `core.sh` sourcing followed by `use` for required library modules;
4. argument parsing;
5. host, working-directory, and environment guards;
6. main execution logic.

#### Scenario: New script added
- **WHEN** a new script is added
- **THEN** its opening structure matches the existing scripts, and the check reports any missing part

### Requirement: Every shell function introduced by its name
Every function in `scripts/` and `scripts/lib/` SHALL be preceded by a comment whose first line begins with the function name, its parameters, and a concise summary of its behavior. `just check` SHALL fail on any function lacking that header comment, naming the file and function.

#### Scenario: A function without its comment
- **WHEN** the comment above a library function no longer starts with its name
- **THEN** `just check` fails and names the module and the function

### Requirement: Init scripts set what rpcd reads where it reads it
Every procd init script in the image SHALL state its name and purpose on line 2, then define `START`, optional `STOP`, and `USE_PROCD` in that order within the first 11 lines, matching the prefix `rpcd` scans when listing services. `just check` SHALL fail on any init script violating this layout, naming the file and setting.

#### Scenario: A setting past rpcd's reach
- **WHEN** an init script's header grows until `USE_PROCD` stands past its eleventh line
- **THEN** `just check` fails and names the script and `USE_PROCD`

### Requirement: Symmetric naming
- Operations with an inverse SHALL be named in symmetric pairs (such as `mount`/`unmount`, `pack`/`unpack`, `up`/`down`).
- `just` recipe names SHALL match their corresponding script names one-to-one.
- Object-scoped scripts SHALL use `<object>-<verb>` naming, while pipeline stages use a single verb.
- Project environment variables SHALL use the `ORBYT_` prefix.

#### Scenario: Unpaired operation
- **WHEN** the repository has a command that mounts the build directory
- **THEN** a matching unmount command also exists, and the two are named symmetrically

### Requirement: One command to check and format
`just check` SHALL execute all formatters and static analyzers in read-only mode without modifying files; `just fmt` SHALL apply all formatters. Both commands SHALL run on Linux and Apple-silicon macOS. CI SHALL run `just check` on every push and fail on any violation.

#### Scenario: Format then check
- **WHEN** `just fmt` runs first, then `just check`
- **THEN** all format-related checks in `just check` pass

### Requirement: Scripts load what they call
Shared shell helpers SHALL be organized by domain under `scripts/lib/`. Every script and library module SHALL explicitly load via `use` each module whose functions it invokes. Functions operating on a build tree SHALL receive the tree path as an explicit argument rather than reading a global variable.

#### Scenario: Script calls a function it does not load
- **WHEN** a script calls a library function that none of the modules it loads, directly or through their own dependencies, provides
- **THEN** `just check` fails and names the script and the function

### Requirement: Layered test harness
The test harness under `tests/orbyt_tests` SHALL be organized into four strict layers from bottom to top: `model` (repository and build artifacts as data), `sandbox` (emulated network environment), `device` (emulated router), and `services` (online router services). A module SHALL import only from its own layer or lower layers, including type-checking imports.

#### Scenario: Harness module imports from a higher layer
- **WHEN** a module of the harness imports from a layer above its own
- **THEN** `just check` fails and names the module and the import

### Requirement: Modules read top-down
Every Python module in `tests/` and every shell script or library module in `scripts/` SHALL define each helper function before the first function that calls it. `just check` SHALL fail whenever a callee is defined below its first caller, naming the file and both functions.

#### Scenario: A helper below its caller
- **WHEN** a test module defines a helper below the test that calls it
- **THEN** `just check` fails and names the module, the helper and the test

### Requirement: No dead code in the host-side code
Every shell library function SHALL have at least one caller in a script, library module, test, workflow, or `justfile`, and every test-harness module SHALL be imported by the harness or a test (or configured as an entry point or plugin). Superseded code SHALL be deleted cleanly without compatibility aliases.

#### Scenario: Library function that nothing calls
- **WHEN** a library module defines a function that no script, other module or test calls
- **THEN** `just check` fails and names the module and the function

#### Scenario: Harness module that nothing imports
- **WHEN** a module of the test harness is imported neither by the harness nor by a test, nor named as an entry point
- **THEN** `just check` fails and names the module

### Requirement: Documents name files that exist
Every repository file path named in `README.md`, `docs/*.md`, `openspec/specs/`, or `tests/verified-elsewhere.toml` SHALL exist in the repository, and `just check` SHALL fail on any missing path. Supply-chain review documents under `docs/supply-chain/`, which cite upstream paths, are exempt.

#### Scenario: A document that names a file that is gone
- **WHEN** a document names a test module that has been split into others
- **THEN** `just check` fails and names the document, the line and the path

### Requirement: Device code handles structured data in ucode
Device code in `feed/`, `files/`, and `scripts/config-push.d/` SHALL parse and emit JSON, `ubus`, and UCI data in `ucode`. It MUST NOT invoke `jshn` or `jsonfilter`, nor reference `/etc/opkg`. Entry points whose callers require POSIX shell (`init.d` scripts, `uci-defaults`, and `sysupgrade` hooks) remain POSIX `sh`.

#### Scenario: jsonfilter in a device script
- **WHEN** a device script of this project calls jsonfilter, sources jshn or names `/etc/opkg`
- **THEN** the check fails, and names the file and line

### Requirement: Python on the free-threaded interpreter
The Python test suite SHALL run on free-threaded CPython 3.15 managed by `uv`, with linters and test runners (`ruff`, `ty`, `tach`, `pytest`) pinned to exact versions and other dependencies locked to releases at least seven days old. Importing the full test harness and its dependencies MUST leave the GIL disabled.

#### Scenario: A dependency turns the GIL back on
- **WHEN** the tests' Python imports every dependency the tests use
- **THEN** the interpreter is a free-threaded 3.15 build and reports the GIL disabled

### Requirement: Rust checked at its minimum version
The Rust workspace under `crates/` SHALL pass `rustfmt` and `clippy` (with workspace lints enabled and warnings denied) using the quality environment's Rust toolchain, which defines the workspace's minimum supported Rust version. Crate unit tests SHALL run during `just unit-test`. Non-Linux hosts SHALL report `clippy` skipped rather than passed.

#### Scenario: A Rust warning
- **WHEN** a daemon's code gains a warning of the workspace's lints
- **THEN** the clippy check fails and names the file, the line and the lint

#### Scenario: Unformatted Rust
- **WHEN** a daemon's code is committed unformatted
- **THEN** the rustfmt check fails and names the file, and the formatter's rustfmt fixes it

### Requirement: The formatters see what the checks see
`just fmt` and `just check` SHALL select target files through a single shared definition so every formatting discrepancy reported by `just check` is fixed by `just fmt`.

#### Scenario: A preinit hook badly indented
- **WHEN** a shell hook of the image that its name does not mark as shell (a preinit hook) is indented against shfmt's style
- **THEN** `just check` fails on it, and `just fmt` fixes it

### Requirement: Text I/O names its encoding
Every text file read or write and every text-mode subprocess in `tests/` SHALL pass an explicit encoding (`encoding="utf-8"`). Any test or harness module relying on the default locale encoding SHALL fail under `EncodingWarning` enforcement regardless of UTF-8 mode, while third-party dependency internals remain unaffected.

#### Scenario: A test writes text without naming its encoding
- **WHEN** a unit test writes a text file without naming its encoding
- **THEN** the test fails, and its report names the default encoding's warning
