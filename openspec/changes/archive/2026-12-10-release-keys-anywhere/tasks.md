# Tasks

## 1. The keys (design D1)

- [x] 1.1 `scripts/release-keys.sh`: the firmware key made with OpenSSL in usign's format, its seed checked against its public key; `--keyring <dir>`; `--upload` checked before any key is made; no directory left by a failure before the keys are complete (design D2).
- [x] 1.2 `justfile`: `release-keys` runs the script itself; `flake.nix`: OpenSSL in the quality shell.

  Verify: keys the script made in the cloud: `usign -F` of either half names the keyring's file; usign signs a file with the secret key and verifies it with the keyring, and refuses it changed; ucert makes the key's certificate and verifies a signature under it; under dash and `bash --posix`. A keyring that cannot be written leaves nothing behind; a `gh` that cannot list the environment's secrets stops `--upload` before anything is made; one that fails to store the second key names the command that stores it and keeps the keys; a second pair goes beside the first.

## 2. Documents and tests

- [x] 2.1 `docs/release-flow.md`: the keys made in the quality shell, on Linux or macOS.
- [x] 2.2 `tests/release/test_signing.py`: keys made by the script sign a release that verifies with their keyring.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the release suites pass in CI.
