#!/bin/sh
# emulator-key: print the emulator's cache key as key=<value>.
# Usage: scripts/emulator-key.sh >>"$GITHUB_OUTPUT"
# Derives the cache key from the Nix store path hash of the flake's emulator
# bundle (patched QEMU, patched Pebble, and release signing tools).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 0 ] || usage
require_linux
emulator=$(nix eval --raw "${REPO_DIR}#emulator.outPath")
hash=${emulator#/nix/store/}
printf 'key=emulator-%s\n' "${hash%%-*}"
