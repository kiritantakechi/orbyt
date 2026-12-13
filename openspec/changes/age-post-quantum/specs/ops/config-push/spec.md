# Spec Delta

## ADDED Requirements

### Requirement: A post-quantum key where sops reads it
config-init SHALL encrypt a new repository's secrets to a post-quantum age recipient, the hybrid of ML-KEM-768 and X25519, making the key, when there is none, where sops reads it on the workstation's system. Of a key file's keys it SHALL take the first post-quantum one. A key file without one SHALL still make a repository, encrypted to its first key, and config-init SHALL say that its secrets are encrypted to X25519 alone.

#### Scenario: A repository without a key
- **WHEN** config-init makes a repository and no key file is where sops reads it, through SOPS_AGE_KEY_FILE, XDG_CONFIG_HOME or the system's default place
- **THEN** it makes a post-quantum key there, readable by its user alone, and the repository's secrets decrypt with it, `.sops.yaml` naming its recipient

#### Scenario: A key file moving to a post-quantum key
- **WHEN** config-init makes a repository with a key file that holds an X25519 key and then a post-quantum one
- **THEN** `.sops.yaml` names the post-quantum key's recipient alone

#### Scenario: A key file without a post-quantum key
- **WHEN** config-init makes a repository with an X25519 key where sops reads it
- **THEN** the repository is encrypted to that key, and config-init says that the secrets are encrypted to X25519 alone
