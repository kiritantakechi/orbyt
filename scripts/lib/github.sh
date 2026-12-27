# github: resolve the GitHub owner/repository targeted by release and CI scripts.
# Usage: use github   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# github_repository [clone]: print owner/name from GITHUB_REPOSITORY, or from
# the first github.com remote of <clone> (defaulting to REPO_DIR).
github_repository() (
	if [ -n "${GITHUB_REPOSITORY:-}" ]; then
		printf '%s\n' "${GITHUB_REPOSITORY}"
		exit 0
	fi
	clone=${1:-${REPO_DIR}}
	remotes=$(git -C "${clone}" remote)
	for remote in ${remotes}; do
		url=$(git -C "${clone}" remote get-url "${remote}")
		case "${url}" in
			https://github.com/* | git@github.com:* | ssh://git@github.com/*)
				repository=${url#*github.com[:/]}
				printf '%s\n' "${repository%.git}"
				exit 0
				;;
			*) ;;
		esac
	done
	die "no remote of ${clone} is on github.com: set GITHUB_REPOSITORY to owner/name"
)
