#!/bin/sh
# release-publish: publish an assembled release on GitHub.
# Usage: scripts/release-publish.sh <release>
# Publishes <release> via `gh release create` using the exact attested assets
# listed in SHA256SUMS (plus SHA256SUMS itself), refusing the directory if any
# checksum mismatches or extra asset is present. Reads tag, prerelease flag, and
# release notes from release.json and verifies the built commit is clean and
# still current for GITHUB_REF (at branch HEAD or behind solely by non-build
# documentation changes). Stable releases publish from main alone and update the
# `latest` pointer; candidate pre-releases publish from bump/*. Idempotent on
# retry: deletes any leftover draft for the tag and exits 0 if already published.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards github manifest runs

[ "$#" -eq 1 ] || usage
release=$1
record="${release}/release.json"
[ -f "${record}" ] || die "no release assembled in ${release} (no release.json)"

scratch_dir orbyt-publish

# The assets are the ones assembled: each matches SHA256SUMS, which lists them
# all.
(cd "${release}" && sha256sum --check --quiet --strict SHA256SUMS) ||
	die "the assets of ${release} are not as they were assembled: one differs from SHA256SUMS"
sed 's/^[0-9a-f]\{64\} [ *]//' "${release}/SHA256SUMS" | LC_ALL=C sort >"${scratch}/listed"
jq -r '.assets[] | select(. != "release.json" and . != "SHA256SUMS")' "${record}" |
	LC_ALL=C sort >"${scratch}/assets"
differing=$(LC_ALL=C comm -3 "${scratch}/listed" "${scratch}/assets" | tr -d '\t')
[ -z "${differing}" ] || die "the assets of ${release} are not those SHA256SUMS lists:" "${differing}"

repository=$(github_repository)
tag=$(jq -r .tag "${record}")
jq -e '.tag | type == "string" and test("\\Ar[0-9]{8}-[0-9a-f]{7}-[0-9]+\\z")' "${record}" >/dev/null ||
	die "release.json names no valid release tag (${tag})"
prerelease=$(jq -r .prerelease "${record}")
jq -e '.prerelease | type == "boolean"' "${record}" >/dev/null ||
	die "release.json sets no boolean prerelease flag (${prerelease})"
jq -j .notes "${record}" >"${scratch}/notes.md"
# Every board's manifest names the same commit and release (release-assemble).
board=$(jq -r '.boards[0]' "${record}")
manifest="${release}/$(board_field "${board}" .device)-manifest.json"
commit=$(jq -r .commit "${manifest}")
case "${commit}" in
	*-dirty) die "the builds are of a commit with changes (${commit}): publish a clean one" ;;
	*) ;;
esac
jq -e '.commit | type == "string" and test("\\A[0-9a-f]{40}\\z")' "${manifest}" >/dev/null ||
	die "${manifest} names no clean 40-hex commit (${commit})"
release_check "${manifest}"
channel=$(jq -r .release.channel "${manifest}")
sequence=$(jq -r .release.sequence "${manifest}")
case "${channel}:${prerelease}" in
	candidate:true | stable:false) ;;
	*) die "release.json has prerelease=${prerelease} for a ${channel} release" ;;
esac
if [ -n "${GITHUB_REF:-}" ]; then
	branch=${GITHUB_REF#refs/heads/}
	case "${branch}" in
		main) expected=stable ;;
		*) expected=candidate ;;
	esac
	[ "${channel}" = "${expected}" ] ||
		die "${branch} publishes ${expected} releases, and its builds are signed as ${channel}"
	head=$(superseding_head "${repository}" "${commit}" "${branch}") || exit 1
	[ -z "${head}" ] ||
		die "${branch} has moved from ${commit} to ${head}: the newer run publishes"
fi

# gh makes a draft, uploads the assets to it and publishes it last.
gh api "repos/${repository}/releases" --paginate >"${scratch}/pages.json" ||
	die "cannot list the releases of ${repository}"
jq -s 'add // []' "${scratch}/pages.json" >"${scratch}/releases.json" ||
	die "cannot list the releases of ${repository}"
jq -r --arg tag "${tag}" '.[] | select(.tag_name == $tag) | "\(.draft) \(.id)"' \
	"${scratch}/releases.json" >"${scratch}/begun"
while read -r draft id; do
	if [ "${draft}" = false ]; then
		info "${tag} is published already"
		exit 0
	fi
	gh api "repos/${repository}/releases/${id}" --method DELETE ||
		die "cannot delete the draft of ${tag}"
	info "deleted the draft an earlier try left of ${tag}"
done <"${scratch}/begun"
newer_tag=$(jq -r --arg channel "${channel}" --argjson sequence "${sequence}" '
	[
		.[]
		| select(.draft == false)
		| select($channel == "candidate" or (.prerelease // false) == false)
		| .tag_name
		| select(type == "string")
		| capture("\\Ar[0-9]{8}-[0-9a-f]{7}-(?<seq>[0-9]+)\\z") as $m
		| select(($m.seq | tonumber) > $sequence)
	] | first // empty
' "${scratch}/releases.json")
[ -z "${newer_tag}" ] ||
	die "cannot publish ${tag} (sequence ${sequence}): ${newer_tag} is published already"

set -- "${tag}" --repo "${repository}" --target "${commit}" --title "${tag}" --notes-file "${scratch}/notes.md"
if [ "${prerelease}" = true ]; then
	set -- "$@" --prerelease --latest=false
else
	set -- "$@" --latest
fi
for asset in $(jq -r '.assets[] | select(. != "release.json")' "${record}"); do
	set -- "$@" "${release}/${asset}"
done
gh release create "$@"
info "published ${tag}"
