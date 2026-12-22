#!/bin/sh
# toolchain-build: build the host tools and the board-neutral toolchain of every language.
# Usage: scripts/toolchain-build.sh [profile]   (default dev)
# The toolchain is the cross toolchain and the Go and Rust host toolchains built
# on it (build-acceleration D2). The script ends with the stages that took the
# most time (build-acceleration D1).
# Every board builds on this one toolchain (board-model D2), so it is built from
# the profile's configuration without a board: its C library and Rust's standard
# library carry no board's -mcpu. What it was built with, the flags, the host
# environment and the hashes of both libraries, goes to its record
# (lib/toolchain.sh), which every board's build checks: written as soon as the
# cross toolchain is built, and again with Rust's library, so a failed Go or Rust
# build leaves the cross toolchain to the next run. What the record no longer
# names is built anew: a library a board's build rebuilt holds that board's
# flags; packages would keep objects of flags the configuration no longer has;
# and the host tools, the toolchains and the host packages link the libraries of
# the host environment they were built in (nixpkgs-2605 D4).
# The tree is left configured without a board; config configures it for one.
# make world skips toolchain/compile only while the toolchain's compile stamp is up
# to date, and toolchain/install does not write it. The packed archive has no
# build_dir/toolchain-*, so without the stamp world would rebuild the whole cross
# toolchain on top of the cached one; the stamp is built here as well. The record
# of what the toolchain is built from, which every make in the tree checks, make
# writes itself (toolchain/Makefile: .ver_check, build-integrity D1).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards cache seeds timing toolchain tree

profile=${1:-dev}

require_linux
tree=$(workdir_tree)
ensure_fhs build "$@"

require_sources "${tree}"
link_tree "${tree}"
write_board_table "${tree}"
wanted="${ORBYT_WORKDIR}/out/seed-toolchain-${profile}.config"
compose_seeds "${tree}" "${profile}" "" "${wanted}"
info "make defconfig (toolchain, ${profile})"
configure_tree "${tree}" "${wanted}"

# clean_rust: remove Rust's host toolchain, its standard library with it.
clean_rust() {
	make -C "${tree}" package/feeds/packages/rust/host/clean >/dev/null
}

# What the record no longer names goes, and what is built on it: the host side;
# or the cross toolchain, and Rust's library with it, whose C parts are compiled
# with the target's flags; or that library alone. A toolchain without a record
# is one whose build failed before it, in an environment nothing names; where
# there is none, for the first or for a new version of its parts, only a Rust
# library built on another may be left.
toolchain=$(makefile_value "${tree}" TOOLCHAIN_DIR)
cflags=$(makefile_value "${tree}" TARGET_CFLAGS)
differs=$(toolchain_differs "${tree}" "${cflags}")
[ "${differs}" != record ] || [ -d "${toolchain}" ] || differs=rust
case "${differs}" in
	record | environment)
		info "the host side is of another environment, or its build left no record: building it anew"
		rm -rf "${toolchain}" "${tree}"/build_dir/toolchain-* "${tree}/build_dir/host" \
			"${tree}/staging_dir/host" "${tree}/build_dir/hostpkg" "${tree}/staging_dir/hostpkg"
		;;
	toolchain)
		info "the toolchain in ${toolchain} is not the one its record names: building it anew"
		rm -rf "${toolchain}" "${tree}"/build_dir/toolchain-*
		clean_rust
		;;
	rust)
		rust_std=$(toolchain_rust_std "${tree}")
		if [ -n "${rust_std}" ]; then
			info "Rust's standard library is not the one the record names: building it anew"
			clean_rust
		fi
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
	# The host toolchains of the other languages the firmware is written in, on the
	# cross toolchain (build-acceleration D2): no board's build compiles them again.
	BUILD_TIME_LOG="${log}" make -C "${tree}" -j"${jobs}" \
		package/feeds/packages/golang/host/compile package/feeds/packages/rust/host/compile || status=$?
fi
compiler_cache_report "${tree}" "${start}"
time_report "${tree}" "${log}"
[ "${status}" -eq 0 ] || die "building the host tools and the toolchains failed"
compiler_cache_trim "${tree}" "${start}"
rust_std=$(toolchain_rust_std "${tree}")
[ -n "${rust_std}" ] || die "no Rust standard library in staging_dir/hostpkg"
write_toolchain_record "${tree}"
info "toolchains built with: ${cflags}"
info "toolchains ready in ${toolchain} and staging_dir/hostpkg"
