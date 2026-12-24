# toolchain: the board-neutral toolchain of a tree (board-model D2): the record of
# what it was built with, which part of it the record no longer names, and the
# stages of a build that built any of it.
# Usage: use toolchain   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use boards tree

# The record, in the toolchain's directory: its cflags, libc and environment.
TOOLCHAIN_RECORD=orbyt-toolchain.json

# toolchain_environment: the host environment the host side is built in, by its
# fingerprint (nix/build-tools.nix: inputsId), which CI's key and the toolchain's
# record name (nixpkgs-2605 D4).
toolchain_environment() (
	[ -n "${ORBYT_BUILD_INPUTS:-}" ] || die "ORBYT_BUILD_INPUTS is not set; run it through 'nix develop'"
	printf '%s\n' "${ORBYT_BUILD_INPUTS##*/}"
)

# toolchain_libc <tree>: the hash of the toolchain's C library, or nothing when
# it has none.
toolchain_libc() (
	toolchain=$(makefile_value "$1" TOOLCHAIN_DIR)
	[ ! -f "${toolchain}/lib/libc.so" ] || sha256 <"${toolchain}/lib/libc.so"
)

# write_toolchain_record <tree>: record what the tree's toolchain was built with,
# by the configuration the tree has now.
write_toolchain_record() (
	toolchain=$(makefile_value "$1" TOOLCHAIN_DIR)
	cflags=$(makefile_value "$1" TARGET_CFLAGS)
	environment=$(toolchain_environment)
	libc=$(toolchain_libc "$1")
	[ -n "${libc}" ] || die "the toolchain in ${toolchain} has no C library"
	jq -n --arg cflags "${cflags}" --arg libc "${libc}" --arg environment "${environment}" \
		'$ARGS.named' >"${toolchain}/${TOOLCHAIN_RECORD}"
)

# toolchain_recorded <tree> <field>: a field of the toolchain's record, or nothing
# when the record lacks it or there is none.
toolchain_recorded() (
	toolchain=$(makefile_value "$1" TOOLCHAIN_DIR)
	record="${toolchain}/${TOOLCHAIN_RECORD}"
	[ ! -f "${record}" ] || jq -r --arg field "$2" '.[$field] // ""' "${record}"
)

# toolchain_differs <tree> [cflags]: the first part of the toolchain that its
# record no longer names, as one word: record (there is none), environment (the
# host side is another environment's) or toolchain (another C library, or flags
# other than <cflags> when given); nothing while the record names the toolchain
# as it is (tooling-hygiene D5).
toolchain_differs() (
	recorded_libc=$(toolchain_recorded "$1" libc)
	recorded_environment=$(toolchain_recorded "$1" environment)
	recorded_cflags=$(toolchain_recorded "$1" cflags)
	environment=$(toolchain_environment)
	libc=$(toolchain_libc "$1")
	if [ -z "${recorded_libc}" ]; then
		echo record
	elif [ "${environment}" != "${recorded_environment}" ]; then
		echo environment
	elif [ "${libc}" != "${recorded_libc}" ] || [ "${2:-${recorded_cflags}}" != "${recorded_cflags}" ]; then
		echo toolchain
	fi
)

# require_toolchain <tree>: fail unless the tree's toolchain is the one every
# board shares: recorded, as its record names it, and built with no board's
# -mcpu (board-model D2). A board's build checks it before it starts and after:
# make would rebuild a library it finds out of date with the board's flags
# (build-acceleration D7).
require_toolchain() (
	differs=$(toolchain_differs "$1")
	cflags=$(toolchain_recorded "$1" cflags)
	case "${differs}" in
		record) problem="the toolchain has no record of its flags" ;;
		environment) problem="the toolchain was built in another host environment" ;;
		toolchain) problem="the toolchain's C library is not the one its record names" ;;
		*)
			problem=
			boards=$(board_ids)
			for board in ${boards}; do
				mcpu="-mcpu=$(board_field "${board}" .cpu)"
				case " ${cflags} " in
					*" ${mcpu} "*) problem="the toolchain was built with ${board}'s ${mcpu}" ;;
					*) ;;
				esac
			done
			;;
	esac
	[ -z "${problem}" ] || die "${problem}; run 'just toolchain-build'"
)

# toolchain_stages <time log>: the stages of a build's time log that built part of
# the toolchain (the host tools, Rust among them, the cross toolchain or Go),
# which only toolchain-build builds (build-acceleration D7), one per line.
toolchain_stages() (
	awk -F '\t' '$2 == "begin" && ($4 ~ /^(tools|toolchain)\// ||
		$4 ~ /^package\/feeds\/packages\/(golang|golang-bootstrap|golang1\.[0-9]+)$/) {
		print $4 " [" $3 "]"
	}' "$1" | LC_ALL=C sort -u
)
