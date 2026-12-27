#!/bin/sh
# suite: run one suite of the system tests against a board's build.
# Usage: scripts/suite.sh <board> <profile> <suite> [pytest args]
# Reads suite definitions from tests/suites.toml (test modules, base image mode,
# and active proxy backend). For suites starting from the latest stable release
# under the ci profile, prepares out/<board>/drill-base via drill-base.sh using
# GH_TOKEN and clears GH_TOKEN before invoking pytest; non-ci profiles boot
# directly from themselves. Excludes build_tree tests, which run inside the
# firmware build job.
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
