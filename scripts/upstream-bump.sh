#!/bin/sh
# upstream-bump: move upstream.lock to the heads of the upstream branches.
# Usage: scripts/upstream-bump.sh <description> [--lock <file>]
# For each repository in upstream.lock (or --lock <file>), resolves the default
# branch HEAD and, when any moved, updates its SHA and commit timestamp in the
# lockfile and writes the pull request title, comparison table, and up to 50
# recent commits per repository to <description>. Leaves both files untouched
# when no upstream repository moved.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use upstream

SUMMARY=50

[ "$#" -ge 1 ] || usage
case "$1" in
	-* | '') usage ;;
	*) ;;
esac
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
cp "${LOCK_FILE}" "${scratch}/lock"
moved=

names=$(lock_names)
for name in ${names}; do
	url=$(lock_field "${name}" url)
	old=$(lock_field "${name}" sha)
	epoch=$(lock_field "${name}" epoch)
	remote_head=$(git ls-remote "${url}" HEAD) || die "cannot read the head of ${url}"
	head=$(printf '%s\n' "${remote_head}" | cut -f1)
	[ -n "${head}" ] || die "cannot read the head of ${url}"
	[ "${head}" != "${old}" ] || continue
	# Shallow-fetch commits back to the previously pinned timestamp.
	git init -q --bare "${scratch}/${name}"
	git -C "${scratch}/${name}" fetch -q --shallow-since="$((epoch - 1))" "${url}" "${head}" ||
		die "cannot fetch ${url}"
	new_epoch=$(git -C "${scratch}/${name}" log -1 --format=%ct "${head}")
	awk -v name="${name}" -v sha="${head}" -v epoch="${new_epoch}" '
		$1 == name && !/^[[:space:]]*#/ { sub($3 "[[:space:]]+" $4, sha " " epoch) }
		{ print }
	' "${scratch}/lock" >"${scratch}/lock.moved"
	mv "${scratch}/lock.moved" "${scratch}/lock"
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
cat "${scratch}/lock" >"${LOCK_FILE}"
info "upstream moved:${moved}"
