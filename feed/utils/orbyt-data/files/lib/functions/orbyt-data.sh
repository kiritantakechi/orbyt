# USB data disk constants and mount predicate: btrfs mounted by UUID at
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
