# Spec Delta

## MODIFIED Requirements

### Requirement: One command to check and format
`just check` SHALL run all formatters and static checks in check-only mode, without modifying anything; `just fmt` SHALL format all files. Both SHALL run on Linux and on macOS on Apple silicon. CI SHALL run `just check` on every push and fail if it does not pass.

#### Scenario: Format then check
- **WHEN** `just fmt` runs first, then `just check`
- **THEN** all format-related checks in `just check` pass
