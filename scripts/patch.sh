#!/bin/sh
# patch: put the sources on the pinned commits with patches/<repo>/*.patch applied.
# Usage: scripts/patch.sh
# Applies each repository's patch series in the git object database first and
# switches the work tree in a single detached checkout so unchanged files retain
# their modification times. Aborts before touching the work tree if any patch
# fails to apply.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use upstream

require_linux
[ "$#" -eq 0 ] || usage
tree=$(workdir_tree)
ensure_fhs build "$@"

require_sources "${tree}"
patch_tree openwrt "${tree}"
# The build timestamp is the pinned commit's, whenever the patches were applied
# (scripts/get_source_date_epoch.sh reads version.date first). It is written only
# when it changes, like every other file.
epoch=$(lock_field openwrt epoch)
recorded=$(cat "${tree}/version.date" 2>/dev/null || true)
[ "${recorded}" = "${epoch}" ] || printf '%s\n' "${epoch}" >"${tree}/version.date"
feeds=$(lock_feeds)
for feed in ${feeds}; do
	patch_tree "${feed}" "${tree}/feeds/${feed}"
done

# Our own feed wins over every package of the same name: scripts/feeds keeps
# the first feed it installs a name from (-f overrides core packages only), so
# ours goes first, onto no links from an earlier run, and the others after.
log="${ORBYT_WORKDIR}/feeds.log"
(
	cd "${tree}" &&
		./scripts/feeds update -i -a &&
		./scripts/feeds uninstall -a &&
		./scripts/feeds install -a -f -p orbyt &&
		./scripts/feeds install -a
) >"${log}" 2>&1 || die "feeds index/install failed; see ${log}"
head=$(git -C "${tree}" rev-parse HEAD)
info "patched tree at ${head}"
