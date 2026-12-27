# quality/code-standards Specification

## Purpose
Define uniform, enforced standards for all code in the repository: consistent formatting, passing static checks, a common script structure, and symmetric naming, checked by one command and enforced in CI.

## Requirements

### Requirement: Uniform formatting
Code in the repository SHALL use fixed formatters and be committed in formatted form:
- shell scripts use shfmt (POSIX dialect);
- Nix uses nixfmt;
- Python uses ruff format;
- all text files follow `.editorconfig`.

Any difference from the formatter output MUST fail the check.

#### Scenario: Unformatted code committed
- **WHEN** the indentation of a shell script differs from shfmt's output
- **THEN** the format check fails and shows the diff that needs to be applied

### Requirement: All static checks pass
Code in the repository SHALL pass all of the following static checks:
- shellcheck (including the optional checks enabled in the repository configuration);
- ruff check (all rules enabled, excluding only a few documented ones);
- ty;
- actionlint, and zizmor's default audits of the workflows;
- OpenSpec's strict validation of the specs, the changes and the project configuration;
- forbidden-pattern checks.

#### Scenario: New static check warning
- **WHEN** a script gains a new shellcheck warning
- **THEN** the check fails and names the file, line number, and rule code

#### Scenario: A workflow on a dangerous trigger
- **WHEN** a workflow runs on `pull_request_target`
- **THEN** the zizmor check fails and names the workflow, the line and the audit

#### Scenario: A requirement past OpenSpec's limit
- **WHEN** a requirement's text grows past 500 characters
- **THEN** the openspec check fails and names the spec

### Requirement: No secret in what is committed
`just check` SHALL scan the repository's history, and every file about to be committed, for secrets. It SHALL fail when it finds one, and when it could not scan them all.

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
The JavaScript of the LuCI apps and the theme SHALL pass every rule of ESLint's recommended set, each an error. Each file SHALL be linted inside the function LuCI wraps it in, so that a `require` directive declares the name it binds and a name that no directive or LuCI global declares is undefined.

#### Scenario: A view uses a class it does not require
- **WHEN** a LuCI view uses `form` without its `'require form'` directive
- **THEN** the eslint check fails and names the view, the line and the rule

### Requirement: Device ucode compiles as the router's
The device's ucode (the feed's programs, modules and rpcd plugins, the theme's templates and config-push's device side) SHALL compile with the ucode OpenWrt pins. An import from one of the repository's modules SHALL name only what that module exports. A host whose quality tools lack that ucode SHALL report the check skipped, never passed.

#### Scenario: A program imports a name its module does not export
- **WHEN** a device program imports from `orbyt.ab` a name the module does not export
- **THEN** the ucode check fails and names the program and the missing name

#### Scenario: A host without the router's ucode
- **WHEN** the ucode check runs where no ucode is on the path
- **THEN** it reports the check skipped, and the checks pass

### Requirement: Common script skeleton
Every shell script SHALL be organized in the same order:
1. a one-line description of what the script does, plus its usage;
2. enable strict mode;
3. load the library modules it uses, by name;
4. argument parsing;
5. guards (host, build directory, build environment);
6. main logic.

#### Scenario: New script added
- **WHEN** a new script is added
- **THEN** its opening structure matches the existing scripts, and the check reports any missing part

### Requirement: Every shell function introduced by its name
Each function of the scripts and of the shell library SHALL be introduced by a comment whose first line starts with the function's name, followed by its arguments and what it does. `just check` SHALL fail on a function without one, and name the file and the function.

#### Scenario: A function without its comment
- **WHEN** the comment above a library function no longer starts with its name
- **THEN** `just check` fails and names the module and the function

### Requirement: Init scripts set what rpcd reads where it reads it
An init script of the image SHALL name itself and its purpose on the line after its interpreter line, and set `START`, `STOP` if the service stops, and `USE_PROCD`, in that order, within its first eleven lines, which are all that rpcd's list of services reads. `just check` SHALL fail on an init script that does not, and name the file and the setting.

#### Scenario: A setting past rpcd's reach
- **WHEN** an init script's header grows until `USE_PROCD` stands past its eleventh line
- **THEN** `just check` fails and names the script and `USE_PROCD`

### Requirement: Symmetric naming
- Operations that have an inverse SHALL come in pairs with symmetric names, for example mount/unmount, pack/unpack, up/down.
- just recipe names SHALL match the corresponding script names.
- Scripts that act on a specific object SHALL be named "object-verb"; pipeline stage scripts are named with a single verb.
- Environment variables SHALL all use the `ORBYT_` prefix.

#### Scenario: Unpaired operation
- **WHEN** the repository has a command that mounts the build directory
- **THEN** a matching unmount command also exists, and the two are named symmetrically

### Requirement: One command to check and format
`just check` SHALL run all formatters and static checks in check-only mode, without modifying anything; `just fmt` SHALL format all files. Both SHALL run on Linux and on macOS on Apple silicon. CI SHALL run `just check` on every push and fail if it does not pass.

