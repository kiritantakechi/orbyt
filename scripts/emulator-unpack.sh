#!/bin/sh
# emulator-unpack: import the emulator closure exported by emulator-pack.
# Usage: scripts/emulator-unpack.sh <directory>
# Populates the local Nix store with the flake's emulator closure so entering
# the test devShell requires no compilation. Unsigned file:// imports require
# the calling user to be trusted by the Nix daemon (as configured in CI).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || usage
directory=$1
require_linux
[ -d "${directory}" ] || die "no emulator directory ${directory}"
directory=$(CDPATH='' cd -- "${directory}" && pwd)
emulator=$(nix eval --raw "${REPO_DIR}#emulator.outPath")
nix copy --no-check-sigs --from "file://${directory}" "${emulator}"
info "emulator ${emulator} imported"
