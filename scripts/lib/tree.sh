# tree: the build tree: what a step finds in it and links into it, a value its
# makefiles evaluate, its configuration, its outputs, its failed builds' logs and
# its checkout.
# Usage: use tree   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# require_tree <tree>: fail unless there is a build tree there.
require_tree() (
	[ -d "$1" ] || die "no build tree at $1"
)

# require_sources <tree>: fail unless fetch and patch put the sources there.
require_sources() (
	[ -f "$1/feeds.conf" ] || die "no sources in $1; run 'just fetch' and 'just patch' first"
)

# symlink <target> <link>: make <link> point to <target>, leaving a link that
# already does as it is. The kernel's configuration follows its inputs'
# times, a link's own among them (build-acceleration D4).
symlink() (
	current=$(readlink "$2") || current=
	[ "${current}" = "$1" ] || ln -sfn "$1" "$2"
)

# update_file <file>: write standard input to <file>, leaving a file that holds
# it already as it is, modification time included (build-acceleration D4).
update_file() (
	cat >"$1.new"
	if cmp -s "$1.new" "$1"; then
		rm -f "$1.new"
	else
		mv -f "$1.new" "$1"
	fi
)

# link_tree <tree>: put what lives outside the tree where the build reads it
# (r4s-build-foundation D7): the rootfs overlay, the kernel configuration overlay and the
# compiler cache (files/, env/ and .ccache are all gitignored upstream). The
# cache reads its settings from config/ccache.conf.
link_tree() (
	require_tree "$1"
	workdir=${1%/*}
	symlink "${REPO_DIR}/files" "$1/files"
	mkdir -p "$1/env" "$1/tmp" "${workdir}/out"
	symlink "${REPO_DIR}/config/kernel.config" "$1/env/kernel-config"
	# The compiler caches live beside the tree, one per language, linked where
	# rules.mk, the packages feed's Go values and OpenWrt's Rust values look for
	# them (build-acceleration D6).
	cache="${workdir}/compiler-cache"
	[ -L "$1/tmp/go-build" ] || [ ! -e "$1/tmp/go-build" ] ||
		die "$1/tmp/go-build is a directory; move it to ${cache}/go-build"
	mkdir -p "${cache}/ccache" "${cache}/go-build" "${cache}/sccache"
	symlink "${cache}/ccache" "$1/.ccache"
	symlink "${cache}/go-build" "$1/tmp/go-build"
	symlink "${cache}/sccache" "$1/.sccache"
	symlink "${REPO_DIR}/config/ccache.conf" "${cache}/ccache/ccache.conf"
)

# sole_path <what> <path>...: the one path a pattern expanded to, <what> it
# names. Fails, with what it found, when there is none (the shell leaves a
# pattern that matches nothing as it is) or more than one.
sole_path() (
	what=$1
	shift
	[ "$#" -eq 1 ] && [ -e "$1" ] || die "expected one ${what}, found: $*"
	printf '%s\n' "$1"
)

# makefile_value <tree> <variable> [directory]: <variable> as the tree's own
# makefile evaluates it for the tree's configuration, or as the one in its
# <directory> does: a package's, with what include/package.mk adds. Fails when
# the makefile sets none.
makefile_value() (
	directory="$1${3:+/$3}"
	[ -f "${directory}/Makefile" ] || die "no makefile in ${directory}"
	value=$(make -C "${directory}" -s TOPDIR="$1" "val.$2")
	[ -n "${value}" ] || die "the makefile in ${directory} sets no $2"
	printf '%s\n' "${value}"
)

# config_options <file>: the option lines of a configuration or a seed,
# CONFIG_X=... or "# CONFIG_X is not set": what sets anything, without its
# comments and blank lines. Symbols may hold any character but "=" and blanks:
# packages' hold "-", "." and "+".
config_options() (
	grep -E '^(CONFIG_[^=[:space:]]+=|# CONFIG_[^[:space:]]+ is not set$)' "$1"
)

# missing_config_lines <wanted> <actual>: print each option line of <wanted>
# (config_options) that <actual> lacks verbatim.
missing_config_lines() (
	config_options "$1" | while IFS= read -r line; do
		grep -Fxq -- "${line}" "$2" || printf '%s\n' "${line}"
	done
)

# stale_packages <output_dir> <config> <packageinfo>: the apks under the output
# directory of packages the configuration does not build, one path per line
# (stale-packages.awk). OpenWrt removes a package's older apk when it packs it
# again, and leaves the apks of a package it no longer builds: its clean rule
# of a deselected package would remove them, and nothing runs it. An output
# directory no build has made yet holds none.
stale_packages() (
	[ -d "$1" ] || exit 0
	find "$1" -type f -name '*.apk' | LC_ALL=C sort |
		LC_ALL=C awk -f "${REPO_DIR}/scripts/lib/stale-packages.awk" "$2" "$3" -
)

# clear_outputs <tree>: remove from the output directories of the configured
# build what an earlier one left there and this one would not write again, which
# would pass for this build's. The packages the configuration no longer builds
# (stale_packages), as an earlier kernel's kmods, go before make, whose package
# index then lists this build's alone. The images and the files about them in the
# target directory go whole: make writes each of them anew.
clear_outputs() (
	output_dir=$(makefile_value "$1" OUTPUT_DIR)
	bin_dir=$(makefile_value "$1" BIN_DIR)
	stale=$(stale_packages "${output_dir}" "$1/.config" "$1/tmp/.packageinfo") ||
		die "cannot tell the packages the configuration builds"
	if [ -n "${stale}" ]; then
		names=$(printf '%s\n' "${stale}" | sed 's|.*/||')
		info "removing the packages the configuration no longer builds:" "${names}"
		printf '%s\n' "${stale}" | while IFS= read -r apk; do
			rm -- "${apk}"
		done
	fi
	[ ! -d "${bin_dir}" ] || find "${bin_dir}" -maxdepth 1 -type f -delete
)

# failed_builds <logs>: the end of the logs of each build that failed, as
# OpenWrt's error lists in each part of <logs> name them (error.txt, written
# with BUILD_LOG): their last 50 lines, each below its log's name (info). A CI
# job keeps the logs as an artifact, which a session outside GitHub may not
# reach; the job's own log is read wherever the job is.
failed_builds() (
	for errors in "$1"/*/error.txt; do
		[ -f "${errors}" ] || continue
		sed -n 's/^[[:space:]]*ERROR: \([^[:space:]]*\) .*failed to build.*/\1/p' "${errors}"
	done | LC_ALL=C sort -u | while IFS= read -r failed; do
		for log in "$1/${failed}"/*.txt "$1/${failed}"/*/*.txt; do
			case ${log##*/} in
				check-*) continue ;;
				*) ;;
			esac
			[ -f "${log}" ] || continue
			end=$(tail -n 50 "${log}") || exit
			info "the end of ${log#"$1"/}" "${end}"
		done
	done
)

