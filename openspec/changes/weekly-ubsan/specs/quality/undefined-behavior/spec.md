# Spec Delta

## MODIFIED Requirements

### Requirement: Undefined behavior traps under UBSan
A build of the `ubsan` profile SHALL instrument every target package with UBSan in trap mode, except the toolchain's libraries and the kernel, and keep its files' symbols. A trap during the system tests SHALL fail a test and name the process and the function it trapped in: the test it trapped during, or, for a trap in a fixture outside every test, the last test that used the fixture. A trap SHALL be reported whatever then happens to the router: a reboot, a power cut or a return to the snapshot.

#### Scenario: Trap during a system test
- **WHEN** a process of a `ubsan` build traps on undefined behavior while a system test runs
- **THEN** that test fails, and names the process and the function it trapped in

#### Scenario: A trap before a reboot
- **WHEN** a process of a `ubsan` build traps during a system test, and the test then reboots the router
- **THEN** that test fails, and names the process and the function it trapped in
