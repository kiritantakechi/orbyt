#!/bin/sh
# toolchain-key: print the cache key of a profile's toolchain as key=<value>.
# Usage: scripts/toolchain-key.sh [profile] >>"$GITHUB_OUTPUT"   (default dev)
# Hashes every input affecting the cached host tools and board-neutral cross,
# Rust, and Go toolchains for <profile>.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use seeds toolchain tree

[ "$#" -le 1 ] || usage
profile=${1:-dev}

require_linux
tree=$(workdir_tree)
ensure_fhs build "$@"

require_sources "${tree}"

arch=$(uname -m)
# Generic kernel definitions and headers feed into the toolchain's kernel headers.
trees=$(git -C "${tree}" rev-parse HEAD:tools HEAD:toolchain HEAD:target/linux/generic)
golang=$(git -C "${tree}/feeds/packages" rev-parse HEAD:lang/golang)
# Top-level build rules, include/*.mk (including Rust pins), and build scripts.
build_files=$(git -C "${tree}" rev-parse HEAD:rules.mk HEAD:include HEAD:scripts)
# Effective board-neutral configuration options (ignoring seed comments).
scratch_dir orbyt-toolchain-key
configuration="${scratch}/configuration"
compose_seeds "${tree}" "${profile}" "" "${configuration}"
options=$(config_options "${configuration}")
seed=$(printf '%s\n' "${options}" | sha256)
# Target and subtarget Makefiles (architecture, baseline CPU, kernel version).
target=$(sed -n 's/^CONFIG_TARGET_\([a-z0-9]*\)=y$/\1/p' "${configuration}")
subtarget=$(sed -n "s/^CONFIG_TARGET_${target}_\\([a-z0-9]*\\)=y\$/\\1/p" "${configuration}")
definition=$(git -C "${tree}" rev-parse \
	"HEAD:target/linux/${target}/Makefile" "HEAD:target/linux/${target}/${subtarget}/target.mk") ||
	die "the configuration selects no target and subtarget of ${tree}: '${target}' '${subtarget}'"
# Host Nix build environment fingerprint (nix/build-tools.nix: inputsId).
environment=$(toolchain_environment)
# Scripts and transitive shell library modules that build and pack the archive.
set -- "${REPO_DIR}/scripts/toolchain-build.sh" "${REPO_DIR}/scripts/toolchain-pack.sh"
modules=$(loaded_modules "$@")
# shellcheck disable=SC2086 # modules is a newline-separated list of plain paths
recipe=$(cat "$@" ${modules} | sha256)

digest=$(printf '%s\n' "${arch}" "${trees}" "${golang}" "${build_files}" "${seed}" "${definition}" "${environment}" "${recipe}" | sha256)
printf 'key=toolchain-%s\n' "${digest}"
