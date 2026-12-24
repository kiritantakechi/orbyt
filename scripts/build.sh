#!/bin/sh
# build: build a board's configured tree and collect the outputs with a manifest.
# Usage: scripts/build.sh <board> [profile]   (after fetch, patch, toolchain-build and config)
# Images and the package repository of one run belong together: kmods only load
# on the kernel of the same build (vermagic), so they are collected side by side,
# in $ORBYT_WORKDIR/out/<board>/<profile>. The toolchain must be the board-neutral
# one (board-model D2), and the build must leave it alone. The build says which
# stages took the most time, from OpenWrt's build time log (build-acceleration
# D1), which stays in the tree's logs/; the images are checked, before they are
# collected, for what a build that succeeds may still have lost.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards cache kmods manifest seeds timing toolchain tree upstream warnings

# A non-Linux host first, its usage included (build/environment).
require_linux
[ "$#" -ge 1 ] || usage
board=$1
profile=${2:-dev}
tree=$(workdir_tree)
ensure_fhs build "$@"

device=$(board_field "${board}" .device)
variant=$(board_field "${board}" .uboot.variant)
name=$(build_name "${board}" "${profile}")
grep -qsx "CONFIG_BUILD_SUFFIX=\"${name}\"" "${tree}/.config" ||
	die "the tree is not configured for ${board} (${profile}); run 'just config ${board} ${profile}' first"
require_toolchain "${tree}"

# The board's own build, staging and output directories (BUILD_SUFFIX,
# BINARY_FOLDER), the last holding the packages of this configuration alone.
build_dir=$(makefile_value "${tree}" BUILD_DIR)
staging_dir=$(makefile_value "${tree}" STAGING_DIR)
output_dir=$(makefile_value "${tree}" OUTPUT_DIR)
bin_dir=$(makefile_value "${tree}" BIN_DIR)
# The UB-indicative warnings of each package's last build (toolchain-o3 D4), kept
# with the board's build directories, which live as long as what they record.
warnings="${build_dir}/orbyt-warnings"
# The time log is named after the build directories, as each build keeps its own.
log=$(time_log "${tree}" "${name}")
out="${ORBYT_WORKDIR}/out/${board}/${profile}"

