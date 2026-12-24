#!/bin/sh
# release-assemble: assemble every board's signed build into one release (r4s-release-pipeline D3, board-model D10).
# Usage: scripts/release-assemble.sh <signed> <release> [--boards <id>,...] [--lock <file>]
# <signed> holds each board's signed build, release-sign's output, in a directory
# named after the board: every board of boards/, or exactly those --boards names,
# so that no board's devices are left without their set. <release> receives the
# release: each board's factory and upgrade images, which carry its device's
# name; its package repository as apk lays it out (the feeds and the target's
# kmods) and its manifest.json with the signature, named after its device
# (<device>-repo.tar, <device>-manifest.json, <device>-manifest.json.sig);
# SHA256SUMS of all these; and release.json: the tag, whether it is a candidate,
# the notes, the boards and the assets. The images are links to the signed
# builds' where the file system allows. What the release is, its manifests say,
# as they were signed (release-chain-hardening D5): a candidate is a
# pre-release, and the tag is r<date>-<openwrt>-<sequence>, the date being that
# of the commit built: what the tag says comes from the builds alone, so that a
# release assembled again keeps its tag (failure-paths D20). Nothing is assembled
# unless every image and index of a board matches its manifest, and every board
# was built from the same sources (upstream.lock, patches, upstream commit and
# this repository's commit) and signed as the same release, so a release never
# mixes builds; the notes name the lock the builds were made from, which the
# checkout's (or --lock's) must be. release-publish then publishes it.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards manifest upstream

# place <file> <directory>: put <file> into <directory> as a link, or as a copy
# on another file system; a release is assembled once and never changed.
place() {
	ln "$1" "$2/" 2>/dev/null || cp "$1" "$2/"
}

[ "$#" -ge 2 ] || usage
signed=$1
release=$2
shift 2
wanted=$(board_ids)
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--boards) wanted=$(printf '%s\n' "$2" | tr ',' '\n') ;;
		--lock) LOCK_FILE=$2 ;;
		*) usage ;;
	esac
	shift 2
done
[ -f "${LOCK_FILE}" ] || die "no lock file ${LOCK_FILE}"
[ ! -e "${release}" ] || die "${release} exists already"

scratch_dir orbyt-release

# Each board's build is one build: every image and package index is the one its
# manifest lists.
boards=
for build in "${signed}"/*/; do
	[ -d "${build}" ] || continue
	build=${build%/}
	board=${build##*/}
	device=$(board_field "${board}" .device)
	manifest="${build}/manifest.json"
	[ -f "${manifest}" ] && [ -f "${manifest}.sig" ] || die "${build} is not signed (no manifest.json.sig)"
	named=$(jq -r '"\(.board) \(.device)"' "${manifest}")
	[ "${named}" = "${board} ${device}" ] ||
		die "${build} holds the build of ${named}, not of ${board} ${device}"
	manifest_files_check "${manifest}"
	manifest_verify "${manifest}" "${build}" '^targets/.*\.gz$|/packages\.adb$'
	boards="${boards:+${boards} }${board}"
done
[ -n "${boards}" ] || die "no signed builds in ${signed}"
for board in ${wanted}; do
	require_board "${board}"
done
held=$(printf '%s\n' "${boards}" | tr ' ' '\n' | LC_ALL=C sort | paste -sd ' ' -)
asked=$(printf '%s\n' "${wanted}" | LC_ALL=C sort | paste -sd ' ' -)
[ "${held}" = "${asked}" ] ||
	die "the release is of ${asked}, but ${signed} holds the builds of ${held}"

# The boards' builds come from the same sources, and were signed as one release.
first=${boards%% *}
built="${signed}/${first}/manifest.json"
for board in ${boards}; do
	manifest="${signed}/${board}/manifest.json"
	for field in upstream_lock_sha256 patches_sha256 openwrt_head commit; do
		ours=$(jq -r ".${field}" "${built}")
		theirs=$(jq -r ".${field}" "${manifest}")
		[ "${theirs}" = "${ours}" ] ||
			die "${first} and ${board} were built from different sources: their ${field} differs"
	done
	ours=$(jq -c .release "${built}")
	theirs=$(jq -c .release "${manifest}")
	[ "${theirs}" = "${ours}" ] ||
		die "${first} and ${board} were signed as different releases: ${ours} and ${theirs}"
done
release_check "${built}"
channel=$(jq -r .release.channel "${built}")
sequence=$(jq -r .release.sequence "${built}")
case "${channel}" in
	candidate) prerelease=true ;;
	*) prerelease=false ;;
esac

# The notes name the lock the builds were made from.
checkout_lock=$(lock_sha256)
built_lock=$(jq -r .upstream_lock_sha256 "${built}")
[ "${checkout_lock}" = "${built_lock}" ] ||
	die "${LOCK_FILE} is not the upstream.lock the builds were made from"
openwrt=$(lock_field openwrt sha)
date=$(jq -r '.commit_date | gsub("-"; "")' "${built}")
short=$(printf %.7s "${openwrt}")
tag="r${date}-${short}-${sequence}"
mkdir -p "${release}"
for board in ${boards}; do
	build="${signed}/${board}"
	device=$(board_field "${board}" .device)
	for image in "${build}"/targets/*.gz; do
		[ ! -e "${release}/${image##*/}" ] || die "two boards have an image named ${image##*/}"
		place "${image}" "${release}"
	done
	tar -cf "${release}/${device}-repo.tar" -C "${build}" packages targets/packages
	cp "${build}/manifest.json" "${release}/${device}-manifest.json"
	cp "${build}/manifest.json.sig" "${release}/${device}-manifest.json.sig"
done
write_checksums "${release}"

notes="${scratch}/notes.md"
patches_sha256=$(jq -r .patches_sha256 "${built}")
kernel=$(jq -r .kernel_version "${built}")
# Every source the lock pins, in its order.
sources=$(
	lock_names | while read -r name; do
		sha=$(lock_field "${name}" sha)
		printf -- "- %s \`%s\`\n" "${name}" "${sha}"
	done
)
cat >"${notes}" <<NOTES
Built from these upstream commits (upstream.lock):

${sources}

Patch queue: \`${patches_sha256}\` (sha256 of patches/)
Kernel: \`${kernel}\`
Boards: ${boards}
NOTES
list_files "${release}" |
	jq -R -n --arg tag "${tag}" --argjson prerelease "${prerelease}" --rawfile notes "${notes}" \
		--arg boards "${boards}" \
		'{tag: $tag, prerelease: $prerelease, notes: $notes, boards: ($boards | split(" ")),
		assets: [inputs]}' >"${scratch}/release.json"
mv "${scratch}/release.json" "${release}/release.json"
info "release ${tag} assembled in ${release}"
