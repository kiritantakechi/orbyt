# Spec Delta

## REMOVED Requirements

### Requirement: Fixtures by layer
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Fixtures in their layer" and "No reset of a router a module keeps", below, hold its text and its scenarios between them.

### Requirement: Failures name the router's state
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "A reboot that does not come names its command" and "A failing test shows the router's state", below, hold its text and its scenarios between them.

## ADDED Requirements

### Requirement: Fixtures in their layer
Each layer of the test harness SHALL provide the fixtures of its own domain. The suite's root configuration SHALL compose the layers' fixtures and define none of its own. A fixture that only one suite of tests uses SHALL live in that suite's directory.

#### Scenario: Fixture defined in the root configuration
- **WHEN** the suite's root configuration defines a fixture
- **THEN** the harness's structure check fails and names the fixture

### Requirement: No reset of a router a module keeps
A test that returns the router to its snapshot after it SHALL NOT run in a module whose fixtures keep the router, after that module's first test that uses them: such a test fails at its setup and says so, instead of taking their state from the module's later tests.

#### Scenario: A test that would reset a module's router
- **WHEN** a test that resets the router after it starts while a module's fixtures keep the router
- **THEN** the test fails at its setup, naming the module, before it changes anything

### Requirement: A reboot that does not come names its command
A wait for a reboot that does not come SHALL show the command that was to reboot the router, the command's output and the console since it ran.

#### Scenario: A reboot that does not come
- **WHEN** a command detached on the router ends without rebooting it, and the harness waits for the reboot
- **THEN** the wait fails at its time limit, and the failure shows the command, its output and the console since it ran

### Requirement: A failing test shows the router's state
A test failure that involves the router SHALL show what the harness can still see of the router and its networks. A failing test with the router online SHALL show the LAN clients' addresses and routes, the router's WAN state with its log, and the emulated ISP's sessions with its log. When the router does not answer, the report SHALL say so after a few seconds instead of waiting out a connection for each of its parts. Gathering this SHALL NOT change the test's outcome.

#### Scenario: A failing test with the router online
- **WHEN** a test that uses the router online fails
- **THEN** its report has a section with the LAN clients' addresses and routes, the router's WAN state and log, and the ISP's sessions and log

#### Scenario: A failing test with the router unreachable
- **WHEN** a test that uses the router online fails while the router takes no new connection
- **THEN** its report says that the router did not answer, still shows the LAN clients' and the ISP's state, and is ready within 20 s
