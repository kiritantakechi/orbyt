#!/bin/sh
# pin-audit: report the pins the weekly bump does not move against upstream's (pin-audit D1).
# Usage: scripts/pin-audit.sh [--root <dir>] [--into <file>]
# Prints a Markdown section, a table with a row for each pin that upstream.lock
# does not hold (the weekly bump moves those):
#  - each source a feed package fetches from GitHub (codeload's archives): by a
#    tag, against the repository's newest tag of the same form, a pre-release
#    only for a pin that is one; by a commit, against the head of its default
#    branch;
#  - each package of npm's registry a feed package fetches, against the version
#    npm installs unless told another (failure-paths D20);
#  - the pins that follow another's: doona and bpf-linker, against what honk's
#    .github/ci/pins.env names at honk's pinned tag (docs/supply-chain/honk.md);
#    a source that is a submodule of its package's first, against the commit
#    that source names; each package's pnpm, against the packageManager of the
#    package.json of its first source; and each of OpenWrt's own tools the host
#    takes (nix/openwrt-tools.json), against the revision OpenWrt's package of it
#    fetches at the lock's commit.
# A pin is behind when upstream has a newer one; a follower differs when it is
# not its leader's. GitHub is read over git alone, without a token. An upstream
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
NPM=https://registry.npmjs.org
# The pins that follow honk's, each with the variable of honk's pins.env that
# names its version.
FOLLOWING_HONK="doona=DOONA_VERSION bpf-linker=BPF_LINKER_VERSION"
# The sources that are submodules of their package's first source, each as
# <package>:<variable>=<path>: the variable pins the commit at <path>.
FOLLOWING_SUBMODULES="sing-box-dashboard:THEMES_VERSION=vendor/iterm2-color-schemes"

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
[ -d "${root}/feed" ] || die "no feed in ${root}"
# shellcheck disable=SC2034 # lock_field reads it
LOCK_FILE="${root}/upstream.lock"

scratch_dir orbyt-pins
git init -q --bare "${scratch}/fetched"

# github_sources <makefile>: the package's GitHub sources, one a line: the package,
# the repository, the tag or commit it fetches and the variable that pins it.
github_sources() (
	package=$(basename -- "$(dirname -- "$1")")
	# shellcheck disable=SC2016 # $( is make's, matched as it is written
	sed -n 's|.*codeload\.github\.com/\([^/]*/[^/]*\)/tar\.gz/\(refs/tags/\)\{0,1\}\([^$]*\)\$(\([A-Za-z_]*\)).*|\1 \4 \3|p' "$1" |
		while read -r repository variable lead; do
			pinned=$(sed -n "s/^${variable}:=//p" "$1")
			printf '%s %s %s%s %s\n' "${package}" "${repository}" "${lead}" "${pinned}" "${variable}"
		done
)

# npm_sources <makefile>: the package's sources from npm's registry, one a line:
# the npm package and the version the makefile fetches. pnpm's, whose name takes
# the host's, is not one: it follows the package it builds (pnpm_rows).
npm_sources() (
	sed -n "s|^ *URL:=${NPM}/\([^$]*\)/-/\$|\1|p" "$1" |
		while read -r name; do
			variable=$(sed -n "s|^[A-Z_]*:=${name##*/}-\$(\([A-Z_]*\))\.tgz\$|\1|p" "$1")
			pinned=$(sed -n "s/^${variable}:=//p" "$1")
			printf '%s %s\n' "${name}" "${pinned}"
		done
)

# source_field <package> <column>: the repository (2) or pin (3) of the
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

# pin_ref <pin>: what a pin fetches: a commit as it is, a tag by its ref.
pin_ref() (
	if printf '%s\n' "$1" | grep -Eqx '[0-9a-f]{40}'; then
		printf '%s\n' "$1"
	else
		printf 'refs/tags/%s\n' "$1"
	fi
)

# at <repository> <pin> <git command...>: run git on the commit a tag or commit of
# the repository names, fetched as FETCH_HEAD; nothing when it cannot be read.
at() (
	repository=$1
	ref=$(pin_ref "$2")
	shift 2
	git -C "${scratch}/fetched" fetch -q --depth 1 "${GITHUB}/${repository}.git" "${ref}" 2>/dev/null || exit 0
	git -C "${scratch}/fetched" "$@" 2>/dev/null || true
)

# file_at <repository> <pin> <path>: a file of the repository at the tag or
# commit; nothing when it cannot be read.
file_at() (
	at "$1" "$2" show "FETCH_HEAD:$3"
)

# submodule_at <repository> <pin> <path>: the commit the submodule at <path>
# names at the tag or commit; nothing when it cannot be read.
submodule_at() (
	at "$1" "$2" ls-tree FETCH_HEAD -- "$3" | awk '$2 == "commit" { print $3 }'
)

# dated <repository> <pin>: the date of the commit a tag or commit names.
dated() (
	day=$(at "$1" "$2" log -1 --format=%cs FETCH_HEAD)
	printf '%s\n' "${day:-an unknown day}"
)

# head_of <url>: the commit at the head of the repository's default branch;
# nothing when it cannot be read.
head_of() (
	git ls-remote "$1" HEAD 2>/dev/null | cut -f1
)

# row <pin> <ours> <upstream> <state>: one row of the table.
row() (
	# shellcheck disable=SC2016 # the backquotes are Markdown's
	printf '| %s | `%s` | `%s` | %s |\n' "$@"
)

