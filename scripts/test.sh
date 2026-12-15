#!/bin/sh
# test: run the system tests against the emulator.
# Usage: scripts/test.sh <board> [profile] [pytest args]   (a built board; default profile dev)
# emu-prepare turns the board's build outputs into the emulator's files and the
# labgrid description of its machine (board-model D7); pytest then runs as root of
# a private user namespace with its own network (r4s-build-foundation D14), so nothing on the
# host changes and no real root is needed. What the tests take from the internet,
# the tests' Python packages and the Rust daemons' crates, is fetched before:
# inside, nothing reaches it. The emulator's files go to
# $ORBYT_TESTDIR/emu and pytest's own, disks and signed builds among them, to
# $ORBYT_TESTDIR/test/<board>, which each run empties first: /tmp may be memory,
# and a run's files would stay there. $ORBYT_TESTDIR is off the work volume by
# default, in the user's cache: a disk slow to flush stalls the emulator
# (docs/dev-setup.md).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards

board=${1:-}
profile=${2:-dev}
[ -n "${board}" ] || die "usage: test <board> [profile] [pytest args]"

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
