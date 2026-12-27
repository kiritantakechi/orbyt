# testing/harness Specification

## Purpose
Map every OpenSpec scenario onto deterministic automated verification—combining fast host unit checks with full QEMU system-test suites, strict data schemas, structured polling helpers, rich failure diagnostics, and order-independent test isolation.

## Requirements

### Requirement: One test per spec scenario
Every system-testable specification scenario SHALL map one-to-one to an `@spec`-decorated test naming its exact capability, requirement, and scenario, while scenarios verified outside `pytest` are cataloged in `tests/verified-elsewhere.toml`. The coverage tool SHALL report all covered scenarios and flag any unmapped or nonexistent scenario reference.

#### Scenario: Generate coverage report
- **WHEN** spec coverage analysis runs across all specifications
- **THEN** every scenario maps to its covering test or `tests/verified-elsewhere.toml` entry, and any uncovered scenario is flagged separately

#### Scenario: Marker names a missing scenario
- **WHEN** a test `@spec` marker references a capability, requirement, or scenario absent from `openspec/`
- **THEN** the spec-coverage check fails and identifies the offending test

### Requirement: A scenario's test in its capability's place
Tests covering `<domain>/<capability>` SHALL reside either in a single module `tests/<domain>/test_<capability>.py` or inside topic modules `tests/<domain>/<capability>/test_<topic>.py`—never mixing both layouts for the same capability.

#### Scenario: A test in another capability's module
- **WHEN** a test carries an `@spec` marker for a different capability than its module path implies, or a capability defines both a flat module and a package directory
- **THEN** the spec-coverage check fails naming the misplaced test or capability

### Requirement: Python toolchain locked by uv
The test environment SHALL be reproducibly locked by `tests/pyproject.toml` and `tests/uv.lock`, pinning the Python interpreter version and all dependencies. Formatting/linting (`ruff`) and static type checking (`ty`) MUST pass cleanly.

#### Scenario: Lock file out of sync
- **WHEN** `tests/pyproject.toml` dependencies change without regenerating `tests/uv.lock`
- **THEN** `uv sync --locked` fails immediately

#### Scenario: Type error
- **WHEN** a Python test or harness file introduces a static type mismatch
- **THEN** `ty` fails and reports the exact file and line

### Requirement: Emulator run on every build
CI SHALL execute the full emulator system-test matrix on every firmware build, failing the workflow on any test failure and publishing JUnit XML test reports.

#### Scenario: Test failure
- **WHEN** a regression in a built firmware image causes an emulator system test to fail
- **THEN** the CI test job fails and its JUnit XML report records the failing test and traceback

### Requirement: Fixtures in their layer
Each architectural layer under `tests/orbyt_tests` SHALL define only fixtures belonging to its own layer; root `tests/conftest.py` SHALL compose layer plugins without defining inline fixtures of its own, and suite-specific fixtures SHALL live inside that suite's directory.

#### Scenario: Fixture defined in the root configuration
- **WHEN** a `@pytest.fixture` is defined directly in `tests/conftest.py`
- **THEN** the harness structure check fails and names the misplaced fixture

### Requirement: No reset of a router a module keeps
Any test requesting a post-test router snapshot reset MUST NOT execute inside a module holding module-scoped router state after module-scoped fixtures have initialized; attempting to do so SHALL fail immediately during test setup rather than corrupting shared state for subsequent tests.

#### Scenario: A test that would reset a module's router
- **WHEN** a snapshot-resetting test starts after a module-scoped online-router fixture is already active in that module
- **THEN** setup fails immediately naming the conflict before mutating router state

### Requirement: One schema per data file
Tests and static checks SHALL parse every structured repository, build, and release metadata file—board JSONs, `tests/verified-elsewhere.toml`, reviewed compiler warnings, build manifests/reports, toolchain stamps, and release metadata—through a single strict schema per format that rejects unknown fields and wrong value types.

#### Scenario: Malformed data file
- **WHEN** a parsed metadata file contains an unrecognized key or a field of the wrong type
- **THEN** schema validation fails naming the file, entry, and offending field

### Requirement: Waiting for a condition
The harness polling helper SHALL invoke a probe callable repeatedly until it returns a truthy, non-empty value—treating `None`, `False`, `0`, `""`, and empty containers uniformly as "not ready yet"—and return that value, raising a descriptive timeout naming the awaited condition if the deadline expires first.

#### Scenario: A probe answers empty first
- **WHEN** a polled probe returns `""`, then `[]`, and finally a non-empty value before timeout
- **THEN** polling continues past both empty responses and returns the non-empty value

#### Scenario: No answer within the time limit
- **WHEN** a polled probe returns exclusively empty/falsy values until the deadline elapses
- **THEN** polling raises a timeout failure naming the awaited condition

### Requirement: A reboot that does not come names its command
Whenever waiting for an expected router reboot times out, the failure message SHALL include the detached reboot command line, its captured stdout/stderr, and all serial console output emitted since the command started.

#### Scenario: A reboot that does not come
- **WHEN** a backgrounded command on the router exits without triggering a reboot while the harness awaits reboot completion
- **THEN** the reboot wait fails at its deadline displaying the command, its output, and intervening console logs

### Requirement: A failing test shows the router's state
Whenever a router-backed test fails, failure reporting SHALL append live router and sandbox diagnostics—including LAN client IPs/routes, router WAN status/logs, and emulated ISP sessions/logs for online tests. If the router is unreachable over SSH, diagnostic collection SHALL time out within a few seconds (keeping total report generation under 20 seconds), note that the router did not answer, still report LAN/ISP state, and never alter the test outcome.

#### Scenario: A failing test with the router online
- **WHEN** a test using an online emulated router fails an assertion
- **THEN** the failure report appends LAN client addresses/routes, router WAN state and logs, and emulated ISP session state and logs

