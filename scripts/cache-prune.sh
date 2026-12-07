#!/bin/sh
# cache-prune: delete the caches a run leaves superseded, and on the default branch those of merged branches and closed pull requests.
# Usage: scripts/cache-prune.sh <toolchain key>   (GH_REPO, GITHUB_REF and GITHUB_SHA set)
# Only a run that is current for its branch prunes, as publishing reads it: a
# run its branch has moved past by a change the build reads, a re-run of an older
# run among them, leaves every cache to the newer run (release-freshness D3).
# Of the run's own ref's caches, the current toolchain stays, and so do the
# newest download cache, the newest emulator and the newest compiler cache of
# each stage, the host's and each board's. A compiler cache's stage is its key without the settings
# hash and the run, the last two fields, so that a board id with a hyphen is one
# stage (release-integrity D6). A run on the default branch also deletes every
# cache of a branch that no longer exists or that is merged into it, and of a
# pull request that is closed. A branch is merged when the compare API finds it
# behind the default branch or identical (build-integrity D6), or when a merged
# pull request's head is the branch's head: a rebase or squash merge writes new
# commits on the default branch and leaves the branch diverged from it. Caches
# go by id or by ref, never by key alone, which other refs' caches may share. A
# cache GitHub evicted meanwhile is gone either way.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use runs

toolchain=${1:-}

[ -n "${toolchain}" ] || die "usage: cache-prune <toolchain key>"
[ -n "${GH_REPO:-}" ] && [ -n "${GITHUB_REF:-}" ] && [ -n "${GITHUB_SHA:-}" ] ||
	die "GH_REPO, GITHUB_REF and GITHUB_SHA must be set"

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
superseded=$(
	gh cache list --ref "${GITHUB_REF}" --limit 100 --sort created_at --order desc \
		--json id,key --jq '.[] | "\(.id) \(.key)"' |
		awk -v toolchain="${toolchain}" '
			$2 ~ /^toolchain-/ { if ($2 != toolchain) print $1; next }
			$2 ~ /^dl-/ { if (kept["dl"]++) print $1; next }
			$2 ~ /^emulator-/ { if (kept["emulator"]++) print $1; next }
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
