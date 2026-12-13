# Design

## Context

- age 1.4 makes a post-quantum key (`AGE-SECRET-KEY-PQ-1...`, recipient `age1pq1...`) by default and an X25519 one with `-pq=false`; age 1.3 makes X25519 by default and post-quantum with `-pq`; age 1.2 and earlier have no post-quantum keys. sops 3.13 encrypts to either kind.
- sops 3.13 reads `$SOPS_AGE_KEY_FILE` and also the key file of the user's configuration directory: `$XDG_CONFIG_HOME/sops/age/keys.txt` when set, else `~/Library/Application Support/sops/age/keys.txt` on macOS and `~/.config/sops/age/keys.txt` elsewhere (`age/keysource.go`).
- A key file may hold several keys; `age-keygen -y` prints a recipient for each, in the file's order.

## Decisions

### D1. A post-quantum key by name

config-init runs `age-keygen -pq`, so the key is post-quantum whichever age the workstation runs, the flake's or another on the `PATH`. An age without `-pq` fails there, before the repository exists, rather than make a classical key.

Alternative: relying on age 1.4's default would make an X25519 key wherever an older age is first on the `PATH`, as it did on 2026-12-13.

### D2. The key where sops reads it, a post-quantum recipient first

config-init looks for the key file where sops does, in sops's order, and makes one there when there is none, so that `sops` finds it on macOS without a variable. When the file holds several keys, the repository is encrypted to the first post-quantum one; when it holds none, to its first key, and config-init says that the secrets are encrypted to X25519 alone, naming docs/ops.md, which moves them. A classical key is not refused: the repository it makes is as safe as its key, and refusing would leave an administrator with such a key no repository at all.

## Risks / Trade-offs

- A post-quantum key's recipient is long (about 1,960 characters) and fills `.sops.yaml` and each file's metadata; sops and age read it as any other.
- Moving a repository leaves its history encrypted to the old key: a secret that matters beyond the recording is safe only once replaced (docs/ops.md).
