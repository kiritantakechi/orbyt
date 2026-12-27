#!/bin/sh
# drill-check: evaluate main's required upgrade-drill check from workflow job results.
# Usage: scripts/drill-check.sh [--bump-pull-request] <system-test> <sign> <drill>
# Passes when system-test succeeded and either both sign and drill succeeded or
# both were skipped (pull requests or repositories with RELEASE_SIGNING unset).
# Fails if signing failed, was rejected, or skipped drill after running. On a
# bump/* pull_request event (--bump-pull-request), passes immediately because
# the bump branch's push run executes the signed drill and reports upgrade-drill.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

if [ "${1:-}" = --bump-pull-request ]; then
	[ "$#" -eq 1 ] || [ "$#" -eq 4 ] || usage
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
