#!/bin/sh
# runs-cancel: cancel the build workflow's runs that this run of their branch supersedes (CI only).
# Usage: scripts/runs-cancel.sh   (GH_REPO, GITHUB_REF and GITHUB_RUN_NUMBER set)
# Cancels older incomplete runs on the same branch (including runs awaiting
# signing approval), and on main also cancels waiting runs of deleted bump/*
# branches, sparing any run whose `publish` job is already in progress.
# Re-runs preserve their original run_number and therefore never cancel newer
# runs; pull_request runs use their own workflow concurrency group.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 0 ] || usage
: "${GH_REPO:?must be set}" "${GITHUB_REF:?must be set}" "${GITHUB_RUN_NUMBER:?must be set}"

branch=${GITHUB_REF#refs/heads/}
older=$(gh api "repos/${GH_REPO}/actions/workflows/build.yml/runs" --method GET --paginate \
	-f "branch=${branch}" -f per_page=100 --jq ".workflow_runs[]
		| select(.event != \"pull_request\" and .status != \"completed\")
		| select(.run_number < ${GITHUB_RUN_NUMBER}) | .id") ||
	die "cannot list the runs of ${branch}"
if [ "${branch}" = main ]; then
	scratch_dir orbyt-runs-cancel
	gh api --paginate "repos/${GH_REPO}/branches" --jq '.[].name' >"${scratch}/branches" ||
		die "cannot list the branches of ${GH_REPO}"
	gh api "repos/${GH_REPO}/actions/workflows/build.yml/runs" --method GET --paginate \
		-f per_page=100 --jq '.workflow_runs[]
			| select(.event != "pull_request" and .status == "waiting"
				and ((.head_branch // "") | startswith("bump/")))
			| "\(.id)\t\(.head_branch)"' >"${scratch}/waiting" ||
		die "cannot list the waiting bump runs of ${GH_REPO}"
	tab=$(printf '\t')
	while IFS="${tab}" read -r run head_branch; do
		[ -n "${run}" ] || continue
		grep -Fqx -- "${head_branch}" "${scratch}/branches" && continue
		older="${older:+${older} }${run}"
	done <"${scratch}/waiting"
fi
for run in ${older}; do
	publishing=$(gh api "repos/${GH_REPO}/actions/runs/${run}/jobs" --method GET --paginate \
		-f per_page=100 --jq '.jobs[] | select(.name == "publish" and .status == "in_progress") | .id') ||
		die "cannot read the jobs of run ${run}"
	if [ -n "${publishing}" ]; then
		info "run ${run} publishes its release: it goes on"
	elif gh api "repos/${GH_REPO}/actions/runs/${run}/cancel" --method POST >/dev/null; then
		info "cancelled run ${run}"
	else
		info "run ${run} was not cancelled: it has ended, or publishes nothing, as ${branch} has moved past it"
	fi
done
