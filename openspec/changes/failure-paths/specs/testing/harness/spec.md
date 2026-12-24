# Spec Delta

## MODIFIED Requirements

### Requirement: Tests independent of their order
Each test SHALL leave what its module shares, the router's state, its disks, its containers and the network, as it found it, so that any test passes when it runs alone or in another order. Nothing a test needs SHALL depend on a test that ran before it. CI SHALL run every suite in both orders: each module's tests first to last in a build's run, and last to first in the weekly one.

#### Scenario: A test run alone
- **WHEN** any single test of a module is selected and run on its own
- **THEN** it passes as it does in the module's full run

#### Scenario: The weekly run's order
- **WHEN** the weekly run runs a suite
- **THEN** each module's tests run last to first, those that reset the router before those of a module that keeps it
