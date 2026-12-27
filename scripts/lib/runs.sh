# runs: evaluate build.yml path filters and check whether newer branch commits
# supersede a workflow run.
# Usage: use runs   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# build_paths: build.yml's paths, one list for pushes and pull requests, one a
# line in their order.
build_paths() (
	yq -r '.on.push.paths[]' "${REPO_DIR}/.github/workflows/build.yml"
)

# build_reads <path>: return 0 if modifying <path> triggers build.yml, 1
# otherwise. Evaluates build_paths in order where the last matching pattern
# wins and a leading ! negates. Supports **, <dir>/**, **/<name>, and literal
# paths; unrecognized wildcard forms warn and return 0 conservatively.
build_reads() (
	paths=$(build_paths) || exit 1
	printf '%s\n' "${paths}" | {
		reads=0
		while IFS= read -r pattern; do
			verdict=1
			case "${pattern}" in
				'!'*)
					verdict=0
					pattern=${pattern#!}
					;;
				*) ;;
			esac
			matched=0
			case "${pattern}" in
				'**') matched=1 ;;
				'**/'*)
					name=${pattern#'**/'}
					# shellcheck disable=SC2254 # the name is a pattern
					case "$1" in
						${name} | */${name}) matched=1 ;;
						*) ;;
					esac
					;;
				*'/**')
					case "$1" in
						"${pattern%'/**'}"/*) matched=1 ;;
						*) ;;
					esac
					;;
				*'*'* | *'?'* | *'['*)
					printf 'build_reads: a pattern of a form it does not read: %s\n' "${pattern}" >&2
					reads=1
					break
					;;
				*) [ "$1" != "${pattern}" ] || matched=1 ;;
			esac
			[ "${matched}" -eq 0 ] || reads=${verdict}
		done
		[ "${reads}" -eq 1 ]
	}
)

# superseding_head <repository> <commit> <branch>: print the head of <branch>
# when it supersedes a run of <commit>, or nothing when <commit> remains current
# (either at HEAD or behind HEAD solely by files ignored by build.yml, checking
# both current and previous filenames on renames). Comparisons reaching GitHub's
# 300-file cap conservatively count as superseding.
superseding_head() (
	head=$(gh api "repos/$1/git/ref/heads/$3" --jq .object.sha) ||
		die "cannot read the head of $3"
	[ "${head}" != "$2" ] || exit 0
	build_paths >/dev/null || die "cannot read build.yml paths"
	compared=$(gh api "repos/$1/compare/$2...${head}" \
		--jq '.status, (.files | length), (.files[] | .filename, (.previous_filename // empty))') ||
		die "cannot compare $2 with the head of $3, ${head}"
	if printf '%s\n' "${compared}" | {
		read -r status && read -r count || exit 1
		[ "${status}" = ahead ] && [ "${count}" -lt 300 ] || exit 1
		while IFS= read -r file; do
			! build_reads "${file}" || exit 1
		done
	}; then
		exit 0
	fi
	printf '%s\n' "${head}"
)
