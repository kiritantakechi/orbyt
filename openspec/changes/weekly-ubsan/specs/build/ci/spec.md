# Spec Delta

## ADDED Requirements

### Requirement: A weekly build under UBSan
Every week CI SHALL build every board from main with the `ubsan` profile, on the toolchain of the `ci` profile, and run every system test suite on each build. Such a run SHALL save no compiler cache, prune no cache, audit no image, and sign, drill and publish nothing, and it SHALL neither cancel a run of the `ci` profile nor be cancelled by one.

#### Scenario: The weekly run
- **WHEN** the build workflow's schedule starts a run
- **THEN** every board is built with the `ubsan` profile on the `ci` profile's toolchain, and every system test suite runs on its build

#### Scenario: Nothing kept from a ubsan run
- **WHEN** a run builds the `ubsan` profile
- **THEN** it saves no compiler cache, prunes no cache, audits no image, and signs, drills and publishes nothing

#### Scenario: The weekly run and a push to main
- **WHEN** main is pushed while the weekly run builds
- **THEN** neither run cancels the other

### Requirement: The build workflow's variables named for the project
The build workflow SHALL name every variable it gives all its steps, the run's profile among them, for the project (`ORBYT_`), so that no build tool those steps run takes one for a variable of its own.

#### Scenario: The run's profile in a variable of its own
- **WHEN** the workflow gives its steps the run's profile
- **THEN** the variable is named for the project, and OpenWrt's build, which takes `PROFILE` from the environment, builds the boards' devices
