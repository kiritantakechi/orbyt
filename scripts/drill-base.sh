#!/bin/sh
# drill-base: prepare the base image a board's upgrade drill boots from.
# Usage: scripts/drill-base.sh <board>
# Populates out/<board>/drill-base with the board's verified factory image from
# the latest stable GitHub release, or falls back to this run's own ci build
# when GitHub reports HTTP 404 (no stable release yet) or when a newly added
# board is not yet present in the latest stable release. Any other GitHub API or
# download failure aborts immediately. Pairs the base image with this build's
# QEMU U-Boot binary and writes a drill-base manifest for emu-prepare.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards github manifest

[ "$#" -eq 1 ] || usage
board=$1

workdir_tree >/dev/null
device=$(board_field "${board}" .device)
ci="${ORBYT_WORKDIR}/out/${board}/ci"
base="${ORBYT_WORKDIR}/out/${board}/drill-base"
repository=$(github_repository)
[ -f "${ci}/manifest.json" ] || die "no build outputs in ${ci}"

scratch_dir orbyt-drill-base
rm -rf "${base}"
mkdir -p "${base}/targets"

if gh api "repos/${repository}/releases/latest" >"${scratch}/release.json" 2>"${scratch}/error"; then
	tag=$(jq -r .tag_name "${scratch}/release.json")
else
	error=$(cat "${scratch}/error")
	case "${error}" in
		*"HTTP 404"*) tag= ;;
		*) die "cannot look up the latest release of ${repository}: ${error}" ;;
	esac
fi
manifest="${device}-manifest.json"
if [ -n "${tag}" ] &&
	jq -e --arg name "${manifest}" 'any(.assets[]; .name == $name)' "${scratch}/release.json" >/dev/null; then
	gh release download "${tag}" --repo "${repository}" --pattern "${manifest}" --dir "${scratch}" ||
		die "cannot download ${manifest} of ${tag}"
	manifest_files_check "${scratch}/${manifest}"
	image=$(manifest_image "${scratch}/${manifest}" factory)
	gh release download "${tag}" --repo "${repository}" --pattern "${image#targets/}" \
		--dir "${base}/targets" || die "cannot download ${image#targets/} of ${tag}"
	manifest_verify "${scratch}/${manifest}" "${base}" '-factory\.img\.gz$'
	built="${scratch}/${manifest}"
	info "drill base: ${tag}, the latest stable release"
else
	if [ -n "${tag}" ]; then
		reason="${tag}, the latest stable release, carries no ${board}"
	else
		reason="no stable release yet"
	fi
	cp "${ci}"/targets/*-factory.img.gz "${base}/targets/"
	built="${ci}/manifest.json"
	info "drill base: this build (${reason})"
fi
cp "${ci}/u-boot-qemu.bin" "${base}/"
jq '. + {profile: "drill-base"}' "${built}" | manifest_write "${base}"
