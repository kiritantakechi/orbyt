# orbyt-sync: board device identifier helper shared by orbyt-sync and orbyt-update.
# shellcheck shell=sh

# orbyt_sync_device: print the OpenWrt device slug matching release asset prefixes.
orbyt_sync_device() {
	[ -r /tmp/sysinfo/board_name ] || return 1
	tr ',' '_' </tmp/sysinfo/board_name
}
