#!/bin/sh
# fetch: fetch the pinned upstream sources into $ORBYT_WORKDIR/openwrt.
# Usage: scripts/fetch.sh
# Checks out new trees at their pinned commits and leaves existing trees in
# place until patch.sh moves them, preserving file modification times across
# unchanged files.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards upstream

require_linux
[ "$#" -eq 0 ] || usage
tree=$(workdir_tree)
ensure_fhs build "$@"

feeds=$(lock_feeds)
for name in openwrt ${feeds}; do
	sha=$(lock_field "${name}" sha)
	info "${name} @ ${sha}"
done
fetch_locked openwrt "${tree}"
for feed in ${feeds}; do
	fetch_locked "${feed}" "${tree}/feeds/${feed}"
done

# Shared download cache, kept outside the tree so CI can cache it on its own.
mkdir -p "${ORBYT_WORKDIR}/dl"
symlink "${ORBYT_WORKDIR}/dl" "${tree}/dl"

# Every feed is pinned by SHA (src-git <name> <url>^<sha>); our own feed is linked.
feeds_conf="${tree}/feeds.conf"
: >"${feeds_conf}"
for feed in ${feeds}; do
	url=$(lock_field "${feed}" url)
	sha=$(lock_field "${feed}" sha)
	printf 'src-git %s %s^%s\n' "${feed}" "${url}" "${sha}" >>"${feeds_conf}"
done
printf 'src-link orbyt %s\n' "${REPO_DIR}/feed" >>"${feeds_conf}"
symlink "${REPO_DIR}/feed" "${tree}/feeds/orbyt"
# The A/B U-Boot sources and the board table, read by uboot-rockchip, our
# uboot-orbyt-qemu and the image recipe; in place before patch builds the
# package indexes, since those Makefiles include them.
mkdir -p "${tree}/env"
symlink "${REPO_DIR}/uboot" "${tree}/env/uboot"
write_board_table "${tree}"
info "sources ready in ${tree}"
