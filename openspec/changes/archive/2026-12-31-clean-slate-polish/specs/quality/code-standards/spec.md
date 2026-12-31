# Spec Delta

## MODIFIED Requirements

### Requirement: All static checks pass
Code in the repository SHALL pass all static checks:
- `shellcheck` (including optional checks enabled in `.shellcheckrc`);
- `ruff check` (all rules enabled, with documented exclusions only);
- `ty` and `tach`;
- `actionlint` and `zizmor` workflow audits;
- strict OpenSpec validation of specs, changes, and project configuration;
- `forbidden-patterns` checks, including rejecting historical `<change> Dn` decision citations outside `openspec/changes/archive/`.

#### Scenario: New static check warning
- **WHEN** a script gains a new shellcheck warning
- **THEN** the check fails and names the file, line number, and rule code

#### Scenario: A workflow on a dangerous trigger
- **WHEN** a workflow runs on `pull_request_target`
- **THEN** the zizmor check fails and names the workflow, the line and the audit

#### Scenario: A requirement past OpenSpec's limit
- **WHEN** a requirement's text grows past 500 characters
- **THEN** the openspec check fails and names the spec

#### Scenario: Historical design citation outside the archive
- **WHEN** a file outside `openspec/changes/archive/` cites a design decision in `<change> Dn` form
- **THEN** the forbidden-patterns check fails and names the file and line
