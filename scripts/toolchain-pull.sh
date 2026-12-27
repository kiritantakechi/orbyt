#!/bin/sh
# toolchain-pull: take a toolchain's archive from the registry, if main's build published and attested it, as hit=true|false.
# Usage: scripts/toolchain-pull.sh <key> <archive.tar.zst> >>"$GITHUB_OUTPUT"   (GH_TOKEN set)
# Pulls anonymously from the public container registry and accepts an archive
# only when verified against a GitHub build provenance attestation signed by
# main's build.yml workflow on a GitHub-hosted runner. Unreachable registries or
# unverified archives report hit=false so the caller builds the toolchain anew.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use registry

# The workflow whose run on main attests an archive, and that run's ref.
SIGNER=.github/workflows/build.yml
SOURCE_REF=refs/heads/main

[ "$#" -eq 2 ] || usage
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
