#!/bin/sh
# build: build a board's configured tree and collect the outputs with a manifest.
# Usage: scripts/build.sh <board> [profile]   (after fetch, patch, toolchain-build and config)
# With ORBYT_COMPILER_CACHE_TRIM set, every compiler cache keeps only what the build
# used.
# It ends with the stages that took the most time, from OpenWrt's build time log
# (build-acceleration D1), which stays in the tree's logs/.
# Images and the package repository of one run belong together: kmods only load
# on the kernel of the same build (vermagic), so they are collected side by side,
# in $ORBYT_WORKDIR/out/<board>/<profile>. The toolchain must be the board-neutral
# one (board-model D2): recorded by toolchain-build, with no board's -mcpu, and
# left alone by the build.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards cache manifest seeds timing toolchain tree upstream warnings

board=${1:-}
profile=${2:-dev}

# A non-Linux host first, its usage included (build/environment).
require_linux
tree=$(workdir_tree)
ensure_fhs build "$@"

[ -n "${board}" ] || die "usage: build <board> [profile]"
device=$(board_field "${board}" .device)
[ -f "${tree}/.config" ] || die "no .config; run 'just config ${board} ${profile}' first"
name=$(build_name "${board}" "${profile}")
grep -qx "CONFIG_BUILD_SUFFIX=\"${name}\"" "${tree}/.config" ||
	die "the tree is not configured for ${board} (${profile}); run 'just config ${board} ${profile}' first"

toolchain_dir=$(make -C "${tree}" -s val.TOOLCHAIN_DIR)
record="${toolchain_dir}/orbyt-toolchain.json"
[ -f "${record}" ] || die "the toolchain has no record of its flags; run 'just toolchain-build'"
toolchain_cflags=$(jq -r .cflags "${record}")
ids=$(board_ids)
for other in ${ids}; do
	mcpu="-mcpu=$(board_field "${other}" .cpu)"
	case " ${toolchain_cflags} " in
		*" ${mcpu} "*) die "the toolchain was built with ${other}'s ${mcpu}; run 'just toolchain-build'" ;;
		*) ;;
	esac
done
differs=$(toolchain_record_differs "${tree}" "${toolchain_dir}")
case "${differs}" in
	environment) die "the toolchain was built in another host environment; run 'just toolchain-build'" ;;
	toolchain) die "the toolchain's C library is not the one its record names; run 'just toolchain-build'" ;;
	rust) die "Rust's standard library is not the one the toolchain's record names; run 'just toolchain-build'" ;;
	*) ;;
esac
# What the board's build must leave as it found it.
libc=$(toolchain_libc "${toolchain_dir}")
rust_std=$(toolchain_rust_std "${tree}")

