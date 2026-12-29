#!/bin/sh
# download-key: print the download cache's key and the prefix of its keys, as key=<value> and prefix=<value>.
# Usage: scripts/download-key.sh >>"$GITHUB_OUTPUT"
# Hashes every repository file that determines fetched upstream source archives,
# crates, Go modules, or npm tarballs: upstream.lock, boards/, config/,
# patches/, feed package Makefiles and patches, feed/devel/, and
# crates/Cargo.lock. Shared across the host stage and every board firmware job.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 0 ] || usage
cd "${REPO_DIR}"
inputs=$(
	{
		printf '%s\n' upstream.lock crates/Cargo.lock
		for dir in boards config patches feed/devel; do
			if [ -d "${dir}" ]; then
				find "${dir}" -type f
			fi
		done
		find feed -type f \( -name Makefile -o -path '*/patches/*' \)
	} | LC_ALL=C sort -u
)
sums=$(printf '%s\n' "${inputs}" | xargs sha256sum --)
sources=$(printf '%s\n' "${sums}" | sha256)
printf 'key=dl-%s\nprefix=dl-\n' "${sources}"
