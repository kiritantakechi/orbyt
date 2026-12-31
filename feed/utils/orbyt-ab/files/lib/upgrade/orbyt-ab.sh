# A/B sysupgrade implementation invoked by target platform.sh. Writes only the
# inactive slot, clears the start of its F2FS overlay region, copies the
# configuration backup onto the target boot partition, and marks the target slot
# for trial boot once every write has completed and synced. Its second stage runs
# from a RAM root without ucode, whose module `orbyt.ab` everything else uses.
# POSIX sh has no local variables, so internal variables use the orbyt_ prefix.
# shellcheck shell=sh

# Include U-Boot environment tools in sysupgrade's stage-2 RAM root.
RAMFS_COPY_BIN="${RAMFS_COPY_BIN:-} /usr/sbin/fw_printenv /usr/sbin/fw_setenv"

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

# orbyt_ab_members <image>: list non-directory archive members sorted in C locale.
orbyt_ab_members() {
	get_image "$1" | tar -tf - 2>/dev/null | grep -v '/$' | LC_ALL=C sort
}

# orbyt_ab_dir <image>: print the single top-level directory (sysupgrade-<board>)
# when the archive contains exactly CONTROL, kernel, and root beneath it.
orbyt_ab_dir() {
	orbyt_listed=$(orbyt_ab_members "$1")
	orbyt_dir=${orbyt_listed%%/*}
	[ -n "${orbyt_dir}" ] &&
		[ "${orbyt_listed}" = "$(printf '%s/CONTROL\n%s/kernel\n%s/root' "${orbyt_dir}" "${orbyt_dir}" "${orbyt_dir}")" ] &&
		printf '%s\n' "${orbyt_dir}"
}

# orbyt_ab_member <image> <dir> <name>: stream one member of an upgrade archive.
orbyt_ab_member() {
	get_image "$1" | tar -xOf - "$2/$3"
}

# orbyt_ab_write <image> <dir> <name> <device>: write an archive member to
# <device> and fsync, failing if either extraction or dd fails.
orbyt_ab_write() {
	(
		# shellcheck disable=SC3040 # POSIX.1-2024; supported by busybox ash
		set -o pipefail
		orbyt_ab_member "$1" "$2" "$3" | dd of="$4" bs=1M conv=fsync
	)
}

# orbyt_ab_put_config <boot device>: copy the configuration archive onto the
# target slot's boot partition for preinit (79_move_config) to restore.
orbyt_ab_put_config() {
	mkdir -p /mnt || return 1
	mount -o rw,noatime "/dev/$1" /mnt || return 1
	# shellcheck disable=SC2154 # set by sysupgrade
	cp -af "${UPGRADE_BACKUP}" "/mnt/${BACKUP_FILE}" && sync
	orbyt_copied=$?
	umount /mnt || return 1
	return "${orbyt_copied}"
}

# orbyt_ab_erofs_size <device>: read the byte size of the EROFS image at the
# start of <device> (blocks at superblock offset 36 shifted by blkszbits at
# offset 12), verifying EROFS magic 0xE0F5E1E2 (3774210530) and valid block-size
# exponent bounds (9..16).
orbyt_ab_erofs_size() {
	orbyt_magic=$(dd if="$1" bs=4 skip=256 count=1 2>/dev/null | hexdump -v -e '1/4 "%u"')
	[ "${orbyt_magic}" = 3774210530 ] || return 1
	orbyt_bits=$(dd if="$1" bs=1 skip=1036 count=1 2>/dev/null | hexdump -v -e '1/1 "%u"')
	orbyt_blocks=$(dd if="$1" bs=4 skip=265 count=1 2>/dev/null | hexdump -v -e '1/4 "%u"')
	case "${orbyt_bits}:${orbyt_blocks}" in
		*[!0-9:]* | *: | :*) return 1 ;;
		*) ;;
	esac
	[ "${orbyt_bits}" -ge 9 ] && [ "${orbyt_bits}" -le 16 ] || return 1
	orbyt_size=$((orbyt_blocks << orbyt_bits))
	[ "${orbyt_size}" -gt 0 ] || return 1
	printf '%s\n' "${orbyt_size}"
}

# orbyt_ab_check_image <image>: validate signature (returning exit code 74 so
# sysupgrade -F refuses unsigned images when REQUIRE_IMAGE_SIGNATURE is set),
# single-slot archive structure, active A/B boot state, accessible U-Boot
# environment, and confirmed (non-trial) running slot.
orbyt_ab_check_image() {
	if ! fwtool_check_signature "$1"; then
		echo "The image carries no valid signature of a key this system trusts"
		return 74
	fi
	if ! orbyt_ab_dir "$1" >/dev/null; then
		orbyt_listed=$(orbyt_ab_members "$1" | tr '\n' ' ') || orbyt_listed=
		echo "Not a single-slot upgrade image (members: ${orbyt_listed:-none})"
		return 1
	fi
	if ! orbyt_ab_slot >/dev/null; then
		echo "Not running from an A/B slot; flash the factory image instead"
		return 1
	fi
	if ! fw_printenv >/dev/null 2>&1; then
		echo "The bootloader names no U-Boot environment; flash the factory image instead"
		return 1
	fi
	# Refuse upgrades while the running slot is on trial so the rollback slot
	# cannot be overwritten. U-Boot treats any boot_slot other than 'b' as 'a'.
	orbyt_running=$(orbyt_ab_slot)
	orbyt_trial=$(fw_printenv -n upgrade_available 2>/dev/null) || orbyt_trial=0
	orbyt_boot_slot=$(fw_printenv -n boot_slot 2>/dev/null) || orbyt_boot_slot=
	[ "${orbyt_boot_slot}" = b ] || orbyt_boot_slot=a
	if [ "${orbyt_trial}" = 1 ] && [ "${orbyt_boot_slot}" = "${orbyt_running}" ]; then
		echo "Slot ${orbyt_running} is on trial: the other slot is the one a rollback returns to until the health check confirms ${orbyt_running}"
		return 1
	fi
}

# orbyt_ab_do_upgrade <image>: flash the inactive slot, zero the start of its
# overlay area, stage UPGRADE_BACKUP on its boot partition, and switch boot_slot
# to the newly written slot in trial mode.
orbyt_ab_do_upgrade() {
	orbyt_dir=$(orbyt_ab_dir "$1") || {
		echo "Not a single-slot upgrade image"
		return 1
	}
	orbyt_running=$(orbyt_ab_slot) || {
		echo "Not running from an A/B slot"
		return 1
	}
	orbyt_target=$(orbyt_ab_other "${orbyt_running}")
	orbyt_partitions=$(orbyt_ab_partitions "${orbyt_target}")
	read -r orbyt_boot_part orbyt_root_part <<EOF
${orbyt_partitions}
EOF
	orbyt_boot_dev='' orbyt_root_dev=''
	if ! export_bootdevice ||
		! export_partdevice orbyt_boot_dev "${orbyt_boot_part}" ||
		! export_partdevice orbyt_root_dev "${orbyt_root_part}"; then
		echo "Unable to find the partitions of slot ${orbyt_target}"
		return 1
	fi

	# Pin the running slot as confirmed before writing in case U-Boot booted via
	# same-cycle fallback from a broken slot still named in boot_slot.
	if ! orbyt_ab_setenv boot_slot "${orbyt_running}" upgrade_available 0 bootcount 0; then
		echo "Making slot ${orbyt_running} the boot slot failed; slot ${orbyt_target} is not written"
		return 1
	fi

	v "Writing slot ${orbyt_target} to /dev/${orbyt_boot_dev} and /dev/${orbyt_root_dev}..."
	if ! orbyt_ab_write "$1" "${orbyt_dir}" kernel "/dev/${orbyt_boot_dev}" ||
		! orbyt_ab_write "$1" "${orbyt_dir}" root "/dev/${orbyt_root_dev}"; then
		echo "Writing slot ${orbyt_target} failed; slot ${orbyt_running} stays"
		return 1
	fi

	# fstools places the F2FS overlay at the first 64 KiB boundary past EROFS.
	if ! orbyt_size=$(orbyt_ab_erofs_size "/dev/${orbyt_root_dev}"); then
		echo "Slot ${orbyt_target} does not start with the EROFS image written to it; slot ${orbyt_running} stays"
		return 1
	fi
	orbyt_overlay=$(((orbyt_size + 65535) / 65536))
	if ! dd if=/dev/zero of="/dev/${orbyt_root_dev}" bs=64k seek="${orbyt_overlay}" count=16 conv=fsync; then
		echo "Clearing the overlay of slot ${orbyt_target} failed; slot ${orbyt_running} stays"
		return 1
	fi

	if [ -n "${UPGRADE_BACKUP:-}" ] && ! orbyt_ab_put_config "${orbyt_boot_dev}"; then
		echo "Copying the configuration to slot ${orbyt_target} failed; slot ${orbyt_running} stays"
		return 1
	fi

	orbyt_ab_setenv boot_slot "${orbyt_target}" upgrade_available 1 bootcount 0
}
