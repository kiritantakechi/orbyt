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

# symlink <target> <link>: point <link> at <target>, leaving an already-matching
# symlink untouched so kernel config dependency timestamps stay stable.
symlink() (
	current=$(readlink "$2") || current=
	[ "${current}" = "$1" ] || ln -sfn "$1" "$2"
)

# update_file <file>: write standard input to <file>, preserving the existing
# file and its mtime when content is unchanged.
update_file() (
	cat >"$1.new"
	if cmp -s "$1.new" "$1"; then
		rm -f "$1.new"
	else
		mv -f "$1.new" "$1"
	fi
)

# link_tree <tree>: link repository overlays and compiler caches into <tree>:
# the rootfs overlay (files/), kernel configuration overlay (env/kernel-config),
# and per-language compiler caches beside the tree.
link_tree() (
	require_tree "$1"
	workdir=${1%/*}
	symlink "${REPO_DIR}/files" "$1/files"
	mkdir -p "$1/env" "$1/tmp" "${workdir}/out"
	symlink "${REPO_DIR}/config/kernel.config" "$1/env/kernel-config"
	# Link external compiler caches where OpenWrt's rules.mk, Go values, and
	# Rust values expect them.
	cache="${workdir}/compiler-cache"
	[ -L "$1/tmp/go-build" ] || [ ! -e "$1/tmp/go-build" ] ||
		die "$1/tmp/go-build is a directory; move it to ${cache}/go-build"
	mkdir -p "${cache}/ccache" "${cache}/go-build" "${cache}/sccache"
	symlink "${cache}/ccache" "$1/.ccache"
	symlink "${cache}/go-build" "$1/tmp/go-build"
	symlink "${cache}/sccache" "$1/.sccache"
	symlink "${REPO_DIR}/config/ccache.conf" "${cache}/ccache/ccache.conf"
)

# sole_path <what> <path>...: print the sole existing path matched by a glob,
# failing when zero or multiple paths match.
sole_path() (
	what=$1
	shift
	if [ "$#" -ne 1 ] || [ ! -e "$1" ]; then
		die "expected one ${what}, found: $*"
	fi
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
	[ -f "$1" ] || die "no config file $1"
	[ -f "$2" ] || die "no config file $2"
	wanted=$(config_options "$1") || [ "$?" -eq 1 ] || die "cannot read config options from $1"
	[ -n "${wanted}" ] || exit 0
	printf '%s\n' "${wanted}" | while IFS= read -r line; do
		grep -Fxq -- "${line}" "$2" || printf '%s\n' "${line}"
	done
)

# stale_packages <output_dir> <config> <packageinfo>: list apks under
# <output_dir> belonging to packages deselected in <config> (stale-packages.awk).
stale_packages() (
	[ -d "$1" ] || exit 0
	apks=$(find "$1" -type f -name '*.apk')
	[ -n "${apks}" ] || exit 0
	printf '%s\n' "${apks}" | LC_ALL=C sort |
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

# configure_tree <tree> <seed file>: expand <seed file> into <tree>/.config via
# make defconfig, failing if any seed line was dropped or altered. Preserves
# .config's previous mtime when identical to tmp/orbyt-config-<build> so
# unchanged kernel and module builds are not needlessly triggered.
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

# move_tree <repository> <commit>: detach <repository>'s work tree at <commit>,
# refreshing the index first so unchanged files retain their modification times.
# Removes untracked non-ignored files except /version.date while ignoring user
# and system git configurations (such as CRLF conversions).
move_tree() (
	export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
	git -C "$1" update-index -q --refresh >/dev/null || true
	git -C "$1" -c advice.detachedHead=false checkout -q -f --detach "$2"
	git -C "$1" clean -q -f -d -e /version.date
	head=$(git -C "$1" rev-parse HEAD)
	wanted=$(git -C "$1" rev-parse "$2^{commit}")
	[ "${head}" = "${wanted}" ] || die "$1 is not at $2"
)
