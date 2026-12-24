# orbyt-data: where the data disk is, and whether it is mounted.
# shellcheck shell=sh
# shellcheck disable=SC2034 # its users are the scripts that source it
ORBYT_DATA=${ROUTER:?}/mnt/data
orbyt_data_mounted() { [ -d "${ORBYT_DATA}" ]; }
