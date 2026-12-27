# toolchain: the shared board-neutral toolchain of a build tree: its build
# record, drift detection against host and compiler inputs, and detection of
# toolchain stages compiled during a board build.
# Usage: use toolchain   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use boards tree

# Filename of the build record stored inside TOOLCHAIN_DIR.
TOOLCHAIN_RECORD=orbyt-toolchain.json

# toolchain_environment: fingerprint of the Nix build environment
# (nix/build-tools.nix: inputsId) recorded in the toolchain cache key and record.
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

# toolchain_differs <tree> [cflags]: print the first mismatched component of
# the toolchain against its record (record, environment, or toolchain), or
# nothing when the toolchain matches its recorded build state.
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

# require_toolchain <tree>: fail unless the tree's toolchain matches its record
# and carries no board-specific -mcpu flag. Checked both before and after each
# board build so an accidental toolchain rebuild never goes unnoticed.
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

# toolchain_stages <time log>: list any host tool, cross-toolchain, or Go host
# stages recorded in <time log>, which only toolchain-build may compile.
toolchain_stages() (
	stages=$(awk -F '\t' '$2 == "begin" && ($4 ~ /^(tools|toolchain)\// ||
		$4 ~ /^package\/feeds\/packages\/(golang|golang-bootstrap|golang1\.[0-9]+)$/) {
		print $4 " [" $3 "]"
	}' "$1")
	[ -z "${stages}" ] || printf '%s\n' "${stages}" | LC_ALL=C sort -u
)
