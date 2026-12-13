# registry: where the host stage's toolchain archives are kept in the container
# registry: main's build publishes each key it built there, attested, and every
# run takes it from there when its cache lost it (toolchain-registry D1, D2).
# Usage: use registry   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use github

# registry_reference <key>: the archive of the toolchain <key> in GitHub's
# registry, a package of the repository: ghcr.io/<owner>/<name>/toolchain:<key>,
# lower case as the registry names it. ORBYT_REGISTRY names another registry
# host, a local one for a trial.
registry_reference() (
	repository=$(github_repository | tr '[:upper:]' '[:lower:]')
	printf '%s/%s/toolchain:%s\n' "${ORBYT_REGISTRY:-ghcr.io}" "${repository}" "$1"
)

# registry_archive: the archive's name in the artifact, under which oras pushes
# and pulls it.
registry_archive() (
	printf '%s\n' toolchain-cache.tar.zst
)
