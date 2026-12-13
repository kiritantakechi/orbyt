#!/bin/sh
# toolchain-pull: take a toolchain's archive from the registry, if main's build published and attested it, as hit=true|false.
# Usage: scripts/toolchain-pull.sh <key> <archive.tar.zst> >>"$GITHUB_OUTPUT"   (GH_TOKEN set)
# The registry is read without a login: the package is public, as the
# repository is. An archive counts only when main's run of the build workflow
# attested it, on a runner of GitHub's (toolchain-registry D2): any other is
# said, left alone, and the toolchain built anew. A registry that cannot be
# reached counts as one without the archive.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use registry

# The workflow whose run on main attests an archive, and that run's ref.
SIGNER=.github/workflows/build.yml
SOURCE_REF=refs/heads/main

[ "$#" -eq 2 ] || die "usage: toolchain-pull <key> <archive.tar.zst>"
key=$1
archive=$2
reference=$(registry_reference "${key}")
repository=$(github_repository)
name=$(registry_archive)

scratch_dir orbyt-toolchain-pull
if ! oras pull --no-tty --output "${scratch}" "${reference}" >&2; then
	info "the registry holds no toolchain ${key}"
	echo hit=false
	exit 0
fi
pulled="${scratch}/${name}"
[ -f "${pulled}" ] || die "${reference} holds no ${name}"
if ! gh attestation verify "${pulled}" --repo "${repository}" \
	--signer-workflow "${repository}/${SIGNER}" \
	--source-ref "${SOURCE_REF}" --deny-self-hosted-runners >&2; then
	# A workflow command on standard error: standard output is the step's outputs.
	printf '::warning::%s\n' "the registry's toolchain ${key} has no attestation of main's build; building it anew" >&2
	echo hit=false
	exit 0
fi
mv "${pulled}" "${archive}"
info "toolchain ${key} from the registry, attested by main's build"
echo hit=true
