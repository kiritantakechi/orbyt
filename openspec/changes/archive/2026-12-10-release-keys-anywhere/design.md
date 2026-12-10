# Design

## Context

- A release is signed with two keys: an apk key (EC P-256) for the package indexes, and a firmware key in usign's format for the images (through ucert) and the manifest (r4s-release-pipeline D1, D2). Their private halves live only in the `release-signing` environment and on the maintainer's offline medium; `scripts/release-keys.sh` makes them on the maintainer's machine.
- The script ran with the pinned signing tools (`nix run .#sign-tools`), for usign. The flake builds those for Linux only, and the quality shell is all it offers on macOS (tooling: macOS runs the code standards and orchestration).

## Goals / Non-Goals

**Goals:**
- The maintainer makes the release keys on their Mac, in the quality shell, with one command.
- The keys are those usign would make: the pinned usign, ucert and the release's signing script take them unchanged.

**Non-Goals:**
- Building the signing tools for macOS: signing runs in CI only.

## Decisions

### D1. OpenSSL writes usign's key format

usign's key is an Ed25519 key in signify's format: the secret key file holds `"Ed"`, `"BK"`, the KDF rounds (0: no passphrase), a 16-byte salt, an 8-byte checksum (the first 8 bytes of SHA-512 over the 64-byte secret key), an 8-byte fingerprint and the secret key (the 32-byte seed, then the 32-byte public key); the public key file `"Ed"`, the fingerprint and the public key; each a comment line and the record in base64 (usign's `main.c`, `generate`). OpenSSL 3 makes the Ed25519 key and the random fingerprint and salt, and gives the seed and public key as the last 32 bytes of their DER forms; the script assembles the records with `printf` and `cat`, and names the key by the fingerprint in hexadecimal, as `usign -F` prints it. The apk key is made as before, in the SEC1 form OpenWrt's build makes and apk-tools reads; both public halves come from `openssl pkey -pubout`, and every other step uses POSIX tools alone (`od`, `tail`, `dd`, `cmp`), whose options Linux and macOS share. Alternatives considered: usign built for macOS (libubox and three more tools to keep building on a platform CI does not test); signify from nixpkgs (the same format, another tool, and still no `-F`).

Before it writes them, the script checks that the seed gives the public key back (the seed after PKCS#8's fixed Ed25519 prefix, read by OpenSSL), so a key whose DER forms ended otherwise is never written.

### D2. Nothing half made, nothing made unstorable

With `--upload`, the script first lists the environment's secrets with `gh`, so a missing sign-in, repository or environment stops it before any key exists. A failure before the keys are in place removes their directory and any public half already in the keyring; one while storing them names the command that stores that key, as the keys are complete and their public halves in the keyring. Alternative considered: storing first and making the keyring last (a key stored that no image trusts, after a failure).

The tests prove the format with the pinned tools: keys the script made sign a release with `scripts/release-sign.sh`, which signs with usign and ucert and verifies everything with the keyring the script wrote.
