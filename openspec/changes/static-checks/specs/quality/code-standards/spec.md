# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
