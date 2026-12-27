#!/bin/sh
# test: run the system tests against the emulator.
# Usage: scripts/test.sh <board> [profile] [pytest args]   (a built board; default profile dev)
# Prepares QEMU images and Labgrid configuration via emu-prepare, prefetches
# locked Python and Cargo dependencies while network access is available, and
# executes pytest inside an unprivileged user, mount, PID, and network namespace
# so host networking remains untouched without requiring real root privileges.
# Emulator assets live in $ORBYT_TESTDIR/emu and per-run disks in
# $ORBYT_TESTDIR/test/<board> (defaulting to ~/.cache/orbyt/test off the work
# volume; see docs/dev-setup.md).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards quality

[ "$#" -ge 1 ] || usage
board=$1
profile=${2:-dev}

require_linux
workdir_tree >/dev/null
ensure_fhs test "$@"
require_board "${board}"
shift
[ "$#" -eq 0 ] || shift

out="${ORBYT_WORKDIR}/out/${board}/${profile}"
testdir=${ORBYT_TESTDIR:-${XDG_CACHE_HOME:-${HOME}/.cache}/orbyt/test}
set -- "$@" --junitxml "${REPO_DIR}/tests/.reports/emulation.xml" \
	--basetemp "${testdir}/test/${board}"
[ -f "${out}/manifest.json" ] || die "no build outputs in ${out}; run 'just build ${board} ${profile}' first"

mkdir -p "${testdir}/test"
use_tests_venv
cd "${REPO_DIR}/tests"
uv sync --locked --quiet
# The code standards' tests build the daemons in a scratch copy, offline.
cargo fetch --locked --quiet --manifest-path "${REPO_DIR}/crates/Cargo.toml"
ORBYT_EMU_DIR=$(uv run --no-sync emu-prepare "${out}" "${testdir}/emu")
export ORBYT_EMU_DIR
info "emulator files in ${ORBYT_EMU_DIR}"
exec unshare --user --map-root-user --net --mount --pid --mount-proc --fork -- \
	uv run --no-sync pytest "$@"
