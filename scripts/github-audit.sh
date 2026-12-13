#!/bin/sh
# github-audit: check the GitHub settings the release pipeline relies on (r4s-release-pipeline D7).
# Usage: scripts/github-audit.sh [owner/repository]
# Settings, not code, so they are read back from GitHub (gh api):
#  - the release-signing environment waits for a reviewer's approval before any
#    job that uses it runs, which no administrator may bypass, and only main and
#    bump/* may deploy to it;
#  - main's rules require the checks check and upgrade-drill, so no bump is
#    merged unless its candidate passed the drill, and forbid deleting main and
#    every push to it that is not a fast-forward;
#  - an active tag ruleset forbids moving or deleting the release tags, r*
#    (release-chain-hardening D8);
#  - published releases are immutable: their assets, like their tags, never
#    change (release-provenance D3);
#  - the secret BUMP_PUSH_TOKEN exists, the token the weekly bump pushes and
#    opens its pull request with, so that the branch's build runs (its name only:
#    no one reads a secret's value).
# Reading the secrets and the releases' immutability needs administration
# access, which a workflow's token cannot have: then the audit says it could
# not read them (bump-branch-runs D4).
# Reports every finding, then fails if there was one.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use github

ENVIRONMENT=release-signing
# The branches that may deploy to it, as gh lists them: sorted, one line.
BRANCHES="bump/* main"
CHECKS="check upgrade-drill"
# What main's rules forbid, by the rules' types.
FORBIDDEN="deletion non_fast_forward"
RELEASE_TAGS='refs/tags/r*'
PUSH_SECRET=BUMP_PUSH_TOKEN

repository=${1:-$(github_repository)}

failed=0

# pass <finding>: report a finding that holds.
pass() {
	printf 'ok    %s\n' "$*"
}

# fail <finding>: report one that does not, and carry on, so that one run
# reports them all.
fail() {
	printf 'FAIL  %s\n' "$*"
	failed=1
}

environment=$(gh api "repos/${repository}/environments/${ENVIRONMENT}" 2>/dev/null) || environment=
if [ -z "${environment}" ]; then
	fail "no environment ${ENVIRONMENT}"
else
	reviewers=$(printf '%s' "${environment}" |
		jq '[.protection_rules[]? | select(.type == "required_reviewers") | .reviewers[]?] | length')
	if [ "${reviewers}" -gt 0 ]; then
		pass "${ENVIRONMENT} waits for one of ${reviewers} reviewer(s)"
	else
		fail "${ENVIRONMENT} runs without a reviewer's approval"
	fi
	if printf '%s' "${environment}" | jq -e '.can_admins_bypass == false' >/dev/null; then
		pass "${ENVIRONMENT}'s approval is bypassed by no administrator"
	else
		fail "${ENVIRONMENT}'s approval may be bypassed by administrators"
	fi
	policies=$(gh api "repos/${repository}/environments/${ENVIRONMENT}/deployment-branch-policies" \
		--jq '[.branch_policies[].name] | sort | join(" ")' 2>/dev/null) || policies=
	if [ "${policies}" = "${BRANCHES}" ]; then
		pass "${ENVIRONMENT} deploys from ${BRANCHES} only"
	else
		fail "${ENVIRONMENT} deploys from '${policies}', not from ${BRANCHES} only"
	fi
fi

rules=$(gh api "repos/${repository}/rules/branches/main" 2>/dev/null) || rules='[]'
required=$(printf '%s' "${rules}" |
	jq -r '[.[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context] | join(" ")')
for check in ${CHECKS}; do
	case " ${required} " in
		*" ${check} "*) pass "main requires ${check}" ;;
		*) fail "main does not require ${check}" ;;
	esac
done
types=$(printf '%s' "${rules}" | jq -r '[.[].type] | join(" ")')
for rule in ${FORBIDDEN}; do
	case " ${types} " in
		*" ${rule} "*) pass "main's rules include ${rule}" ;;
		*) fail "main's rules lack ${rule}" ;;
	esac
done

# The release tags: an active tag ruleset that names them, excludes nothing,
# and forbids both moving (update) and deleting them.
rulesets=$(gh api "repos/${repository}/rulesets" \
	--jq '.[] | select(.target == "tag" and .enforcement == "active") | .id' 2>/dev/null) || rulesets=
protected=
for id in ${rulesets}; do
	protected=$(gh api "repos/${repository}/rulesets/${id}" 2>/dev/null |
		jq -r --arg tags "${RELEASE_TAGS}" '
			select((.conditions.ref_name.include | any(. == $tags or . == "~ALL"))
				and (.conditions.ref_name.exclude // [] | length == 0)
				and ([.rules[].type] as $types | all("deletion", "update"; IN($types[]))))
			| .name') || protected=
	[ -z "${protected}" ] || break
done
if [ -n "${protected}" ]; then
	pass "the release tags (${RELEASE_TAGS}) can be neither moved nor deleted (ruleset ${protected})"
else
	fail "no active tag ruleset keeps the release tags (${RELEASE_TAGS}) from being moved or deleted"
fi

immutable=$(gh api "repos/${repository}/immutable-releases" --jq .enabled 2>/dev/null) || immutable=
case "${immutable}" in
	true) pass "published releases are immutable" ;;
	false) fail "published releases can still change: enable release immutability (docs/release-flow.md)" ;;
	*) printf 'note  whether releases are immutable needs administration access to read\n' ;;
esac

# The secret itself, or else the list of secrets: readable, it lacks the secret.
if gh api "repos/${repository}/actions/secrets/${PUSH_SECRET}" >/dev/null 2>&1; then
	pass "the weekly bump has its push token (${PUSH_SECRET})"
elif gh api "repos/${repository}/actions/secrets" >/dev/null 2>&1; then
	fail "no secret ${PUSH_SECRET}: the weekly bump cannot push its branch (docs/release-flow.md)"
else
	printf 'note  whether the secret %s exists needs administration access to read\n' "${PUSH_SECRET}"
fi

[ "${failed}" -eq 0 ] || die "the repository's settings do not hold what the release pipeline needs"
info "the repository's settings hold"
