#!/bin/sh
# drill-check: decide the check main's rules require, from a run's results.
# Usage: scripts/drill-check.sh [--bump-pull-request] <system-test> <sign> <drill>
# Each of the three is a job's result. It passes when the system tests passed,
# the upgrade drill of every board's build among them, and so did the drill of
# every signed candidate, or signing, and with it those drills, did not run: a
# pull request, or no release keys yet. A failed or rejected signing skips the
# drills too, and fails here (board-model D9). A bump's pull request builds
# nothing and passes: the push run of its branch reports the check
# (bump-branch-runs D3).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

if [ "${1:-}" = --bump-pull-request ]; then
	info "a bump's pull request builds nothing: its branch's push run reports the drills"
	exit 0
fi
[ "$#" -eq 3 ] || usage
system_test=$1 sign=$2 drill=$3

info "system-test: ${system_test}, sign: ${sign}, drill: ${drill}"
[ "${system_test}" = success ] || die "the system tests did not pass: ${system_test}"
case "${sign},${drill}" in
	success,success | skipped,skipped) ;;
	*) die "signing ran, so every signed candidate's drill must pass: sign ${sign}, drill ${drill}" ;;
esac
