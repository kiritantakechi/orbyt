#!/bin/sh
# release-publish: assemble every board's signed build into one release and publish it (r4s-release-pipeline D3, board-model D10).
# Usage: scripts/release-publish.sh <signed> <release> [--boards <id>,...] [--lock <file>] [--upload]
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
# pre-release, and the tag is r<date>-<openwrt>-<sequence>. Nothing is assembled
# unless every image and index of a board matches its manifest, and every board
# was built from the same sources (upstream.lock, patches, upstream commit and
# this repository's commit) and signed as the same release, so a release never
# mixes builds; the notes name the lock the builds were made from, which the
# checkout's (or --lock's) must be. --upload then creates the release on GitHub
# (gh release create), tagged on the commit that was built, which must be clean
# and, in CI, still current for the branch it publishes from (GITHUB_REF): its
# head, or a commit the head is past by documentation alone; a run its branch
# has moved past by a change the build reads never publishes (release-integrity
# D1, release-freshness D2). A stable release comes from main alone, and only a
# stable release becomes the latest.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards manifest runs upstream

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: release-publish <signed> <release> [--boards <id>,...] [--lock <file>] [--upload]"
}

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
upload=0
while [ "$#" -gt 0 ]; do
	case "$1" in
		--boards)
			[ "$#" -ge 2 ] || usage
			wanted=$(printf '%s\n' "$2" | tr ',' '\n')
			shift
			;;
		--lock)
			[ "$#" -ge 2 ] || usage
			LOCK_FILE=$2
			shift
			;;
		--upload) upload=1 ;;
		*) usage ;;
	esac
	shift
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
	built=$(jq -r '"\(.board) \(.device)"' "${manifest}")
	[ "${built}" = "${board} ${device}" ] ||
		die "${build} holds the build of ${built}, not of ${board} ${device}"
	manifest_files_check "${manifest}"
	manifest_checksums "${manifest}" '^targets/.*\.gz$|/packages\.adb$' >"${scratch}/expected"
	(cd "${build}" && sha256sum --check --quiet --strict "${scratch}/expected") ||
		die "the images and the package repository of ${board} are not all from the build of its manifest.json"
	boards="${boards:+${boards} }${board}"
done
[ -n "${boards}" ] || die "no signed builds in ${signed}"
for board in ${wanted}; do
	require_board "${board}"
done
held=$(printf '%s\n' "${boards}" | tr ' ' '\n' | LC_ALL=C sort | tr '\n' ' ')
asked=$(printf '%s\n' "${wanted}" | LC_ALL=C sort | tr '\n' ' ')
[ "${held}" = "${asked}" ] ||
	die "the release is of ${asked% }, but ${signed} holds the builds of ${held% }"

# The boards' builds come from the same sources, and were signed as one release.
first=${boards%% *}
for board in ${boards}; do
	for field in upstream_lock_sha256 patches_sha256 openwrt_head commit; do
		ours=$(jq -r ".${field}" "${signed}/${first}/manifest.json")
		theirs=$(jq -r ".${field}" "${signed}/${board}/manifest.json")
		[ "${theirs}" = "${ours}" ] ||
			die "${first} and ${board} were built from different sources: their ${field} differs"
	done
	ours=$(jq -c .release "${signed}/${first}/manifest.json")
	theirs=$(jq -c .release "${signed}/${board}/manifest.json")
	[ "${theirs}" = "${ours}" ] ||
		die "${first} and ${board} were signed as different releases: ${ours} and ${theirs}"
done
release_check "${signed}/${first}/manifest.json"
channel=$(jq -r .release.channel "${signed}/${first}/manifest.json")
sequence=$(jq -r .release.sequence "${signed}/${first}/manifest.json")
case "${channel}" in
	candidate) prerelease=true ;;
	*) prerelease=false ;;
esac

# The notes name the lock the builds were made from.
checkout_lock=$(lock_sha256)
built_lock=$(jq -r .upstream_lock_sha256 "${signed}/${first}/manifest.json")
[ "${checkout_lock}" = "${built_lock}" ] ||
	die "${LOCK_FILE} is not the upstream.lock the builds were made from"
openwrt=$(lock_field openwrt sha)
today=$(date -u +%Y%m%d)
short=$(printf %.7s "${openwrt}")
tag="r${today}-${short}-${sequence}"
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
(cd "${release}" && sha256sum -- *) >"${scratch}/sums"
mv "${scratch}/sums" "${release}/SHA256SUMS"

notes="${scratch}/notes.md"
patches_sha256=$(jq -r .patches_sha256 "${signed}/${first}/manifest.json")
kernel=$(jq -r .kernel_version "${signed}/${first}/manifest.json")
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
(cd "${release}" && find . -maxdepth 1 -type f | sed 's|^\./||' | LC_ALL=C sort) |
	jq -R -n --arg tag "${tag}" --argjson prerelease "${prerelease}" --rawfile notes "${notes}" \
		--arg boards "${boards}" \
		'{tag: $tag, prerelease: $prerelease, notes: $notes, boards: ($boards | split(" ")),
		assets: [inputs]}' >"${scratch}/release.json"
mv "${scratch}/release.json" "${release}/release.json"
info "release ${tag} assembled in ${release}"

[ "${upload}" -eq 1 ] || exit 0
commit=$(jq -r .commit "${signed}/${first}/manifest.json")
case "${commit}" in
	*-dirty) die "the builds are of a commit with changes (${commit}): publish a clean one" ;;
	*) ;;
esac
if [ -n "${GITHUB_REF:-}" ]; then
	branch=${GITHUB_REF#refs/heads/}
	case "${branch}" in
		main) expected=stable ;;
		*) expected=candidate ;;
	esac
	[ "${channel}" = "${expected}" ] ||
		die "${branch} publishes ${expected} releases, and its builds are signed as ${channel}"
	head=$(superseding_head "${GITHUB_REPOSITORY:?}" "${commit}" "${branch}") || exit 1
	[ -z "${head}" ] ||
		die "${branch} has moved from ${commit} to ${head}: the newer run publishes"
fi
set -- "${tag}" --target "${commit}" --title "${tag}" --notes-file "${notes}"
if [ "${prerelease}" = true ]; then
	set -- "$@" --prerelease --latest=false
else
	set -- "$@" --latest
fi
for asset in $(jq -r '.assets[] | select(. != "release.json")' "${release}/release.json"); do
	set -- "$@" "${release}/${asset}"
done
gh release create "$@"
info "published ${tag}"
