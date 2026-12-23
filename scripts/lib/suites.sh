# suites: the system tests' suites (tests/suites.toml, clear-structure D3).
# Usage: use suites   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

SUITES_FILE="${REPO_DIR}/tests/suites.toml"

# suites: the suites as a JSON list, in the file's order.
suites() (
	yq -p toml -o json .suite "${SUITES_FILE}"
)

# suite_field <suite> <jq filter>: a fact of a suite's description, nothing when
# the suite does not state it. Dies on an unknown suite, naming the known ones.
suite_field() (
	all=$(suites)
	description=$(printf '%s\n' "${all}" | jq -c --arg name "$1" '.[] | select(.name == $name)')
	if [ -z "${description}" ]; then
		known=$(printf '%s\n' "${all}" | jq -r 'map(.name) | join(" ")')
		die "no suite '$1' (suites: ${known})"
	fi
	printf '%s\n' "${description}" | jq -r "$2 // empty"
)
