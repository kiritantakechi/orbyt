#!/bin/sh
# runs-cancel: cancel the build workflow's runs that this run of their branch supersedes (CI only).
# Usage: scripts/runs-cancel.sh   (GH_REPO, GITHUB_REF and GITHUB_RUN_NUMBER set)
# The older runs of the branch that have not ended go, one that waits for the
# signing's approval among them, but one whose publish job has begun, which
# finishes its release (failure-paths D20). One that is about to begin it is
# cancelled before it publishes, or finds that its branch has moved past it
# (release-publish). A re-run keeps its run's number, so it cancels no newer run.
# A pull request's runs are of another ref, and GitHub cancels those by the
# workflow's own concurrency group.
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
