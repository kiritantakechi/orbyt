#!/bin/sh
# toolchain-held: say whether the registry holds a toolchain's archive, as held=true|false.
# Usage: scripts/toolchain-held.sh <key> >>"$GITHUB_OUTPUT"
# Queries the registry anonymously; unreachable registries report held=false so
# main's workflow re-attests and pushes the archive idempotently.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use registry

[ "$#" -eq 1 ] || usage
reference=$(registry_reference "$1")
if oras manifest fetch --descriptor "${reference}" >/dev/null; then
	echo held=true
else
	echo held=false
fi
