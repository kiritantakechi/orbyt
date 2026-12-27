# seeds: compose OpenWrt build configurations from profile seeds
# (config/profiles) and board descriptions (boards/*.json), and read the
# default LAN address from config/system.seed.
# Usage: use seeds   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use boards

# profile_seeds <profile>: the seeds of a profile (config/profiles), in order.
# Seeds listed after "|" apply only to per-board configurations, never to the
# shared board-neutral toolchain configuration.
profile_seeds() (
	awk -v p="$1" -F: '
		/^[[:space:]]*(#|$)/ { next }
		$1 == p { print $2; found = 1 }
		END { if (!found) exit 1 }
	' "${REPO_DIR}/config/profiles" || die "unknown profile '$1' (see config/profiles)"
)

# build_name <board> <profile>: the name of a board's build directories and
# binaries (CONFIG_BUILD_SUFFIX): the board's, and after it the profile's for a
# profile with board-only seeds, whose objects differ from every other profile's.
build_name() (
	seeds=$(profile_seeds "$2") || exit
	case "${seeds}" in
		*"|"*) printf '%s\n' "$1_$2" ;;
		*) printf '%s\n' "$1" ;;
	esac
)

# merge_seeds <file>...: the lines of the seed files in order, each option only in
# the last line that sets it (CONFIG_X=..., or "# CONFIG_X is not set"), where
# that line stands: a later seed's line replaces an earlier one, and the
# composition holds one line per option. Comments and blank lines stay.
merge_seeds() (
	LC_ALL=C awk -f "${REPO_DIR}/scripts/lib/merge-seeds.awk" "$@"
)

# compose_seeds <tree> <profile> <board> <output>: merge the profile's seed
# files in order (one line per option) and append the board's target device,
# -mcpu tuning, and isolated build/output directories (build_name). When <board>
# is empty, write the board-neutral configuration used by toolchain-build:
# pre-"|" seeds plus every supported board's device without board-specific -mcpu.
compose_seeds() (
	require_tree "$1"
	tree=$1 profile=$2 board=$3 output=$4
	seeds=$(profile_seeds "${profile}") || exit
	if [ -z "${board}" ]; then
		seeds=${seeds%%|*}
	else
		seeds=$(printf '%s\n' "${seeds}" | tr '|' ' ')
	fi
	set --
	for seed in ${seeds}; do
		file="${REPO_DIR}/config/${seed}.seed"
		[ -f "${file}" ] || die "missing seed file config/${seed}.seed"
		set -- "$@" "${file}"
	done
	merged=$(merge_seeds "$@")
	if [ -z "${board}" ]; then
		ids=$(board_ids)
		{
			printf '%s\n' "${merged}"
			cat <<-EOF
				# All supported boards without per-board CPU tuning.
				CONFIG_TARGET_MULTI_PROFILE=y
				# CONFIG_TARGET_ALL_PROFILES is not set
				# CONFIG_TARGET_PER_DEVICE_ROOTFS is not set
			EOF
			for id in ${ids}; do
				device=$(board_field "${id}" .device)
				printf 'CONFIG_TARGET_DEVICE_rockchip_armv8_DEVICE_%s=y\n' "${device}"
			done
		} >"${output}"
		exit 0
	fi
	device=$(board_field "${board}" .device)
	cpu=$(board_field "${board}" .cpu)
	name=$(build_name "${board}" "${profile}") || exit
	extra=$(printf '%s\n' "${merged}" | sed -n 's/^CONFIG_EXTRA_OPTIMIZATION="\(.*\)"$/\1/p')
	{
		printf '%s\n' "${merged}" | grep -v '^CONFIG_EXTRA_OPTIMIZATION='
		cat <<-EOF
			# Target board: boards/${board}.json.
			CONFIG_TARGET_rockchip_armv8_DEVICE_${device}=y
			CONFIG_EXTRA_OPTIMIZATION="${extra:+${extra} }-mcpu=${cpu}"
			CONFIG_BUILD_SUFFIX="${name}"
			CONFIG_BINARY_FOLDER="${tree}/bin/${name}"
		EOF
	} >"${output}"
)

# lan_address: the router's LAN address, as config/system.seed sets it: the
# preinit address, which the LAN takes as its default.
lan_address() (
	address=$(sed -n 's/^CONFIG_TARGET_PREINIT_IP="\([0-9.]*\)"$/\1/p' "${REPO_DIR}/config/system.seed")
	[ -n "${address}" ] || die "config/system.seed sets no CONFIG_TARGET_PREINIT_IP"
	printf '%s\n' "${address}"
)
