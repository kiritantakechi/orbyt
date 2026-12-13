#!/bin/sh
# pin-audit: report the pins the weekly bump does not move against upstream's (pin-audit D1).
# Usage: scripts/pin-audit.sh [--root <dir>] [--into <file>]
# Prints a Markdown section, a table with a row for each pin that upstream.lock
# does not hold (the weekly bump moves those):
#  - each source a feed package fetches from a GitHub tag (codeload's archives),
#    against the repository's newest tag of the same form, a pre-release only
#    for a pin that is one;
#  - the pins that follow another's (docs/supply-chain/honk.md): doona and
#    bpf-linker, against what honk's .github/ci/pins.env names at honk's pinned
#    tag, and pnpm, against the packageManager of doona's package.json at
#    doona's;
#  - Rust, which the packages patch rust-update-to-<version> moves, against the
#    newest release of rust-lang/rust;
#  - each source upstream.lock marks reviewed, against the head of its branch.
# A pin is behind when upstream has a newer one; a follower differs when it is
# not its leader's. GitHub is read over git alone, without a token. A repository
# that cannot be read is reported as such and fails nothing: the report is read
# by the maintainer, and each pin moves by a pull request of its own. <root> is
# the repository whose pins are read, this one unless named. With --into, the
# report also goes below the text <file> holds, the bump's pull request's, when
# it holds any: none when upstream did not move (pin-audit D2).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use upstream

GITHUB=https://github.com
# The pins that follow honk's, each with the variable of honk's pins.env that
# names its version.
FOLLOWING_HONK="doona=DOONA_VERSION bpf-linker=BPF_LINKER_VERSION"

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: pin-audit [--root <dir>] [--into <file>]"
}

root=${REPO_DIR}
into=
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--root) root=$2 ;;
		--into) into=$2 ;;
		*) usage ;;
	esac
	shift 2
done
LOCK_FILE="${root}/upstream.lock"
[ -f "${LOCK_FILE}" ] || die "no lock file ${LOCK_FILE}"

scratch_dir orbyt-pins
git init -q --bare "${scratch}/fetched"

# The feed's GitHub sources, one a line: the package, the repository and the
# tag it fetches.
for makefile in "${root}"/feed/*/*/Makefile; do
	[ -f "${makefile}" ] || continue
	package=$(basename -- "$(dirname -- "${makefile}")")
	# shellcheck disable=SC2016 # $( is make's, matched as it is written
	sed -n 's|.*codeload\.github\.com/\([^/]*/[^/]*\)/tar\.gz/\(refs/tags/\)\{0,1\}\([^$]*\)\$(\([A-Za-z_]*\)).*|\1 \4 \3|p' \
		"${makefile}" | while read -r repository variable lead; do
		pinned=$(sed -n "s/^${variable}:=//p" "${makefile}")
		printf '%s %s %s%s\n' "${package}" "${repository}" "${lead}" "${pinned}"
	done
done >"${scratch}/sources"

# source_field <package> <column>: the repository (2) or tag (3) of the
# package's first source.
source_field() (
	awk -v package="$1" -v column="$2" '$1 == package { print $column; exit }' "${scratch}/sources"
)

# version <tag>: the version a tag names, without the text before it.
version() (
	printf '%s\n' "$1" | sed 's/^[^0-9]*//'
)

# newest <repository> <tag>: the repository's newest tag of <tag>'s form: the
# same text before the version, and a pre-release (a version with a "-") only
# when <tag> is one. Nothing when the repository cannot be read or has none.
newest() (
	lead=$(printf '%s\n' "$2" | sed 's/[0-9].*//')
	git ls-remote --tags --refs "${GITHUB}/$1.git" 2>/dev/null >"${scratch}/tags" || exit 0
	sed -n "s|.*refs/tags/${lead}\([0-9][0-9.]*\(-[0-9A-Za-z.]*\)\{0,1\}\)\$|\1|p" "${scratch}/tags" >"${scratch}/versions"
	case "$2" in
		*-*) ;;
		*)
			grep -v -- - "${scratch}/versions" >"${scratch}/releases" || true
			mv "${scratch}/releases" "${scratch}/versions"
			;;
	esac
	# sort -V places a ~ before the end of a version, so 0.1.0~rc.1 before
	# 0.1.0: a pre-release before its release.
	found=$(tr - '~' <"${scratch}/versions" | sort -V | tail -n 1 | tr '~' -)
	[ -z "${found}" ] || printf '%s%s\n' "${lead}" "${found}"
)

# file_at <repository> <tag> <path>: a file of the repository at the tag;
# nothing when it cannot be read.
file_at() (
	git -C "${scratch}/fetched" fetch -q --depth 1 "${GITHUB}/$1.git" "refs/tags/$2" 2>/dev/null || exit 0
	git -C "${scratch}/fetched" show "FETCH_HEAD:$3" 2>/dev/null || true
)

