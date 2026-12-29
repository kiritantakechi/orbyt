#!/bin/sh
# github-audit: check the GitHub repository settings required by the release pipeline.
# Usage: scripts/github-audit.sh [owner/repository]
# Verifies live repository settings via the GitHub API (gh api):
#  - the release-signing environment requires reviewer approval with no
#    administrator bypass and restricts deployments to main and bump/*;
#  - main's branch rules require the `check` and `upgrade-drill` status checks
#    and forbid branch deletion and non-fast-forward pushes;
#  - an active tag ruleset protects release tags (r*) against updates and deletion;
#  - published releases are immutable;
#  - the BUMP_PUSH_TOKEN repository secret exists (checked by name only).
# Endpoints requiring repository administration access (release immutability and
# repository secrets) emit informational notes when queried with a read-only token.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use audit github

ENVIRONMENT=release-signing
# The branches that may deploy to it, as gh lists them: sorted, one line.
BRANCHES="bump/* main"
CHECKS="check upgrade-drill"
# What main's rules forbid, by the rules' types.
FORBIDDEN="deletion non_fast_forward"
RELEASE_TAGS='refs/tags/r*'
PUSH_SECRET=BUMP_PUSH_TOKEN

[ "$#" -le 1 ] || usage
repository=${1:-$(github_repository)}

# setting <path> [gh option...]: what GitHub answers for the repository's <path>;
# nothing when there is none, or none this login may read.
setting() (
	path=$1
	shift
	answer=$(gh api "repos/${repository}/${path}" "$@" 2>/dev/null) || exit 0
	printf '%s\n' "${answer}"
)

environment=$(setting "environments/${ENVIRONMENT}")
if [ -z "${environment}" ]; then
	audit_fail "no environment ${ENVIRONMENT}"
else
	reviewers=$(printf '%s\n' "${environment}" |
		jq '[.protection_rules[]? | select(.type == "required_reviewers") | .reviewers[]?] | length')
	bypass=$(printf '%s\n' "${environment}" | jq .can_admins_bypass)
	branches=$(setting "environments/${ENVIRONMENT}/deployment-branch-policies" \
		--jq '[.branch_policies[]?.name] | sort | join(" ")')
	audit_expect "${ENVIRONMENT} waits for one of ${reviewers} reviewer(s)" \
		"${ENVIRONMENT} runs without a reviewer's approval" [ "${reviewers}" -gt 0 ]
	audit_expect "${ENVIRONMENT}'s approval is bypassed by no administrator" \
		"${ENVIRONMENT}'s approval may be bypassed by administrators" [ "${bypass}" = false ]
	audit_expect "${ENVIRONMENT} deploys from ${BRANCHES} only" \
		"${ENVIRONMENT} deploys from '${branches}', not from ${BRANCHES} only" [ "${branches}" = "${BRANCHES}" ]
fi

scratch_dir orbyt-audit
setting rules/branches/main >"${scratch}/rules.json"
jq -r '.[]? | select(.type == "required_status_checks") | .parameters.required_status_checks[]?.context // empty' \
	"${scratch}/rules.json" >"${scratch}/checks"
jq -r '.[]?.type // empty' "${scratch}/rules.json" >"${scratch}/types"
for check in ${CHECKS}; do
	audit_expect "main requires ${check}" "main does not require ${check}" \
		grep -Fqx -- "${check}" "${scratch}/checks"
done
for rule in ${FORBIDDEN}; do
	audit_expect "main's rules include ${rule}" "main's rules lack ${rule}" \
		grep -Fqx -- "${rule}" "${scratch}/types"
done

# The release tags: an active tag ruleset that names them, excludes nothing,
# allows no bypass, and forbids both moving (update) and deleting them.
rulesets=$(setting rulesets --jq '.[]? | select(.target == "tag" and .enforcement == "active") | .id')
protected=
for id in ${rulesets}; do
	ruleset=$(setting "rulesets/${id}")
	[ -n "${ruleset}" ] || continue
	protected=$(printf '%s\n' "${ruleset}" | jq -r --arg tags "${RELEASE_TAGS}" '
		select((.conditions.ref_name.include // [] | any(. == $tags or . == "~ALL"))
			and (.conditions.ref_name.exclude // [] | length == 0)
			and ((.bypass_actors // []) | length == 0)
			and ([.rules[]?.type] as $types | all("deletion", "update"; IN($types[]))))
		| .name')
	[ -z "${protected}" ] || break
done
audit_expect "the release tags (${RELEASE_TAGS}) can be neither moved nor deleted (ruleset ${protected})" \
	"no active tag ruleset keeps the release tags (${RELEASE_TAGS}) from being moved or deleted" \
	[ -n "${protected}" ]

immutable=$(setting immutable-releases --jq .enabled)
case "${immutable}" in
	true) audit_pass "published releases are immutable" ;;
	false) audit_fail "published releases can still change: enable release immutability (docs/release-flow.md)" ;;
	*) audit_note "whether releases are immutable needs administration access to read" ;;
esac

# The secret itself, or else the list of secrets: readable, it lacks the secret.
secret=$(setting "actions/secrets/${PUSH_SECRET}")
secrets=$(setting actions/secrets)
if [ -n "${secret}" ]; then
	audit_pass "the weekly bump has its push token (${PUSH_SECRET})"
elif [ -n "${secrets}" ]; then
	audit_fail "no secret ${PUSH_SECRET}: the weekly bump cannot push its branch (docs/release-flow.md)"
else
	audit_note "whether the secret ${PUSH_SECRET} exists needs administration access to read"
fi

audit_end "the repository's settings hold" "the repository's settings do not hold what the release pipeline needs"
