#!/bin/sh
# suites: print the names of the system tests' suites as a JSON list (clear-structure D3).
# Usage: scripts/suites.sh
# One per description in tests/suites.toml, in its order; CI runs each on every
# board's build, in a job of its own.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use suites

[ "$#" -eq 0 ] || usage
suites | jq -c 'map(.name)'