#### Scenario: A failing test with the router unreachable
- **WHEN** an online-router test fails while the router's SSH server is unreachable
- **THEN** the failure report completes within 20 seconds, notes that the router did not respond, and still includes LAN client and emulated ISP state

### Requirement: Commands on the router end with their time limit
Every remote command executed on the router by the harness SHALL enforce a deadline: on timeout, it SHALL fail naming the timed-out command and terminate any remote child processes it spawned so no leaked locks or background processes remain. Interactive serial/SSH login sessions exceeding their timeout SHALL likewise be terminated and report captured session output.

#### Scenario: A command that overruns its time limit
- **WHEN** a remote router command spawns a lock-holding child process and exceeds its timeout
- **THEN** the call fails with a timeout naming the command and terminates the remote child so the lock is released

#### Scenario: A login session that does not end
- **WHEN** an interactive router login session runs past its deadline
- **THEN** the session is terminated and fails with a timeout containing the session's printed transcript

### Requirement: What a test sets up, it takes down
Every fixture or test mutating emulator devices or surrounding sandbox namespaces SHALL register deterministic teardown restoring pre-test state—executing reliably on test pass, test failure, and mid-setup exceptions alike.

#### Scenario: A setup that fails halfway
- **WHEN** a fixture fails mid-setup after creating a WireGuard interface inside a peer namespace
- **THEN** teardown removes the partial interface/namespace cleanly so subsequent fixtures can recreate it without collision

#### Scenario: A test that fails while writes are slowed
- **WHEN** a test throttling virtual boot-disk I/O fails an assertion before reaching its power-cut step
- **THEN** teardown removes the disk I/O throttle automatically before the next test runs

### Requirement: A failed command shows its output
Whenever a harness subprocess fails—on the host, inside a sandbox namespace, or on the router—the raised exception SHALL attach both captured `stdout` and `stderr`. Tests asserting an expected command failure SHALL match specific diagnostic text in that output rather than asserting a bare nonzero exit status.

#### Scenario: A command expected to fail fails otherwise
- **WHEN** a test expects an explicit connection-refused error from a probe command, but the probe fails due to a timeout instead
- **THEN** the test fails and prints the unexpected probe `stdout`/`stderr`

### Requirement: Each wait has one form
All asynchronous condition waits across the harness and test suite SHALL go through `orbyt_tests.model.poll` helpers with an explicit timeout, human-readable description, and optional diagnostic callback invoked on timeout; arbitrary `time.sleep()` calls MUST NOT stand in for observable state conditions.

#### Scenario: A wait that names its diagnostics
- **WHEN** a `poll` wait configured with an on-timeout diagnostic callback expires
- **THEN** the timeout failure includes both the awaited condition description and the diagnostic callback's output

### Requirement: The sandbox's daemons ready before use
Every helper daemon launched inside a sandbox namespace SHALL pass an active service-readiness probe before the fixture yields to tests; if the daemon exits prematurely during startup, fixture setup SHALL fail immediately with the daemon's exit status and output while cleaning up the namespace.

#### Scenario: A daemon slow to bind
- **WHEN** a sandbox helper server takes extra time to bind its listening socket
- **THEN** fixture setup polls until the socket accepts traffic before running the first test

#### Scenario: A daemon that exits while it starts
- **WHEN** a sandbox namespace daemon crashes before binding its port
- **THEN** setup fails immediately reporting the daemon name, exit code, and logs, leaving zero leaked namespaces or veth links

### Requirement: Tests independent of their order
Every test SHALL leave shared module state (router configuration, disks, containers, and sandbox networks) clean so any test passes standalone or in reversed order without implicit inter-test dependencies. Standard CI runs execute module tests forward while weekly runs execute them in reverse; in both modes, snapshot-resetting tests are automatically scheduled ahead of tests sharing module-scoped router state.

#### Scenario: A test run alone
- **WHEN** any individual test function inside a multi-test module is invoked standalone
- **THEN** it passes identically to a full module run

#### Scenario: The weekly run's order
- **WHEN** the weekly workflow executes system-test suites
- **THEN** tests within each module run in reverse order while still placing module-router-preserving tests after snapshot-resetting tests

#### Scenario: A test that resets the router, behind one that keeps it
- **WHEN** a test module defines a module-router-keeping test lexically above a snapshot-resetting test
- **THEN** collection reordering runs the snapshot-resetting test first

### Requirement: Tests that need the build tree
Tests inspecting the intermediate OpenWrt build tree (rather than packaged output artifacts) SHALL carry an explicit build-tree pytest marker so they execute on the build host and inside CI's `firmware` job, while downstream CI jobs running solely against downloaded artifacts deselect them cleanly via `-m` rather than skipping at runtime.

#### Scenario: The system suite on CI
- **WHEN** CI's `system-test` job runs `tests/build/` against downloaded build artifacts without an OpenWrt build tree
- **THEN** build-tree-marked tests are deselected by marker (zero runtime skips), having already executed inside the `firmware` build job

### Requirement: Unit tests that need no build
CI's fast `check` workflow SHALL run build-independent unit tests on every push and pull request ahead of firmware builds. Any unit test requiring built emulator binaries, an OpenWrt build tree, or the full Linux test-tools environment SHALL be marked automatically via its fixtures and deselected in `check.yml`; invoking a build-dependent test without emulator artifacts SHALL fail loudly at setup naming the required command.

#### Scenario: The unit tests in the check workflow
- **WHEN** a commit is pushed or a pull request opens
- **THEN** `check.yml` runs all unmarked fast unit tests while cleanly deselecting fixture-marked emulator/build-dependent tests
