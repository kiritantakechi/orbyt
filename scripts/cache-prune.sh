#!/bin/sh
# cache-prune: delete superseded caches for the current ref, and on the default branch prune merged branches and closed pull requests.
# Usage: scripts/cache-prune.sh <toolchain key>   (GH_REPO, GITHUB_REF and GITHUB_SHA set)
# Only a run current for its branch prunes: if newer commits modified files read
# by build.yml, pruning is left to the newer run. For the run's own ref, retains
# the active toolchain key plus the newest download cache, emulator cache, uv
# cache, and per-stage compiler cache (derived by stripping the trailing
# settings hash and run ID so hyphenated board IDs stay intact). On the default
# branch, also removes caches belonging to deleted branches, closed pull
# requests, and merged branches (including squash or rebase merges matched via
# closed PR head SHAs).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use runs

# Refuse an empty key so pruning never treats every toolchain cache as stale.
if [ "$#" -ne 1 ] || [ -z "$1" ]; then
	usage
fi
toolchain=$1
: "${GH_REPO:?must be set}" "${GITHUB_REF:?must be set}" "${GITHUB_SHA:?must be set}"

case "${GITHUB_REF}" in
	refs/heads/*)
		branch=${GITHUB_REF#refs/heads/}
		newer=$(superseding_head "${GH_REPO}" "${GITHUB_SHA}" "${branch}") || exit 1
		if [ -n "${newer}" ]; then
			info "${branch} has moved from ${GITHUB_SHA} to ${newer}: the newer run of ${branch} prunes"
			exit 0
		fi
		;;
	*) ;;
esac

# The ids of the superseded caches of the run's ref, newest first.
listed=$(
	gh cache list --ref "${GITHUB_REF}" --limit 100 --sort created_at --order desc \
		--json id,key --jq '.[] | "\(.id) \(.key)"'
)
superseded=$(
	printf '%s\n' "${listed}" |
		awk -v toolchain="${toolchain}" '
			$2 ~ /^toolchain-/ { if ($2 != toolchain) print $1; next }
			$2 ~ /^dl-/ { if (kept["dl"]++) print $1; next }
			$2 ~ /^emulator-/ { if (kept["emulator"]++) print $1; next }
			$2 ~ /^uv-/ { if (kept["uv"]++) print $1; next }
			$2 ~ /^compiler-cache-/ { stage = $2; sub(/-[^-]*-[^-]*$/, "", stage); if (kept[stage]++) print $1 }
		'
)
for id in ${superseded}; do
	info "deleting superseded cache ${id}"
	gh cache delete "${id}" || info "cache ${id} was not deleted"
done

default=$(gh api "repos/${GH_REPO}" --jq .default_branch)
[ "${GITHUB_REF}" = "refs/heads/${default}" ] || exit 0
# Each branch as its name and its head, one a line.
branches=$(gh api --paginate "repos/${GH_REPO}/branches" --jq '.[] | "\(.name) \(.commit.sha)"')
refs=$(gh cache list --limit 1000 --json ref --jq '[.[].ref] | unique | .[]')
for ref in ${refs}; do
	case "${ref}" in
		"refs/heads/${default}") continue ;;
		refs/heads/*)
			name=${ref#refs/heads/}
			head=$(printf '%s\n' "${branches}" | awk -v name="${name}" '$1 == name { print $2 }')
			if [ -z "${head}" ]; then
				why="deleted"
			else
				status=$(gh api "repos/${GH_REPO}/compare/${default}...${name}" --jq .status)
				case "${status}" in
					behind | identical) why="merged into ${default}" ;;
					*)
						merged=$(gh api "repos/${GH_REPO}/pulls" -X GET -f state=closed -f per_page=100 \
							-f "head=${GH_REPO%%/*}:${name}" --jq '.[] | select(.merged_at != null) | .head.sha')
						printf '%s\n' "${merged}" | grep -Fqx -- "${head}" || continue
						why="merged into ${default} by its pull request"
						;;
				esac
			fi
			;;
		refs/pull/*/merge)
			name=${ref#refs/pull/}
			name=${name%/merge}
			state=$(gh api "repos/${GH_REPO}/pulls/${name}" --jq .state)
			[ "${state}" = closed ] || continue
			name="pull request ${name}"
			why="closed"
			;;
		*) continue ;;
	esac
	info "deleting the caches of ${name}, ${why}"
	gh cache delete --all --ref "${ref}" || info "the caches of ${name} were not all deleted"
done
