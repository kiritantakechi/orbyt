#!/bin/sh
# download-key: print the download cache's key and the prefix of its keys, as key=<value> and prefix=<value>.
# Usage: scripts/download-key.sh >>"$GITHUB_OUTPUT"
# The download cache holds the sources the build fetches, crates, Go modules and
# npm packages among them (release-integrity D6). Its key covers what names them,
# each file by its path and content: upstream.lock, whose trees name their
# packages' sources; the patches, to the trees and to the feed's packages, which
# move a source or a lockfile; the makefiles of the feed; and the lockfile of
# Orbyt's own crates (failure-paths D20). The host stage and every board's restore
# it by the same key, by which a board's whose build passed save it (tooling-hygiene
# D2).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

cd "${REPO_DIR}"
sources=$(
	{
		printf '%s\n' upstream.lock crates/Cargo.lock
		find patches feed/devel -type f
		find feed -type f \( -name Makefile -o -path '*/patches/*' \)
	} | LC_ALL=C sort -u | xargs sha256sum | sha256
)
printf 'key=dl-%s\nprefix=dl-\n' "${sources}"
