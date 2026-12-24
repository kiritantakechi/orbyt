#!/bin/sh
# release-publish: publish on GitHub the release release-assemble assembled (r4s-release-pipeline D3, release-provenance D2).
# Usage: scripts/release-publish.sh <release>
# Creates the release (gh release create) with the assets of <release> as they
# were assembled, the ones the publish job attested (release-provenance D1):
# every asset SHA256SUMS lists, each still matching it, and SHA256SUMS itself;
# a release holding any other asset is not published. Its tag and notes are
# release.json's; what the release is, its manifests say, as they were signed
# (release-chain-hardening D5). It is tagged on the commit that was built, which
# must be clean and, in CI, still current for the branch it publishes from
# (GITHUB_REF): its head, or a commit the head is past by documentation alone; a
# run its branch has moved past by a change the build reads never publishes
# (release-integrity D1, release-freshness D2). A stable release comes from main
# alone, and only a stable release becomes the latest. Publishing again finishes
# what an earlier try began: a draft it left goes, and a release it published
# stays, with nothing left to do (failure-paths D20).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards github runs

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
prerelease=$(jq -r .prerelease "${record}")
jq -j .notes "${record}" >"${scratch}/notes.md"
# Every board's manifest names the same commit and release (release-assemble).
board=$(jq -r '.boards[0]' "${record}")
manifest="${release}/$(board_field "${board}" .device)-manifest.json"
commit=$(jq -r .commit "${manifest}")
channel=$(jq -r .release.channel "${manifest}")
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
	head=$(superseding_head "${repository}" "${commit}" "${branch}") || exit 1
	[ -z "${head}" ] ||
		die "${branch} has moved from ${commit} to ${head}: the newer run publishes"
fi

# gh makes a draft, uploads the assets to it and publishes it last.
gh api "repos/${repository}/releases" --paginate \
	--jq ".[] | select(.tag_name == \"${tag}\") | \"\(.draft) \(.id)\"" >"${scratch}/begun" ||
	die "cannot list the releases of ${repository}"
while read -r draft id; do
	if [ "${draft}" = false ]; then
		info "${tag} is published already"
		exit 0
	fi
	gh api "repos/${repository}/releases/${id}" --method DELETE ||
		die "cannot delete the draft of ${tag}"
	info "deleted the draft an earlier try left of ${tag}"
done <"${scratch}/begun"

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
