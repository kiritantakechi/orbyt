# Proposal

## Why

On 2026-12-10 the maintainer chose to replace the release keys before the first release ("重新签吧，上次就是临时的"): the keys of 2026-09-30 were temporary, and no router trusts them yet. `just release-keys` runs `nix run .#sign-tools`, whose packages the flake builds for Linux only, so on the maintainer's Mac it stopped at once ("does not provide attribute 'packages.aarch64-darwin.sign-tools'"). The keys are made on the maintainer's own machine and nowhere else; it is a Mac.

## What Changes

- **OpenSSL makes both keys**: `scripts/release-keys.sh` makes the firmware key as an Ed25519 key in usign's format, as `usign -G` writes it, without usign; the apk key as before. `just release-keys` runs it in the quality shell, which gains OpenSSL, on Linux and on macOS.
- **A keyring of the caller's choosing**: `--keyring <dir>` puts the public halves elsewhere than `orbyt-keyring`, for the tests.
- `docs/release-flow.md`: where the keys are made.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release/signing`: release keys made on the maintainer's workstation, Linux or macOS, that the pinned signing tools sign and verify with.

## Impact

- `scripts/release-keys.sh`, `justfile` (`release-keys`), `flake.nix` (OpenSSL in the quality shell).
- Tests: `tests/release/test_signing.py` (keys made by the script sign a release that verifies with the keyring it wrote).
- No key changes here: the maintainer makes the new pair with it, and its public halves replace the temporary ones in a change of their own.
