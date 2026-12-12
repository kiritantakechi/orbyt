# Spec Delta

## ADDED Requirements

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

### Requirement: Modules read top-down
Every module of the test harness and of the tests, and every script and module of the shell library, SHALL define a function before the first function that calls it. `just check` SHALL fail on a function defined below one that calls it, and name the file and both functions.

#### Scenario: A helper below its caller
- **WHEN** a test module defines a helper below the test that calls it
- **THEN** `just check` fails and names the module, the helper and the test