#### Scenario: Format then check
- **WHEN** `just fmt` runs first, then `just check`
- **THEN** all format-related checks in `just check` pass

### Requirement: Scripts load what they call
The shell scripts' shared functions SHALL be grouped by domain into library modules. A script SHALL load, by name, every module whose functions it calls, and a module SHALL load the modules it depends on itself. Shared functions SHALL receive the build tree they work on as an argument rather than through a global variable.

#### Scenario: Script calls a function it does not load
- **WHEN** a script calls a library function that none of the modules it loads, directly or through their own dependencies, provides
- **THEN** `just check` fails and names the script and the function

### Requirement: Layered test harness
The test harness's modules SHALL form four layers, from the bottom up: the repository and the build's outputs as data, the sandbox network, the emulated device, and the services on it. A module SHALL import only from its own layer and the layers below it, type-only imports included.

#### Scenario: Harness module imports from a higher layer
- **WHEN** a module of the harness imports from a layer above its own
- **THEN** `just check` fails and names the module and the import

### Requirement: Modules read top-down
Every module of the test harness and of the tests, and every script and module of the shell library, SHALL define a function before the first function that calls it. `just check` SHALL fail on a function defined below one that calls it, and name the file and both functions.

#### Scenario: A helper below its caller
- **WHEN** a test module defines a helper below the test that calls it
- **THEN** `just check` fails and names the module, the helper and the test

### Requirement: No dead code in the host-side code
Every function of the shell library SHALL be called by a script, another library module or a test, and every module of the test harness SHALL be imported by the harness or a test. Code that a change replaces SHALL be removed by that change, without an alias for its old name.

#### Scenario: Library function that nothing calls
- **WHEN** a library module defines a function that no script, other module or test calls
- **THEN** `just check` fails and names the module and the function

#### Scenario: Harness module that nothing imports
- **WHEN** a module of the test harness is imported neither by the harness nor by a test, nor named as an entry point
- **THEN** `just check` fails and names the module

### Requirement: Documents name files that exist
A file of the repository that the README, the documents, the specs or the register of scenarios verified elsewhere name SHALL be in the repository. `just check` SHALL fail on one that is not. The supply-chain reviews, which name their upstreams' files, are exempt.

#### Scenario: A document that names a file that is gone
- **WHEN** a document names a test module that has been split into others
- **THEN** `just check` fails and names the document, the line and the path

### Requirement: Device code handles structured data in ucode
The device code of this project SHALL handle JSON, ubus and uci data in ucode: the files of the feed's packages, the image's own files, and the device side of config-push. It MUST NOT use jshn or jsonfilter, nor name `/etc/opkg`. Scripts whose callers expect a shell script stay POSIX sh: init scripts, uci-defaults and sysupgrade hooks.

#### Scenario: jsonfilter in a device script
- **WHEN** a device script of this project calls jsonfilter, sources jshn or names `/etc/opkg`
- **THEN** the check fails, and names the file and line

### Requirement: Python on the free-threaded interpreter
The tests' Python SHALL run on free-threaded CPython 3.15, managed by uv, with its tools (ruff, ty, tach, pytest) pinned to exact versions and every other dependency locked at a release at least a week old. Once the tests' environment has imported its dependencies, the GIL SHALL still be disabled: a dependency that turns it back on fails the tests.

#### Scenario: A dependency turns the GIL back on
- **WHEN** the tests' Python imports every dependency the tests use
- **THEN** the interpreter is a free-threaded 3.15 build and reports the GIL disabled

### Requirement: Rust checked at its minimum version
The Rust workspace SHALL be formatted by rustfmt and SHALL pass clippy with the workspace's lints, every warning an error, both with the quality shell's Rust, which is the workspace's minimum supported version. Its tests SHALL run with the unit tests. A host the daemons do not build for SHALL report clippy skipped, never passed.

#### Scenario: A Rust warning
- **WHEN** a daemon's code gains a warning of the workspace's lints
- **THEN** the clippy check fails and names the file, the line and the lint

#### Scenario: Unformatted Rust
- **WHEN** a daemon's code is committed unformatted
- **THEN** the rustfmt check fails and names the file, and the formatter's rustfmt fixes it

### Requirement: The formatters see what the checks see
`just fmt` SHALL format exactly the files whose format `just check` checks, chosen by one definition both use, so that every format failure the check reports is one the formatter fixes.

#### Scenario: A preinit hook badly indented
- **WHEN** a shell hook of the image that its name does not mark as shell (a preinit hook) is indented against shfmt's style
- **THEN** `just check` fails on it, and `just fmt` fixes it

### Requirement: Text I/O names its encoding
Every text file the tests' Python reads or writes, and every process whose input or output it handles as text, SHALL name its encoding. A test or harness module that relies on the default encoding SHALL fail its test, whatever the interpreter's UTF-8 mode; a dependency's own reliance on it SHALL not fail the tests.

#### Scenario: A test writes text without naming its encoding
- **WHEN** a unit test writes a text file without naming its encoding
- **THEN** the test fails, and its report names the default encoding's warning
