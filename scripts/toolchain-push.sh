#!/bin/sh
# toolchain-push: publish a toolchain's archive in the registry under its key; main's run alone, after attesting it.
# Usage: scripts/toolchain-push.sh <key> <archive.tar.zst>   (GH_TOKEN and GITHUB_ACTOR set)
# The source annotation links the package to the repository, whose visibility
# it takes: public, so that every run reads it without a login
# (toolchain-registry D1).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use registry

# The artifact's type, and its one layer's, the archive's.
ARTIFACT_TYPE=application/vnd.orbyt.toolchain.v1
LAYER_TYPE=application/vnd.orbyt.toolchain.archive.v1.tar+zstd

[ "$#" -eq 2 ] || die "usage: toolchain-push <key> <archive.tar.zst>"
key=$1
archive=$2
[ -f "${archive}" ] || die "archive not found: ${archive}"
[ -n "${GH_TOKEN:-}" ] && [ -n "${GITHUB_ACTOR:-}" ] || die "GH_TOKEN and GITHUB_ACTOR must be set"
reference=$(registry_reference "${key}")
repository=$(github_repository)
name=$(registry_archive)
archive=$(realpath -- "${archive}")

scratch_dir orbyt-toolchain-push
# oras names the layer by the path it is given: the archive's name in the artifact.
ln -s "${archive}" "${scratch}/${name}"
printf '%s\n' "${GH_TOKEN}" |
	oras login --registry-config "${scratch}/auth.json" --username "${GITHUB_ACTOR}" --password-stdin "${reference%%/*}" >&2
cd "${scratch}"
oras push --no-tty --registry-config "${scratch}/auth.json" \
	--artifact-type "${ARTIFACT_TYPE}" \
	--annotation "org.opencontainers.image.source=https://github.com/${repository}" \
	"${reference}" "${name}:${LAYER_TYPE}" >&2
info "toolchain ${key} published as ${reference}"
