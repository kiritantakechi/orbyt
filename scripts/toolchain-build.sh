#!/bin/sh
# toolchain-build: build the host tools and the board-neutral toolchain of every language.
# Usage: scripts/toolchain-build.sh [profile]   (default dev)
# Builds OpenWrt's host tools (including Rust), the shared board-neutral cross
# toolchain (compiled without per-board -mcpu flags), and Go's host toolchain,
# ending with a stage timing report. Records the target CFLAGS, host Nix build
# environment fingerprint, and libc digest in TOOLCHAIN_DIR immediately after
# the cross toolchain completes; rebuilds stale host or cross-toolchain outputs
# cleanly whenever the recorded environment or flags change. Also generates the
# cross toolchain's .toolchain_compile stamp so downstream board builds never
# recompile the cached toolchain when build_dir/toolchain-* is omitted.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards cache seeds timing toolchain tree

require_linux
[ "$#" -le 1 ] || usage
profile=${1:-dev}
tree=$(workdir_tree)
ensure_fhs build "$@"

require_sources "${tree}"
link_tree "${tree}"
write_board_table "${tree}"
wanted="${ORBYT_WORKDIR}/out/seed-toolchain-${profile}.config"
compose_seeds "${tree}" "${profile}" "" "${wanted}"
info "make defconfig (toolchain, ${profile})"
configure_tree "${tree}" "${wanted}"

# Rebuild host tools and/or the cross toolchain if the build record is missing
# or no longer matches the current Nix environment, libc, or target CFLAGS.
toolchain=$(makefile_value "${tree}" TOOLCHAIN_DIR)
cflags=$(makefile_value "${tree}" TARGET_CFLAGS)
differs=$(toolchain_differs "${tree}" "${cflags}")
[ "${differs}" != record ] || [ -d "${toolchain}" ] || differs=
case "${differs}" in
	record | environment)
		info "the host side is of another environment, or its build left no record: building it anew"
		rm -rf "${toolchain}" "${tree}"/build_dir/toolchain-* "${tree}/build_dir/host" \
			"${tree}/staging_dir/host" "${tree}/build_dir/hostpkg" "${tree}/staging_dir/hostpkg"
		;;
	toolchain)
		info "the toolchain in ${toolchain} is not the one its record names: building it anew"
		rm -rf "${toolchain}" "${tree}"/build_dir/toolchain-*
		;;
	*) ;;
esac

jobs=$(build_jobs)
log=$(time_log "${tree}" host)
start=$(compiler_cache_start "${tree}")
status=0
BUILD_TIME_LOG="${log}" make -C "${tree}" -j"${jobs}" tools/install toolchain/install || status=$?
if [ "${status}" -eq 0 ]; then
	# toolchain/Makefile: $(call stampfile,toolchain,compile) in $(TOOLCHAIN_DIR).
	make -C "${tree}" "${toolchain}/stamp/.toolchain_compile"
	write_toolchain_record "${tree}"
	# Precompile Go's host toolchain once so board jobs reuse it directly.
	BUILD_TIME_LOG="${log}" make -C "${tree}" -j"${jobs}" \
		package/feeds/packages/golang/host/compile || status=$?
fi
compiler_cache_report "${tree}" "${start}"
time_report "${tree}" "${log}"
if [ "${status}" -ne 0 ]; then
	failed_builds "${tree}/logs"
	die "building the host tools and the toolchains failed"
fi
compiler_cache_trim "${tree}" "${start}"
info "toolchains built with: ${cflags}"
info "toolchains ready in ${toolchain}, staging_dir/host and staging_dir/hostpkg"
