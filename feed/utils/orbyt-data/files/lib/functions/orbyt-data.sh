# USB data disk constants and predicates: btrfs mounted by UUID at
# /mnt/data with fixed top-level subvolumes. Services storing data there start
# only while /mnt/data is mounted; while unmounted, /mnt sits on a small tmpfs
# (/lib/preinit/86_orbyt_data_mountpoint).
# shellcheck shell=sh disable=SC2034 # sourced by data-disk consumers

ORBYT_DATA=/mnt/data
ORBYT_DATA_LABEL=orbytdata
ORBYT_DATA_SUBVOLUMES="containers downloads shares logs"
# Enforce nosuid and nodev on user-writable and removable storage.
ORBYT_DATA_OPTIONS=nosuid,nodev,compress=zstd:3,noatime,space_cache=v2
ORBYT_DATA_MOUNT=" ${ORBYT_DATA} btrfs "

# orbyt_data_mounted: check whether a btrfs data disk is mounted at /mnt/data.
orbyt_data_mounted() {
	grep -q "${ORBYT_DATA_MOUNT}" /proc/mounts
}

# orbyt_data_writable: check whether the mounted data disk takes new data. Root
# passes [ -w ] on a full or read-only filesystem too, so write to an unlinked
# file there.
orbyt_data_writable() (
	orbyt_data_mounted || return 1
	probe=$(mktemp "${ORBYT_DATA}/.writable.XXXXXX" 2>/dev/null) || return 1
	exec 3>"${probe}"
	rm -f "${probe}"
	dd if=/dev/zero bs=1M count=1 2>/dev/null >&3
)