jobs=$(build_jobs)
# Build times depend on the CPU, which differs between CI runners. lscpu names some
# cores (Apple's) only by their vendor.
cpu=$(lscpu | awk -F ': *' '
	$1 == "Vendor ID" { vendor = $2 }
	$1 == "Model name" && $2 != "-" { model = $2 }
	END { print (model != "" ? model : vendor) }')
info "make download"
make -C "${tree}" -j"${jobs}" download
# Statistics of this build alone: the caches carry them from earlier builds.
start=$(compiler_cache_start "${tree}")
# The UB-indicative warnings of each package's last build (toolchain-o3 D4), kept
# with the board's build directories, which live as long as what they record.
build_dir=$(make -C "${tree}" -s val.BUILD_DIR)
warnings="${build_dir}/orbyt-warnings"
mkdir -p "${warnings}"
# The board's own output directory (BINARY_FOLDER) holds the packages of this
# configuration alone. OpenWrt replaces a package's older apk when it packs it
# again, and leaves those of packages it no longer builds, as a kernel update's
# older kmods that the configuration no longer selects: they go before make,
# whose package index then lists this build's packages.
output_dir=$(make -C "${tree}" -s val.OUTPUT_DIR)
stale=$(stale_packages "${output_dir}" "${tree}/.config" "${tree}/tmp/.packageinfo") ||
	die "cannot tell the packages the configuration builds"
if [ -n "${stale}" ]; then
	names=$(printf '%s\n' "${stale}" | sed 's|.*/||')
	info "removing the packages the configuration no longer builds:" "${names}"
	printf '%s\n' "${stale}" | while IFS= read -r apk; do
		rm -- "${apk}"
	done
fi
# The images and the files about them in the board's target directory are this
# build's alone: make writes each of them again, and leaves those it no longer
# writes (an image of an earlier name, an output the configuration no longer asks
# for), which the outputs below would take, hash and sign as this build's. Its
# packages are the stale check's above.
bin_dir=$(make -C "${tree}" -s val.BIN_DIR)
if [ -d "${bin_dir}" ]; then
	find "${bin_dir}" -maxdepth 1 -type f -delete
fi
info "make -j${jobs} (${board}, ${profile}) on ${cpu}"
# The time log is named after the build directories, as each build keeps its own.
log=$(time_log "${tree}" "${name}")
status=0
BUILD_TIME_LOG="${log}" make -C "${tree}" -j"${jobs}" || status=$?
# Also after a failure: the next build's time log names only what it compiles.
warnings_harvest "${tree}/logs" "${warnings}" "${log}"
compiler_cache_report "${tree}" "${start}"
time_report "${tree}" "${log}"
if [ "${status}" -ne 0 ]; then
	failed_builds "${tree}/logs"
	die "build failed; rerun 'make -C ${tree} -j1 V=s' on the failing package for details"
fi
# ORBYT_COMPILER_CACHE_TRIM (CI, where each board's cache is its own): drop what this
# build did not use. Entries of an earlier toolchain or kernel configuration would
# otherwise pile up past the cache quota. Locally the boards share the caches,
# which keep everything up to their own limits.
if [ -n "${ORBYT_COMPILER_CACHE_TRIM:-}" ]; then
	compiler_cache_trim "${tree}" "${start}"
fi
# The board's build left the shared toolchain alone (build-acceleration D7).
libc_after=$(toolchain_libc "${toolchain_dir}")
[ "${libc_after}" = "${libc}" ] ||
	die "the build rebuilt the toolchain's C library with ${board}'s flags; run 'just toolchain-build' and build again"
rust_std_after=$(toolchain_rust_std "${tree}")
[ "${rust_std_after}" = "${rust_std}" ] ||
	die "the build rebuilt Rust's standard library with ${board}'s flags; run 'just toolchain-build' and build again"
compiled=$(toolchain_stages "${log}" | paste -sd ',' -)
[ -z "${compiled}" ] ||
	die "the build compiled part of the toolchain, which only 'just toolchain-build' builds: ${compiled}"

# A sanitizer in trap mode needs no runtime, and OpenWrt's musl toolchain has
# none: no file of the root filesystem may call into one (toolchain-o3 D5).
if grep -q '^CONFIG_TARGET_OPTIMIZATION=".*-fsanitize-trap=' "${tree}/.config"; then
	nm="${toolchain_dir}/bin/$(make -C "${tree}" -s val.TARGET_CROSS)nm"
	# An nm that cannot run would find no call in any file.
	"${nm}" --version >/dev/null 2>&1 || die "cannot run ${nm}"
	root=$(make -C "${tree}" -s val.TARGET_DIR)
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
fi

# The kernel configuration overlay must reach the kernel unchanged: a line that
# kconfig dropped (unmet dependency, renamed symbol) would silently lose a feature.
kernel=$(sole_path "kernel build directory (clean the old one)" \
	"${build_dir}"/linux-rockchip_armv8/linux-[0-9]*)
missing=$(missing_config_lines "${REPO_DIR}/config/kernel.config" "${kernel}/.config")
[ -z "${missing}" ] || die "the kernel configuration lacks these config/kernel.config lines:" "${missing}"
info "kernel configuration overlay applied"

# The images in the board's output directory, and its build and staging
# directories (BUILD_SUFFIX).
staging_dir=$(make -C "${tree}" -s val.STAGING_DIR)
out="${ORBYT_WORKDIR}/out/${board}/${profile}"
rm -rf "${out}"
mkdir -p "${out}/targets" "${out}/packages"
cp -a "${bin_dir}/." "${out}/targets/"
cp -a "${output_dir}/packages/." "${out}/packages/"
cp "${ORBYT_WORKDIR}/out/${board}/diffconfig-${profile}" "${out}/diffconfig"

# warnings.json: the UB-indicative warnings of the packages in the board's image,
# for the system tests' register check (quality/undefined-behavior).
manifest=$(sole_path "manifest of ${device}" "${bin_dir}/"*"-${device}.manifest")
found=$(image_warnings "${manifest}" "${tree}/tmp/.packageinfo" "${warnings}")
printf '%s' "${found}" | jq -R -n '[inputs | split("\t")
		| {package: .[0], option: .[1], file: .[2], function: .[3], line: (.[4] | tonumber)}]' \
	>"${out}/warnings.json"