# configure_tree <tree> <seed file>: the tree's .config from the seeds. Fails if
# make defconfig dropped or changed any of their lines (renamed or removed
# options, unmet dependencies). A configuration the same as the one its build
# directories were last configured with keeps that one's time
# (tmp/orbyt-config-<build>, the build being host or the build directories'
# suffix): the kernel's configuration follows .config's time, and every kernel
# module follows the kernel's (build-acceleration D4).
configure_tree() (
	require_tree "$1"
	cp "$2" "$1/.config"
	make -C "$1" defconfig >/dev/null
	missing=$(missing_config_lines "$2" "$1/.config")
	[ -z "${missing}" ] || die "defconfig dropped or changed these seed lines:" "${missing}"
	suffix=$(sed -n 's/^CONFIG_BUILD_SUFFIX="\(.*\)"$/\1/p' "$1/.config")
	last="$1/tmp/orbyt-config-${suffix:-host}"
	if cmp -s "$1/.config" "${last}"; then
		touch -r "${last}" "$1/.config"
	else
		cp -p "$1/.config" "${last}"
	fi
)

# move_tree <repository> <commit>: put the work tree on <commit>, detached. git
# writes only the files whose content differs from the commit the tree was on,
# so every other file keeps its modification time, and make rebuilds only what
# changed (build-acceleration D5). A file whose time changed but not its content
# counts as unchanged too: the index is refreshed first, or checkout would take
# it for a local change and write it again. Untracked files that are not ignored
# go, such as a patch a package would apply, but version.date, which patch.sh
# keeps; ignored build output stays. git reads neither the user's nor the
# system's configuration, whose line ending conversions would change the files
# (release-integrity D8).
move_tree() (
	export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
	git -C "$1" update-index -q --refresh >/dev/null || true
	git -C "$1" -c advice.detachedHead=false checkout -q -f --detach "$2"
	git -C "$1" clean -q -f -d -e /version.date
	head=$(git -C "$1" rev-parse HEAD)
	wanted=$(git -C "$1" rev-parse "$2^{commit}")
	[ "${head}" = "${wanted}" ] || die "$1 is not at $2"
)
