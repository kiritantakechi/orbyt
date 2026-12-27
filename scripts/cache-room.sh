#!/bin/sh
# cache-room: say whether a cache of the paths fits next to the repository's caches, as save=true|false.
# Usage: scripts/cache-room.sh <path>... >>"$GITHUB_OUTPUT"   (GH_REPO and GITHUB_REF set; ORBYT_CACHE_SAVERS)
# GitHub enforces ORBYT_CACHE_QUOTA across all refs and evicts the least
# recently used caches when exceeded. To prevent non-default branches from
# evicting main's shared caches, non-default runs only save when existing active
# caches plus the uncompressed disk size of <path>... multiplied by
# ORBYT_CACHE_SAVERS fit within quota. Runs on the default branch always save
# and prune superseded entries afterwards (cache-prune.sh).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

# 10 GB, the repository's limit, read as the smaller of its two meanings.
ORBYT_CACHE_QUOTA=${ORBYT_CACHE_QUOTA:-10000000000}
# The jobs that may save a cache like this one at the same time.
ORBYT_CACHE_SAVERS=${ORBYT_CACHE_SAVERS:-1}

[ "$#" -gt 0 ] || usage
case "${ORBYT_CACHE_SAVERS}" in
	'' | 0* | *[!0-9]*) die "ORBYT_CACHE_SAVERS must be a positive number: ${ORBYT_CACHE_SAVERS}" ;;
	*) ;;
esac
: "${GH_REPO:?must be set}" "${GITHUB_REF:?must be set}"

default=$(gh api "repos/${GH_REPO}" --jq .default_branch)
if [ "${GITHUB_REF}" = "refs/heads/${default}" ]; then
	info "${GITHUB_REF} is the default branch: saving"
	echo save=true
	exit 0
fi
used=$(gh api "repos/${GH_REPO}/actions/cache/usage" --jq .active_caches_size_in_bytes)
size=$(du -sk -- "$@" | awk -v savers="${ORBYT_CACHE_SAVERS}" '{ size += $1 } END { print size * 1024 * savers }')
if [ $((used + size)) -le "${ORBYT_CACHE_QUOTA}" ]; then
	info "${size} bytes for ${ORBYT_CACHE_SAVERS} saving jobs fit next to the ${used} bytes of caches present: saving"
	echo save=true
else
	info "${size} bytes for ${ORBYT_CACHE_SAVERS} saving jobs do not fit next to the ${used} bytes of caches present (quota ${ORBYT_CACHE_QUOTA}): not saving"
	echo save=false
fi
