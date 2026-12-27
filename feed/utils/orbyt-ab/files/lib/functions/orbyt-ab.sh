# orbyt-ab: shell A/B slot helpers used exclusively by /lib/upgrade/orbyt-ab.sh,
# whose second stage runs from a RAM root without ucode. All other callers use
# the ucode module `orbyt.ab` (/usr/share/ucode/orbyt/ab.uc). POSIX sh has no
# local variables, so internal variables use the orbyt_ prefix.
# shellcheck shell=sh

# orbyt_ab_slot: print the running slot (a or b) from /proc/cmdline.
orbyt_ab_slot() {
	read -r orbyt_cmdline </proc/cmdline || return 1
	for orbyt_arg in ${orbyt_cmdline}; do
		case "${orbyt_arg}" in
			orbyt.slot=a | orbyt.slot=b)
				printf '%s\n' "${orbyt_arg#orbyt.slot=}"
				return 0
				;;
			*) ;;
		esac
	done
	return 1
}

# orbyt_ab_other <slot>: print the inactive slot.
orbyt_ab_other() {
	case "$1" in
		a) echo b ;;
		*) echo a ;;
	esac
}

# orbyt_ab_partitions <slot>: print the boot and root partition numbers of <slot>.
orbyt_ab_partitions() {
	case "$1" in
		a) echo 1 2 ;;
		*) echo 3 4 ;;
	esac
}

# orbyt_ab_setenv <name> <value> [<name> <value> ...]: write U-Boot variables
# atomically and flush block buffers to disk before returning.
orbyt_ab_setenv() {
	[ "$#" -ge 2 ] && [ "$(($# % 2))" -eq 0 ] || return 1
	printf '%s %s\n' "$@" | fw_setenv -s - && sync
}
