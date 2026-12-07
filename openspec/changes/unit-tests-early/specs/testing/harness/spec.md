# Spec Delta

## ADDED Requirements

### Requirement: Unit tests that need no build
CI SHALL run the unit tests that need no build in the check workflow, on every push and pull request, before any build. A unit test that needs a build's emulator files, the build tree or the test environment SHALL carry a mark that says so, set by its fixtures where they say it, and the check workflow SHALL deselect those tests by their marks. A test of a build run without the emulator's files SHALL fail at its setup, naming how it is run.

#### Scenario: The unit tests in the check workflow
- **WHEN** a commit is pushed or a pull request is opened
- **THEN** the check workflow runs every unit test without those marks, and the tests whose fixtures read a build's emulator files are among the marked
