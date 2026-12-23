#!/bin/sh
# suite: run one suite of the system tests against a board's build (clear-structure D3).
# Usage: scripts/suite.sh <board> <profile> <suite> [pytest args]
# tests/suites.toml describes the suite: its test modules, which run as
# test.sh runs them, and the proxy's backend they run against. A suite that
# starts from the latest stable release boots that in place of the build, which
# it upgrades to (drill-base.sh, with GH_TOKEN); only the ci profile's builds
# follow a release, so any other profile's starts from itself. The tests that
# read the build tree run where the tree is (test-hygiene D8), and no test sees
# the token.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use suites

[ "$#" -ge 3 ] || usage
board=$1 profile=$2 suite=$3
shift 3

tests=$(suite_field "${suite}" '.tests | join(" ")')
base=$(suite_field "${suite}" .base)
ORBYT_PROXY_BACKEND=$(suite_field "${suite}" '.backend // "sing-box"')
export ORBYT_PROXY_BACKEND

if [ "${base}" = release ] && [ "${profile}" = ci ]; then
	"${REPO_DIR}/scripts/drill-base.sh" "${board}"
	profile=drill-base
fi
unset GH_TOKEN
# shellcheck disable=SC2086 # a list of paths, none of them with a space
exec "${REPO_DIR}/scripts/test.sh" "${board}" "${profile}" ${tests} -m "not build_tree" -rs "$@"
