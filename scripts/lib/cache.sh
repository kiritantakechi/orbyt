# cache: compiler caches linked into a build tree (ccache, sccache, and Go's
# build cache), statistics reporting, and cache eviction.
# Usage: use cache   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use tree

# ccache_run <tree> <args>: the ccache that OpenWrt builds (tools/ccache), on the
# cache the tree links to, when the configuration selects it (CONFIG_CCACHE);
# nothing when it does not, and a failure when it does and the tree has not
# built it. OpenWrt prints the cache's statistics after a build itself, but only
# into its silenced output.
ccache_run() (
	require_tree "$1"
	tree=$1
	shift
	grep -qx 'CONFIG_CCACHE=y' "${tree}/.config" || exit 0
	ccache="${tree}/staging_dir/host/bin/ccache"
	[ -x "${ccache}" ] || die "the configuration selects ccache, and the tree has built none (${ccache})"
	CCACHE_DIR="${tree}/.ccache" "${ccache}" "$@"
)

# sccache_run <tree> <args>: the sccache that OpenWrt builds (tools/sccache), with
# the cache the tree links to and the server its Rust builds talk to
# (include/rust-values.mk), when the configuration selects it
# (CONFIG_RUST_SCCACHE); nothing when it does not, and a failure when it does and
# the tree has not built it.
sccache_run() (
	require_tree "$1"
	tree=$1
	shift
	grep -qx 'CONFIG_RUST_SCCACHE=y' "${tree}/.config" || exit 0
	sccache="${tree}/staging_dir/host/bin/sccache"
	[ -x "${sccache}" ] || die "the configuration selects sccache, and the tree has built none (${sccache})"
	SCCACHE_DIR="${tree}/.sccache" SCCACHE_CONF="${tree}/.sccache/config" \
		SCCACHE_SERVER_UDS="${tree}/tmp/sccache.sock" "${sccache}" "$@"
)

# go_cache_entries <tree>: how many entries Go's build cache holds.
go_cache_entries() (
	require_tree "$1"
	cache="$1/tmp/go-build"
	[ -d "${cache}/" ] || {
		echo 0
		exit 0
	}
	find "${cache}/" -type f -name '*-[ad]' | wc -l | tr -d ' '
)

# go_cache_compiled <tree> <start>: how many packages Go compiled since <start>,
# seconds since the epoch, instead of taking them from its build cache. Go keeps
# no statistics, but writes an action entry, its creation time inside, only for
# an action it ran. Those since <start> that hold an output count, but the index
# of a package's sources, which Go writes again for sources unpacked anew.
go_cache_compiled() (
	require_tree "$1"
	cache="$1/tmp/go-build"
	[ -d "${cache}/" ] || {
		echo 0
		exit 0
	}
	find "${cache}/" -type f -name '*-a' -newermt "@$2" \
		-exec awk -v start="$2" '$5 / 1e9 >= start && $4 > 0 { print $3 }' {} + |
		while read -r output; do
			head -c 8 "${cache}/$(printf %.2s "${output}")/${output}-d" 2>/dev/null |
				grep -qx 'go index' || printf '%s\n' "${output}"
		done | wc -l | tr -d ' '
)

# trim_unused <directory> <time>: remove the files of <directory> not modified
# after <time>, seconds since the epoch.
trim_unused() (
	[ -d "$1/" ] || exit 0
	find "$1/" -type f ! -newermt "@$2" -delete
)

# compiler_cache_start <tree>: zero ccache's statistics and start sccache's
# server anew, so that the report counts this build alone; print the time,
# seconds since the epoch, for compiler_cache_report and compiler_cache_trim. The
# server would exit after ten idle minutes, taking its statistics with it, and a
# build may reach its Rust packages long after it starts: this one runs until
# compiler_cache_report stops it.
compiler_cache_start() (
	require_tree "$1"
	# A tree that has not built its tools yet has neither, and its first build's
	# report counts what ccache's cache held before as well.
	if [ -x "$1/staging_dir/host/bin/ccache" ]; then
		ccache_run "$1" --zero-stats >/dev/null
	fi
	if [ -x "$1/staging_dir/host/bin/sccache" ]; then
		export SCCACHE_IDLE_TIMEOUT=0
		# A server that was not running fails to stop, and one that is to start.
		sccache_run "$1" --stop-server >/dev/null 2>&1 || true
		sccache_run "$1" --start-server >/dev/null 2>&1 || true
	fi
	date +%s
)

# compiler_cache_report <tree> <start>: what every compiler cache did in the
# build begun at <start>; then stop sccache's server, which outlives the build
# otherwise.
compiler_cache_report() (
	require_tree "$1"
	if [ -x "$1/staging_dir/host/bin/ccache" ]; then
		ccache_run "$1" --show-stats --verbose
	fi
	if [ -x "$1/staging_dir/host/bin/sccache" ]; then
		sccache_run "$1" --show-stats 2>/dev/null || true
	fi
	compiled=$(go_cache_compiled "$1" "$2")
	entries=$(go_cache_entries "$1")
	info "Go build cache: ${compiled} packages compiled anew, ${entries} entries"
	if [ -x "$1/staging_dir/host/bin/sccache" ]; then
		sccache_run "$1" --stop-server >/dev/null 2>&1 || true
	fi
)

# compiler_cache_trim <tree> <start>: with ORBYT_COMPILER_CACHE_TRIM set, drop from
# every compiler cache what a build begun at <start>, seconds since the epoch, did
# not use. CI sets it, where each stage keeps a cache of its own, and entries of an
# earlier toolchain or kernel configuration would pile up past the caches' quota;
# locally the stages share the caches, which keep everything up to their own
# limits. ccache goes by its record of each entry's last use, Go's cache and
# sccache's by modification time, which both refresh on use: sccache on every
# hit, Go only for an entry more than an hour old, so Go's cache keeps the hour
# before the build as well.
compiler_cache_trim() (
	require_tree "$1"
	[ -n "${ORBYT_COMPILER_CACHE_TRIM:-}" ] || exit 0
	now=$(date +%s)
	ccache_run "$1" --evict-older-than "$((now - $2 + 1))s"
	trim_unused "$1/tmp/go-build" "$(($2 - 3600))"
	trim_unused "$1/.sccache" "$2"
)