# compared <pin> <repository> <ours>: the row of a pin against the newest tag,
# or of a commit against the head of the default branch.
compared() (
	ref=$(pin_ref "$3")
	if [ "${ref}" = "$3" ]; then
		head=$(head_of "${GITHUB}/$2.git")
		if [ -z "${head}" ]; then
			row "$1" "$3" - "not read: ${GITHUB}/$2"
		elif [ "${head}" = "$3" ]; then
			row "$1" "$3" "${head}" current
		else
			day=$(dated "$2" "${head}")
			row "$1" "$3" "${head}" "**behind**: committed ${day}"
		fi
		exit 0
	fi
	upstream=$(newest "$2" "$3")
	theirs=$(version "${upstream}")
	ours=$(version "$3")
	if [ -z "${upstream}" ]; then
		row "$1" "$3" - "not read: ${GITHUB}/$2 has no tag of its form"
	elif [ "${theirs}" = "${ours}" ]; then
		row "$1" "$3" "${upstream}" current
	else
		day=$(dated "$2" "${upstream}")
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

# leader <pin> <followers>: what the pin follows, by a list of <pin>=<leader>;
# nothing for a pin that follows none.
leader() (
	for following in $2; do
		[ "${following%%=*}" != "$1" ] || printf '%s\n' "${following#*=}"
	done
)

# source_rows: the rows of the feed's GitHub sources, each against what it
# follows, or its own repository.
source_rows() (
	honk=$(source_field honk 2)
	honk_tag=$(source_field honk 3)
	pins_env=
	[ -z "${honk}" ] || pins_env=$(file_at "${honk}" "${honk_tag}" .github/ci/pins.env)
	while read -r package repository pin variable; do
		label="${package} (${repository})"
		honk_variable=$(leader "${package}" "${FOLLOWING_HONK}")
		submodule=$(leader "${package}:${variable}" "${FOLLOWING_SUBMODULES}")
		if [ -n "${honk_variable}" ]; then
			ours=$(version "${pin}")
			theirs=$(printf '%s\n' "${pins_env}" | sed -n "s/^${honk_variable}=//p")
			followed "${label}" "${ours}" "honk ${honk_tag}'s ${honk_variable}" "${theirs}"
		elif [ -n "${submodule}" ]; then
			source=$(source_field "${package}" 2)
			source_pin=$(source_field "${package}" 3)
			theirs=$(submodule_at "${source}" "${source_pin}" "${submodule}")
			followed "${label}" "${pin}" "${submodule} at ${package}'s ${source_pin}" "${theirs}"
		else
			compared "${label}" "${repository}" "${pin}"
		fi
	done <"${scratch}/sources"
)

# pnpm_rows: the rows of each package's pnpm, against its source's own.
pnpm_rows() (
	for makefile in "${root}"/feed/*/*/Makefile; do
		ours=$(sed -n 's/^PNPM_VERSION:=//p' "${makefile}")
		[ -n "${ours}" ] || continue
		package=$(basename -- "$(dirname -- "${makefile}")")
		source=$(source_field "${package}" 2)
		source_pin=$(source_field "${package}" 3)
		package_json=$(file_at "${source}" "${source_pin}" package.json)
		theirs=$(printf '%s\n' "${package_json}" | sed -n 's/.*"packageManager": *"pnpm@\([^"+]*\).*/\1/p')
		followed "pnpm (${package})" "${ours}" "${package} ${source_pin}'s packageManager" "${theirs}"
	done
)

# npm_rows: the rows of the feed's sources from npm, each against the version
# its "latest" tag names.
npm_rows() (
	for makefile in "${root}"/feed/*/*/Makefile; do
		package=$(basename -- "$(dirname -- "${makefile}")")
		npm_sources "${makefile}" | while read -r name ours; do
			label="${package} (npm ${name})"
			latest=$(curl -fs "${NPM}/${name}/latest" | jq -r .version) || latest=
			if [ -z "${latest}" ]; then
				row "${label}" "${ours}" - "not read: ${NPM}/${name}"
			elif [ "${latest}" = "${ours}" ]; then
				row "${label}" "${ours}" "${latest}" current
			else
				row "${label}" "${ours}" "${latest}" "**behind**"
			fi
		done
	done
)

# tool_rows: the rows of OpenWrt's tools on the host, each against the package
# of it in the OpenWrt the lock pins.
tool_rows() (
	url=$(lock_field openwrt url)
	commit=$(lock_field openwrt sha)
	repository=${url#"${GITHUB}/"}
	at "${repository%.git}" "${commit}" grep '^PKG_SOURCE_VERSION:=' FETCH_HEAD -- package >"${scratch}/revisions"
	jq -r 'to_entries[] | "\(.key) \(.value.directory) \(.value.revision)"' "${root}/nix/openwrt-tools.json" |
		while read -r tool directory ours; do
			theirs=$(sed -n "s|^FETCH_HEAD:${directory}/Makefile:PKG_SOURCE_VERSION:=||p" "${scratch}/revisions")
			followed "${tool} (the host's)" "${ours}" "OpenWrt's ${directory}" "${theirs}"
		done
)

for makefile in "${root}"/feed/*/*/Makefile; do
	[ ! -f "${makefile}" ] || github_sources "${makefile}"
done >"${scratch}/sources"

{
	printf '## Pins outside upstream.lock\n\n'
	# shellcheck disable=SC2016 # the backquotes are Markdown's
	printf 'The pins the weekly bump does not move (`just pin-audit`): behind when upstream has a newer release, or a pinned commit is older than its branch'\''s head; a pin that follows another, when it differs from that one.\n\n'
	printf '| pin | ours | upstream | |\n|---|---|---|---|\n'
	source_rows
	npm_rows
	pnpm_rows
	tool_rows
} >"${scratch}/report"

cat "${scratch}/report"
if [ -n "${into}" ] && [ -s "${into}" ]; then
	{
		printf '\n'
		cat "${scratch}/report"
	} >>"${into}"
fi
