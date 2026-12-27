#!/bin/sh
# emulator-pack: build the emulator bundle and export its closure into a directory.
# Usage: scripts/emulator-pack.sh <directory>
# Exports the closure as a local Nix binary cache (nix copy --to file://) for
# emulator-unpack to import into downstream CI runners.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || usage
directory=$1
require_linux
mkdir -p "${directory}"
directory=$(CDPATH='' cd -- "${directory}" && pwd)
emulator=$(nix build --no-link --print-out-paths "${REPO_DIR}#emulator")
nix copy --to "file://${directory}" "${emulator}"
info "emulator ${emulator} in ${directory}"