count=$(jq 'length' "${out}/warnings.json")
info "${count} UB-indicative warnings in the image's packages"

# The configuration of what only the board's SoC runs, for the tests that check it
# statically, and the emulator's U-Boot (r4s-ab-rollback D7).
variant=$(board_field "${board}" .uboot.variant)
board_uboot=$(sole_path "build of u-boot-${variant}" "${build_dir}/u-boot-${variant}"/u-boot-*)
qemu_uboot=$(sole_path "build of u-boot-orbyt-qemu" "${build_dir}/u-boot-orbyt-qemu"/u-boot-*)
cp "${kernel}/.config" "${out}/kernel.config"
cp "${board_uboot}/.config" "${out}/u-boot.config"
cp "${qemu_uboot}/.config" "${out}/u-boot-qemu.config"
cp "${staging_dir}/image/orbyt-qemu-u-boot.bin" "${out}/u-boot-qemu.bin"

# manifest.json: which board (and its OpenWrt device) was built, in which build
# directories (the build's name), from what and with which flags, and the hash
# of every file the build hands on: what signing checks and passes on
# (release-integrity D2). What it was built from includes this repository's
# commit, -dirty when the checkout differs from it in any file (source_commit).
run="${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}"
lock=$(lock_sha256)
commit=$(source_commit "${REPO_DIR}")
patches=$(cat "${REPO_DIR}"/patches/*/*.patch | sha256sum)
openwrt_head=$(git -C "${tree}" rev-parse HEAD)
kernel_version=$(manifest_fact "${staging_dir}/kernel.version" "kernel version")
vermagic=$(manifest_fact "${kernel}/.vermagic" vermagic)
cflags=$(make -C "${tree}" -s val.TARGET_CFLAGS)
# The flags the kernel build adds (KCFLAGS of include/kernel.mk), as the target's
# makefile evaluates them.
target=$(make -C "${tree}" -s val.BOARD)
kernel_cflags=$(makefile_value "${tree}" "target/linux/${target}" KERNEL_MAKE_FLAGS |
	sed -n 's/^KCFLAGS="\([^"]*\)".*/\1/p' | manifest_flags)
[ -n "${kernel_cflags}" ] || die "found no KCFLAGS in target/linux/${target}'s KERNEL_MAKE_FLAGS"
# The flags as a package's own build evaluates them (package-tuning D5): a C
# package's, with what include/package.mk adds; a Rust package's release
# opt-level and RUSTFLAGS, as it hands them to cargo; a Go package's GOARM64.
package_cflags=$(makefile_value "${tree}" package/utils/ucode TARGET_CFLAGS | manifest_flags)
[ -n "${package_cflags}" ] || die "found no TARGET_CFLAGS in ucode's makefile"
cargo_vars=$(makefile_value "${tree}" package/feeds/orbyt/honk CARGO_PKG_CONFIG_VARS)
rust_opt_level=$(printf '%s\n' "${cargo_vars}" | sed -n 's/.*CARGO_PROFILE_RELEASE_OPT_LEVEL=\([^ ]*\).*/\1/p')
[ -n "${rust_opt_level}" ] || die "found no CARGO_PROFILE_RELEASE_OPT_LEVEL in honk's CARGO_PKG_CONFIG_VARS"
rustflags=$(printf '%s\n' "${cargo_vars}" | sed -n 's/.* RUSTFLAGS="\([^"]*\)".*/\1/p' | manifest_flags)
[ -n "${rustflags}" ] || die "found no RUSTFLAGS in honk's CARGO_PKG_CONFIG_VARS"
goarm64=$(makefile_value "${tree}" package/feeds/packages/tailscale GO_ARM64)
[ -n "${goarm64}" ] || die "found no GO_ARM64 in tailscale's makefile"
# The version of the toolchain's fortify headers, which decides what
# _FORTIFY_SOURCE checks (hardening-baseline D3).
fortify_headers=$(makefile_value "${tree}" toolchain/fortify-headers PKG_VERSION)
[ -n "${fortify_headers}" ] || die "found no PKG_VERSION in fortify-headers' makefile"
jq -n \
	--arg board "${board}" \
	--arg device "${device}" \
	--arg run "${run}" \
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
	--arg patches_sha256 "${patches%% *}" \
	--arg commit "${commit}" \
	--arg openwrt_head "${openwrt_head}" \
	--arg kernel_version "${kernel_version}" \
	--arg vermagic "${vermagic}" \
	'$ARGS.named' | manifest_write "${out}"
info "outputs in ${out}"
