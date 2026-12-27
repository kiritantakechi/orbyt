#!/bin/sh
# unit-test: run the unit tests that need no build.
# Usage: scripts/unit-test.sh [pytest args]
# Runs tests/unit excluding tests that require built emulator assets, the
# OpenWrt build tree, or orbyt-test-fhs (`just test`). Executes inside the
# quality devShell (entering orbyt-test-fhs on NixOS via quality_prelude) and
# runs on every push and pull request in CI's check workflow. On Linux hosts,
# runs Cargo unit tests for Orbyt's Rust daemons first.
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
