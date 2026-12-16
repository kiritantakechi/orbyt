# Spec Delta

## ADDED Requirements

### Requirement: The connector without privileges
The router SHALL run the connector as a user and group of its own, not root's, with no capability in any of its sets, and SHALL keep it from gaining a privilege through a program it runs (no_new_privs).

#### Scenario: The connector's user
- **WHEN** the connector runs with its token
- **THEN** its process runs as the connector's own user, which is not root, holds no capability, effective, permitted or bounding, and has no_new_privs set
