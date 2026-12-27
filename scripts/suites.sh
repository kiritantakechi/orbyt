#!/bin/sh
# suites: print the names of the system tests' suites as a JSON list.
# Usage: scripts/suites.sh
# Lists suite names from tests/suites.toml in declaration order for CI matrix
# expansion.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use suites

[ "$#" -eq 0 ] || usage
all=$(suites)
printf '%s\n' "${all}" | jq -c 'map(.name)'
