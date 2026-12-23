#!/bin/sh
# unit-test: run the unit tests that need no build.
# Usage: scripts/unit-test.sh [pytest args]
# tests/unit without the tests that need a build's emulator files, the build
# tree or orbyt-test-fhs, which only 'just test' provides (unit-tests-early
# D1, D2): with the tools of the quality devShell, on any Linux host, and on
# NixOS inside orbyt-test-fhs (quality_prelude). CI's check job runs it on
# every push and pull request, before any build. On Linux the Rust daemons'
# tests run first (rust-daemons D6): they build for Linux alone.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use quality

# The marks of what 'just test' alone can run (tests/orbyt_tests/model/markers.py).
DESELECTED='not emulation and not test_environment and not build_tree'

quality_prelude "$@"
system=$(uname -s)
if [ "${system}" = Linux ]; then
	cargo test --manifest-path crates/Cargo.toml --locked --quiet
fi
cd tests
exec uv run --locked pytest unit -m "${DESELECTED}" -p no:cacheprovider "$@"
