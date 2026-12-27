#!/bin/sh
# config: compose a board's configuration and verify the result.
# Usage: scripts/config.sh <board> [profile]   (boards/<board>.json; profiles: config/profiles, default dev)
# Merges the profile's seeds with the board's seed so each board builds in
# isolated build and output directories. Fails on an unknown board before
# touching the tree, and fails if make defconfig drops or alters any seed line.
# Writes the composed seeds and diffconfig to $ORBYT_WORKDIR/out/<board>.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards seeds tree

# Refuse non-Linux hosts before argument parsing (build/environment).
require_linux
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
	usage
fi
board=$1
profile=${2:-dev}
tree=$(workdir_tree)
ensure_fhs build "$@"

require_board "${board}"
require_sources "${tree}"

link_tree "${tree}"
write_board_table "${tree}"
out="${ORBYT_WORKDIR}/out/${board}"
mkdir -p "${out}"
wanted="${out}/seed-${profile}.config"
compose_seeds "${tree}" "${profile}" "${board}" "${wanted}"
info "make defconfig (${board}, ${profile})"
configure_tree "${tree}" "${wanted}"

diffconfig="${out}/diffconfig-${profile}"
(cd "${tree}" && ./scripts/diffconfig.sh) >"${diffconfig}" 2>/dev/null || die "scripts/diffconfig.sh failed"
info "config ok; diffconfig in ${diffconfig}"
