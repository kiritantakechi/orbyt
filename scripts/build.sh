#!/bin/sh
# build: build a board's configured tree and collect the outputs with a manifest.
# Usage: scripts/build.sh <board> [profile]   (after fetch, patch, toolchain-build and config)
# Collects firmware images alongside the matching package repository into
# $ORBYT_WORKDIR/out/<board>/<profile> (kernel modules require the exact kernel
# vermagic of the same build). Verifies that the shared board-neutral toolchain
# remains untouched before and after building, reports the longest build stages
# from OpenWrt's time log, and audits kernel config, sanitizer symbols, and
# kernel modules before recording manifest.json.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards cache kmods manifest seeds timing toolchain tree upstream warnings

# Refuse non-Linux hosts before argument parsing (build/environment).
require_linux
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
	usage
fi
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

# Per-board build, staging, and output directories (BUILD_SUFFIX, BINARY_FOLDER).
build_dir=$(makefile_value "${tree}" BUILD_DIR)
staging_dir=$(makefile_value "${tree}" STAGING_DIR)
output_dir=$(makefile_value "${tree}" OUTPUT_DIR)
bin_dir=$(makefile_value "${tree}" BIN_DIR)
# Per-package UB-indicative compiler warning records stored beside build_dir.
warnings="${build_dir}/orbyt-warnings"
# Per-build time log named after CONFIG_BUILD_SUFFIX.
log=$(time_log "${tree}" "${name}")
out="${ORBYT_WORKDIR}/out/${board}/${profile}"

# compile: fetch package sources, compile target packages, harvest warnings, and
# report CPU, compiler cache statistics, and stage timings.
compile() (
	jobs=$(build_jobs)
	info "make download"
	make -C "${tree}" -j"${jobs}" download
	start=$(compiler_cache_start "${tree}")
	mkdir -p "${warnings}"
	clear_outputs "${tree}"
	# lscpu reports some ARM cores (Apple silicon) by vendor alone.
	cpu=$(lscpu | awk -F ': *' '
		$1 == "Vendor ID" { vendor = $2 }
		$1 == "Model name" && $2 != "-" { model = $2 }
		END { print (model != "" ? model : vendor) }')
	info "make -j${jobs} (${board}, ${profile}) on ${cpu}"
	status=0
	# LuCI embeds its git branch in package versions; patch.sh detaches HEAD.
	BUILD_TIME_LOG="${log}" PKG_GITBRANCH="LuCI Master" \
		make -C "${tree}" -j"${jobs}" || status=$?
	# Harvest warnings even on failure so incremental reruns retain records.
	warnings_harvest "${tree}/logs" "${warnings}" "${log}"
	compiler_cache_report "${tree}" "${start}"
	time_report "${tree}" "${log}"
	if [ "${status}" -ne 0 ]; then
		failed_builds "${tree}/logs"
		die "build failed; rerun 'make -C ${tree} -j1 V=s' on the failing package for details"
	fi
	compiler_cache_trim "${tree}" "${start}"
)

# check_toolchain: verify the build did not mutate or recompile any part of the
# shared host tools or cross toolchain.
check_toolchain() (
	require_toolchain "${tree}"
	stages=$(toolchain_stages "${log}")
	compiled=$(printf '%s\n' "${stages}" | paste -sd ',' -)
	[ -z "${compiled}" ] ||
		die "the build compiled part of the toolchain, which only 'just toolchain-build' builds: ${compiled}"
)

# check_sanitizer: ensure trap-mode sanitizer builds emit zero undefined
# references to a UBSan runtime library absent from OpenWrt's musl toolchain.
check_sanitizer() (
	grep -q '^CONFIG_TARGET_OPTIMIZATION=".*-fsanitize-trap=' "${tree}/.config" || exit 0
	toolchain=$(makefile_value "${tree}" TOOLCHAIN_DIR)
	cross=$(makefile_value "${tree}" TARGET_CROSS)
	root=$(makefile_value "${tree}" TARGET_DIR)
	nm="${toolchain}/bin/${cross}nm"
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
)

# check_kernel: verify every option in config/kernel.config survived kconfig.
check_kernel() (
	missing=$(missing_config_lines "${REPO_DIR}/config/kernel.config" "${kernel}/.config")
	[ -z "${missing}" ] || die "the kernel configuration lacks these config/kernel.config lines:" "${missing}"
	info "kernel configuration overlay applied"
)

# check_kmods: fail if any built-in image kmod (=y) produced an empty package,
# and strip empty =m kmod packages (such as other-arch modules in ci) from the
# package repository before regenerating the package index.
# shellcheck disable=SC2154 # scratch, which scratch_dir sets
check_kmods() (
	empty=$(empty_kmods "${tree}/.config" "${tree}/tmp/.packageinfo" "${kernel}/.config")
	[ -n "${empty}" ] || exit 0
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
)

# collect: stage images, packages, diffconfig, aggregated UB-indicative
# warnings, kernel/U-Boot configs, and the QEMU U-Boot binary into out/.
collect() (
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
)

# record: write manifest.json capturing board metadata, source provenance,
# effective compiler flags, and sha256 digests of every output artifact.
record() (
	commit=$(source_commit "${REPO_DIR}")
	commit_date=$(source_date "${REPO_DIR}")
	lock=$(lock_sha256)
	patch_files=$(find "${REPO_DIR}/patches" -mindepth 2 -maxdepth 2 -type f -name '*.patch' | LC_ALL=C sort)
	patch_bytes=$(printf '%s\n' "${patch_files}" | xargs cat --)
	patches=$(printf '%s\n' "${patch_bytes}" | sha256)
	openwrt_head=$(git -C "${tree}" rev-parse HEAD)
	kernel_version=$(manifest_fact "${staging_dir}/kernel.version" "kernel version")
	vermagic=$(manifest_fact "${kernel}/.vermagic" vermagic)
	toolchain_cflags=$(toolchain_recorded "${tree}" cflags)
	cflags=$(makefile_value "${tree}" TARGET_CFLAGS)
	target=$(makefile_value "${tree}" BOARD)
	kernel_vars=$(makefile_value "${tree}" KERNEL_MAKE_FLAGS "target/linux/${target}")
	raw_kernel_cflags=$(printf '%s\n' "${kernel_vars}" | manifest_setting KCFLAGS)
	kernel_cflags=$(printf '%s\n' "${raw_kernel_cflags}" | manifest_flags)
	raw_package_cflags=$(makefile_value "${tree}" TARGET_CFLAGS package/utils/ucode)
	package_cflags=$(printf '%s\n' "${raw_package_cflags}" | manifest_flags)
	cargo_vars=$(makefile_value "${tree}" CARGO_PKG_CONFIG_VARS package/feeds/orbyt/honk)
	rust_opt_level=$(printf '%s\n' "${cargo_vars}" | manifest_setting CARGO_PROFILE_RELEASE_OPT_LEVEL)
	raw_rustflags=$(printf '%s\n' "${cargo_vars}" | manifest_setting RUSTFLAGS)
	rustflags=$(printf '%s\n' "${raw_rustflags}" | manifest_flags)
	goarm64=$(makefile_value "${tree}" GO_ARM64 package/feeds/packages/tailscale)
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
)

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
