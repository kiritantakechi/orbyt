# Spec Delta

## ADDED Requirements

### Requirement: Every operation of the pages tested
Every operation an app's grant names SHALL have a system test that calls it as the app's pages call it, with a logged-in administrator's session.

#### Scenario: An operation no test calls
- **WHEN** the operations the apps' grants name are compared with the operations the tests call as a page does
- **THEN** each granted operation is called by a test
