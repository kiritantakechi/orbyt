# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: The build workflow's variables named for the project`
- TO: `### Requirement: The workflows' variables named for the project`

## MODIFIED Requirements

### Requirement: A weekly build under UBSan
Every week CI SHALL build every board from main with the `ubsan` profile, on the `ci` profile's toolchain, and run every system test suite on each build, in a workflow of its own that calls the build workflow's stages. It SHALL go no further: it SHALL save no compiler cache, prune no cache, audit no image, sign and publish nothing, and report none of the checks main's rules require. It SHALL neither cancel a run of the `ci` profile nor be cancelled by one.

#### Scenario: The weekly run
- **WHEN** the UBSan workflow's schedule starts a run
- **THEN** every board is built with the `ubsan` profile on the `ci` profile's toolchain, and every system test suite runs on its build

#### Scenario: Nothing kept from a ubsan run
- **WHEN** a run builds the `ubsan` profile
- **THEN** it saves no compiler cache, prunes no cache, audits no image, and signs and publishes nothing

#### Scenario: The weekly run and a push to main
- **WHEN** main is pushed while the weekly run builds
- **THEN** neither run cancels the other

#### Scenario: A ubsan run on a pull request's branch
- **WHEN** a run of the UBSan workflow is dispatched on the branch of a pull request
- **THEN** none of its jobs bears the name `upgrade-drill`, which the pull request's own run alone reports

### Requirement: System tests within job time limits
CI SHALL run every system test of a board once per run against each proxy backend it is for: sing-box for all but honk's own, and honk as well for those of the proxy's datapath, DNS and engine and of what the services and the data disk have to do with it. The tests SHALL be split into suites, written once for CI and for a run by hand, each of which finishes in a job of its own within the job's time limit on a usual runner, with room for one at least 1.8 times slower.

#### Scenario: Every test in one job
- **WHEN** the suites, which each run in a job of their own, are taken together
- **THEN** each test module is in exactly one of them for each backend it is for, and in none for another

#### Scenario: The proxy's tests against each backend
- **WHEN** the suites that run against honk are compared with those that run against sing-box
- **THEN** every test module that is for both backends is in a suite of each

### Requirement: The workflows' variables named for the project
The workflows SHALL name every variable they give all the steps of a run or of a job, the run's profile among them, for the project (`ORBYT_`), so that no build tool those steps run takes one for a variable of its own.

#### Scenario: The run's profile in a variable of its own
- **WHEN** a workflow gives a job's steps the run's profile
- **THEN** the variable is named for the project, and OpenWrt's build, which takes `PROFILE` from the environment, builds the boards' devices