# compile: download and build what the configuration selects, and say how: on
# which CPU, as build times depend on it and CI's runners differ, what the
# compiler caches did, and where the time went. The caches' statistics carry
# earlier builds, so they start anew.
compile() {
	jobs=$(build_jobs)
	info "make download"
	make -C "${tree}" -j"${jobs}" download
	start=$(compiler_cache_start "${tree}")
	mkdir -p "${warnings}"
	clear_outputs "${tree}"
	# lscpu names some cores (Apple's) only by their vendor.
	cpu=$(lscpu | awk -F ': *' '
		$1 == "Vendor ID" { vendor = $2 }
		$1 == "Model name" && $2 != "-" { model = $2 }
		END { print (model != "" ? model : vendor) }')
	info "make -j${jobs} (${board}, ${profile}) on ${cpu}"
	status=0
	# LuCI names the branch it was built from in its version, and patch.sh leaves
	# its feed on a commit of no branch: the one that commit is pinned from.
	BUILD_TIME_LOG="${log}" PKG_GITBRANCH="LuCI Master" \
		make -C "${tree}" -j"${jobs}" || status=$?
	# Also after a failure: the next build's time log names only what it compiles.
	warnings_harvest "${tree}/logs" "${warnings}" "${log}"
	compiler_cache_report "${tree}" "${start}"
	time_report "${tree}" "${log}"
	if [ "${status}" -ne 0 ]; then
		failed_builds "${tree}/logs"
		die "build failed; rerun 'make -C ${tree} -j1 V=s' on the failing package for details"
	fi
	compiler_cache_trim "${tree}" "${start}"
}

# check_toolchain: the build left the shared toolchain alone (build-acceleration
# D7): it is as recorded, and no stage of the build was one of its own.
check_toolchain() {
	require_toolchain "${tree}"
	compiled=$(toolchain_stages "${log}" | paste -sd ',' -)
	[ -z "${compiled}" ] ||
		die "the build compiled part of the toolchain, which only 'just toolchain-build' builds: ${compiled}"
}

# check_sanitizer: a sanitizer in trap mode needs no runtime, and OpenWrt's musl
# toolchain has none: no file of the root filesystem may call into one
# (toolchain-o3 D5).
check_sanitizer() {
	grep -q '^CONFIG_TARGET_OPTIMIZATION=".*-fsanitize-trap=' "${tree}/.config" || return 0
	toolchain=$(makefile_value "${tree}" TOOLCHAIN_DIR)
	cross=$(makefile_value "${tree}" TARGET_CROSS)
	root=$(makefile_value "${tree}" TARGET_DIR)
	nm="${toolchain}/bin/${cross}nm"
	# An nm that cannot run would find no call in any file.
	"${nm}" --version >/dev/null 2>&1 || die "cannot run ${nm}"
	calls=$(find "${root}" -type f -exec sh -c '
		nm=$1
		shift
		for file; do
			"${nm}" -D --undefined-only "${file}" 2>/dev/null | grep -q " __ubsan_" &&
				printf "%s\n" "${file}"
		done
		exit 0' sh "${nm}" {} +)
	[ -z "${calls}" ] || die "these files call into a UBSan runtime the toolchain lacks:" "${calls}"
	info "no file calls into a UBSan runtime"
}

# check_kernel: the kernel configuration overlay reached the kernel unchanged: a
# line that kconfig dropped (an unmet dependency, a renamed symbol) would silently
# lose a feature.
check_kernel() {
	missing=$(missing_config_lines "${REPO_DIR}/config/kernel.config" "${kernel}/.config")
	[ -z "${missing}" ] || die "the kernel configuration lacks these config/kernel.config lines:" "${missing}"
	info "kernel configuration overlay applied"
}

# check_kmods: OpenWrt packs a kernel module of which the kernel has nothing, as
# after its symbol was renamed, as an empty package (failure-paths D20). The image
# would silently lack such a module. The repository, for which the ci profile
# selects every module, other architectures' among them, goes without: it holds
# the packages of the configuration without them, under an index of its own.
check_kmods() {
	empty=$(empty_kmods "${tree}/.config" "${tree}/tmp/.packageinfo" "${kernel}/.config")
	[ -n "${empty}" ] || return 0
	names=$(printf '%s\n' "${empty}" | sed -n 's/^CONFIG_PACKAGE_\(.*\)=y$/\1/p')
	[ -z "${names}" ] || die "the kernel has nothing of these kernel modules of the image:" "${names}"
	scratch_dir orbyt-build
	printf '%s\n' "${empty}" | grep -Fvx -f - "${tree}/.config" >"${scratch}/config"
	stale_packages "${output_dir}" "${scratch}/config" "${tree}/tmp/.packageinfo" >"${scratch}/empty"
	while IFS= read -r apk; do
		rm -- "${apk}"
	done <"${scratch}/empty"
	make -C "${tree}" package/index checksum
	names=$(sed 's|.*/||' "${scratch}/empty")
	info "left out of the repository, as the kernel has nothing of them:" "${names}"
}

# collect: the images and the package repository; the UB-indicative warnings of
# the image's packages (warnings.json), for the system tests' register check
# (quality/undefined-behavior); the configurations of what only the board's SoC
# runs, for the tests that check it statically, and the emulator's U-Boot
# (r4s-ab-rollback D7).
collect() {
	rm -rf "${out}"
	mkdir -p "${out}/targets" "${out}/packages"
	cp -a "${bin_dir}/." "${out}/targets/"
	cp -a "${output_dir}/packages/." "${out}/packages/"
	cp "${ORBYT_WORKDIR}/out/${board}/diffconfig-${profile}" "${out}/diffconfig"

	installed=$(sole_path "manifest of ${device}" "${bin_dir}/"*"-${device}.manifest")
	found=$(image_warnings "${installed}" "${tree}/tmp/.packageinfo" "${warnings}")
	printf '%s' "${found}" | jq -R -n '[inputs | split("\t")
		| {package: .[0], option: .[1], file: .[2], function: .[3], line: (.[4] | tonumber)}]' \
		>"${out}/warnings.json"
	count=$(jq 'length' "${out}/warnings.json")
	info "${count} UB-indicative warnings in the image's packages"

	board_uboot=$(sole_path "build of u-boot-${variant}" "${build_dir}/u-boot-${variant}"/u-boot-*)
	qemu_uboot=$(sole_path "build of u-boot-orbyt-qemu" "${build_dir}/u-boot-orbyt-qemu"/u-boot-*)
	cp "${kernel}/.config" "${out}/kernel.config"
	cp "${board_uboot}/.config" "${out}/u-boot.config"
	cp "${qemu_uboot}/.config" "${out}/u-boot-qemu.config"
	cp "${staging_dir}/image/orbyt-qemu-u-boot.bin" "${out}/u-boot-qemu.bin"
}

# record: manifest.json: which board (and its OpenWrt device) was built, in which
# build directories (the build's name), from what and with which flags, and the
# hash of every file the build hands on: what signing checks and passes on
# (release-integrity D2).
record() {
	# This repository's commit, -dirty when the checkout differs from it in any
	# file (source_commit), and its day, which a release's tag names.
	commit=$(source_commit "${REPO_DIR}")
	commit_date=$(source_date "${REPO_DIR}")
	lock=$(lock_sha256)
	patches=$(cat "${REPO_DIR}"/patches/*/*.patch | sha256)
	openwrt_head=$(git -C "${tree}" rev-parse HEAD)
	kernel_version=$(manifest_fact "${staging_dir}/kernel.version" "kernel version")
	vermagic=$(manifest_fact "${kernel}/.vermagic" vermagic)
	toolchain_cflags=$(toolchain_recorded "${tree}" cflags)
	cflags=$(makefile_value "${tree}" TARGET_CFLAGS)
	# The flags the kernel build adds (KCFLAGS of include/kernel.mk), as the
	# target's makefile evaluates them.
	target=$(makefile_value "${tree}" BOARD)
	kernel_vars=$(makefile_value "${tree}" KERNEL_MAKE_FLAGS "target/linux/${target}")
	kernel_cflags=$(printf '%s\n' "${kernel_vars}" | manifest_setting KCFLAGS | manifest_flags)
	# The flags as a package's own build evaluates them (package-tuning D5): a C
	# package's, with what include/package.mk adds; a Rust package's release
	# opt-level and RUSTFLAGS, as it hands them to cargo; a Go package's GOARM64.
	package_cflags=$(makefile_value "${tree}" TARGET_CFLAGS package/utils/ucode | manifest_flags)
	cargo_vars=$(makefile_value "${tree}" CARGO_PKG_CONFIG_VARS package/feeds/orbyt/honk)
	rust_opt_level=$(printf '%s\n' "${cargo_vars}" | manifest_setting CARGO_PROFILE_RELEASE_OPT_LEVEL)
	rustflags=$(printf '%s\n' "${cargo_vars}" | manifest_setting RUSTFLAGS | manifest_flags)
	goarm64=$(makefile_value "${tree}" GO_ARM64 package/feeds/packages/tailscale)
	# The version of the toolchain's fortify headers, which decides what
	# _FORTIFY_SOURCE checks (hardening-baseline D3).
	fortify_headers=$(makefile_value "${tree}" PKG_VERSION toolchain/fortify-headers)
	jq -n \
		--arg board "${board}" \
		--arg device "${device}" \
		--arg run "${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}" \
		--arg profile "${profile}" \
		--arg build "${name}" \
		--arg cflags "${cflags}" \
		--arg kernel_cflags "${kernel_cflags}" \
		--arg toolchain_cflags "${toolchain_cflags}" \
		--arg package_cflags "${package_cflags}" \
		--arg rust_opt_level "${rust_opt_level}" \
		--arg rustflags "${rustflags}" \
		--arg goarm64 "${goarm64}" \
		--arg fortify_headers "${fortify_headers}" \
		--arg upstream_lock_sha256 "${lock}" \
		--arg patches_sha256 "${patches}" \
		--arg commit "${commit}" \
		--arg commit_date "${commit_date}" \
		--arg openwrt_head "${openwrt_head}" \
		--arg kernel_version "${kernel_version}" \
		--arg vermagic "${vermagic}" \
		'$ARGS.named' | manifest_write "${out}"
}

compile
check_toolchain
check_sanitizer
kernel=$(sole_path "kernel build directory (clean the old one)" \
	"${build_dir}"/linux-rockchip_armv8/linux-[0-9]*)
check_kernel
check_kmods
collect
record
info "outputs in ${out}"
