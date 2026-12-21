#!/bin/sh
# upstream-bump: move upstream.lock to the heads of the upstream branches (r4s-release-pipeline D5).
# Usage: scripts/upstream-bump.sh <description> [--lock <file>]
# For each repository of the lock (upstream.lock unless --lock), finds the head of
# its default branch and, when any moved, rewrites the lock (SHA and commit time
# of each) and writes the pull request to <description>: the title, a blank line,
# then the old and new SHAs and the newest 50 commits of each repository, with a
# link to all of them on GitHub. When none moved, the lock stays as it is and
# <description> is not written.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use upstream

SUMMARY=50

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: upstream-bump <description> [--lock <file>]"
}

[ "$#" -ge 1 ] || usage
description=$1
shift
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--lock) LOCK_FILE=$2 ;;
		*) usage ;;
	esac
	shift 2
done
[ -f "${LOCK_FILE}" ] || die "no lock file ${LOCK_FILE}"

scratch_dir orbyt-bump
moved=

for name in $(lock_names); do
	url=$(lock_field "${name}" url)
	old=$(lock_field "${name}" sha)
	epoch=$(lock_field "${name}" epoch)
	head=$(git ls-remote "${url}" HEAD | cut -f1)
	[ -n "${head}" ] || die "cannot read the head of ${url}"
	[ "${head}" != "${old}" ] || continue
	# The commits since the pinned one: a shallow fetch back to its time.
	git init -q --bare "${scratch}/${name}"
	git -C "${scratch}/${name}" fetch -q --shallow-since="$((epoch - 1))" "${url}" "${head}" ||
		die "cannot fetch ${url}"
	new_epoch=$(git -C "${scratch}/${name}" log -1 --format=%ct "${head}")
	awk -v name="${name}" -v sha="${head}" -v epoch="${new_epoch}" '
		$1 == name && !/^[[:space:]]*#/ { sub($3 " " $4, sha " " epoch) }
		{ print }
	' "${LOCK_FILE}" >"${scratch}/lock"
	cat "${scratch}/lock" >"${LOCK_FILE}"
	count=$(git -C "${scratch}/${name}" rev-list --count "${old}..${head}" 2>/dev/null) || count=unknown
	heading="${name}: ${count} commits"
	case "${count}" in
		unknown) ;;
		*) [ "${count}" -le "${SUMMARY}" ] || heading="${heading}, the newest ${SUMMARY}" ;;
	esac
	case "${url}" in
		https://github.com/*) heading="${heading} ([all](${url%.git}/compare/${old}...${head}))" ;;
		*) ;;
	esac
	{
		printf '\n### %s\n\n```\n' "${heading}"
		git -C "${scratch}/${name}" log --oneline --no-decorate "${old}..${head}" 2>/dev/null |
			head -n "${SUMMARY}" || true
		printf '```\n'
	} >"${scratch}/${name}.log"
	printf "| %s | \`%s\` | \`%s\` |\n" "${name}" "${old}" "${head}" >>"${scratch}/table"
	moved="${moved} ${name}"
done

if [ -z "${moved}" ]; then
	info "upstream has not moved; the lock stays"
	exit 0
fi
today=$(date -u +%Y-%m-%d)
{
	printf 'upstream: bump%s (%s)\n\n' "${moved}" "${today}"
	printf 'The weekly bump of upstream.lock. It merges once its candidate passed\n'
	printf 'the upgrade drill (docs/release-flow.md).\n\n'
	printf '| repository | from | to |\n|---|---|---|\n'
	cat "${scratch}/table"
	for name in ${moved}; do
		cat "${scratch}/${name}.log"
	done
} >"${description}"
info "upstream moved:${moved}"