# tagged <repository> <tag>: the date of the commit the tag names.
tagged() (
	if git -C "${scratch}/fetched" fetch -q --depth 1 "${GITHUB}/$1.git" "refs/tags/$2" 2>/dev/null; then
		git -C "${scratch}/fetched" log -1 --format=%cs FETCH_HEAD
	else
		echo "an unknown day"
	fi
)

# row <pin> <ours> <upstream> <state>: one row of the table.
row() (
	# shellcheck disable=SC2016 # the backquotes are Markdown's
	printf '| %s | `%s` | `%s` | %s |\n' "$@"
)

# compared <pin> <repository> <ours>: the row of a pin against the newest tag.
compared() (
	upstream=$(newest "$2" "$3")
	theirs=$(version "${upstream}")
	ours=$(version "$3")
	if [ -z "${upstream}" ]; then
		row "$1" "$3" - "not read: ${GITHUB}/$2 has no tag of its form"
	elif [ "${theirs}" = "${ours}" ]; then
		row "$1" "$3" "${upstream}" current
	else
		day=$(tagged "$2" "${upstream}")
		row "$1" "$3" "${upstream}" "**behind**: tagged ${day}"
	fi
)

# followed <pin> <ours> <leader> <theirs>: the row of a pin that follows
# another's; <theirs> is empty when the leader's could not be read.
followed() (
	if [ -z "$4" ]; then
		row "$1" "$2" - "not read: $3"
	elif [ "$4" = "$2" ]; then
		row "$1" "$2" "$4" "current, as $3"
	else
		row "$1" "$2" "$4" "**differs** from $3"
	fi
)

honk=$(source_field honk 2)
honk_tag=$(source_field honk 3)
pins_env=
[ -z "${honk}" ] || pins_env=$(file_at "${honk}" "${honk_tag}" .github/ci/pins.env)

{
	printf '## Pins outside upstream.lock\n\n'
	# shellcheck disable=SC2016 # the backquotes are Markdown's
	printf 'The pins the weekly bump does not move (`just pin-audit`): behind when upstream has a newer tag; a pin that follows another, when it differs from that one.\n\n'
	printf '| pin | ours | upstream | |\n|---|---|---|---|\n'
	while read -r package repository tag; do
		label="${package} (${repository})"
		variable=
		for following in ${FOLLOWING_HONK}; do
			[ "${following%%=*}" != "${package}" ] || variable=${following#*=}
		done
		if [ -n "${variable}" ]; then
			ours=$(version "${tag}")
			theirs=$(printf '%s\n' "${pins_env}" | sed -n "s/^${variable}=//p")
			followed "${label}" "${ours}" "honk ${honk_tag}'s ${variable}" "${theirs}"
		else
			compared "${label}" "${repository}" "${tag}"
		fi
	done <"${scratch}/sources"

	doona=$(source_field doona 2)
	if [ -n "${doona}" ]; then
		doona_tag=$(source_field doona 3)
		ours=$(sed -n 's/^PNPM_VERSION:=//p' "${root}/feed/net/doona/Makefile")
		package_json=$(file_at "${doona}" "${doona_tag}" package.json)
		theirs=$(printf '%s\n' "${package_json}" | sed -n 's/.*"packageManager": *"pnpm@\([^"+]*\).*/\1/p')
		followed pnpm "${ours}" "doona ${doona_tag}'s packageManager" "${theirs}"
	fi

	for patch in "${root}"/patches/packages/*-rust-update-to-*.patch; do
		[ -f "${patch}" ] || continue
		ours=${patch##*-rust-update-to-}
		compared "Rust (packages ${patch##*/packages/})" rust-lang/rust "${ours%.patch}"
	done

	for name in $(lock_names); do
		bump=$(lock_field "${name}" bump)
		[ "${bump}" = reviewed ] || continue
		url=$(lock_field "${name}" url)
		ours=$(lock_field "${name}" sha)
		label="${name} (upstream.lock, reviewed)"
		head=$(git ls-remote "${url}" HEAD 2>/dev/null | cut -f1) || head=
		if [ -z "${head}" ]; then
			row "${label}" "${ours}" - "not read: ${url}"
		elif [ "${head}" = "${ours}" ]; then
			row "${label}" "${ours}" "${head}" current
		else
			row "${label}" "${ours}" "${head}" "**behind**: \`just upstream-bump <file> --source ${name}\` after a review"
		fi
	done
} >"${scratch}/report"

cat "${scratch}/report"
if [ -n "${into}" ] && [ -s "${into}" ]; then
	{
		printf '\n'
		cat "${scratch}/report"
	} >>"${into}"
fi
