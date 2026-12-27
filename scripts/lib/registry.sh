# registry: OCI references for attested host-stage toolchain archives published
# by main's build workflow and restored on Actions cache misses.
# Usage: use registry   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use github

# registry_reference <key>: the archive of the toolchain <key> in GitHub's
# registry, a package of the repository: ghcr.io/<owner>/<name>/toolchain:<key>,
# lower case as the registry names it. ORBYT_REGISTRY names another registry
# host, a local one for a trial.
registry_reference() (
	raw_repository=$(github_repository)
	repository=$(printf '%s\n' "${raw_repository}" | tr '[:upper:]' '[:lower:]')
	printf '%s/%s/toolchain:%s\n' "${ORBYT_REGISTRY:-ghcr.io}" "${repository}" "$1"
)

# registry_archive: the archive's name in the artifact, under which oras pushes
# and pulls it.
registry_archive() (
	printf '%s\n' toolchain-cache.tar.zst
)
