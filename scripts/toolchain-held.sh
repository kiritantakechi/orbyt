#!/bin/sh
# toolchain-held: say whether the registry holds a toolchain's archive, as held=true|false.
# Usage: scripts/toolchain-held.sh <key> >>"$GITHUB_OUTPUT"
# A registry that cannot be reached holds nothing: main's run then publishes
# the archive again, which replaces the tag's manifest with an equal one
# (toolchain-registry D1).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use registry

[ "$#" -eq 1 ] || die "usage: toolchain-held <key>"
reference=$(registry_reference "$1")
if oras manifest fetch --descriptor "${reference}" >/dev/null; then
	echo held=true
else
	echo held=false
fi
