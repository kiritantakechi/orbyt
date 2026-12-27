#!/bin/sh
# compiler-cache-key: print a stage's compiler cache key and the prefix of its keys, as key=<value> and prefix=<value>.
# Usage: scripts/compiler-cache-key.sh <stage> >>"$GITHUB_OUTPUT"   (host, or a board)
# Each stage maintains its own compiler cache keyed by stage name, non-comment
# settings in config/ccache.conf, and the CI run ID. Comment edits in
# ccache.conf preserve existing caches.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards

[ "$#" -eq 1 ] || usage
stage=$1
[ "${stage}" = host ] || require_board "${stage}"

active=$(grep -Ev '^[[:space:]]*(#|$)' "${REPO_DIR}/config/ccache.conf") || [ "$?" -eq 1 ] ||
	die "cannot read ${REPO_DIR}/config/ccache.conf"
settings=$(printf '%s\n' "${active}" | sha256)
prefix="compiler-cache-${stage}-${settings}-"
printf 'key=%s%s\nprefix=%s\n' "${prefix}" "${GITHUB_RUN_ID:-local}" "${prefix}"
