# orbyt-proxy-backend: a proxy backend's service, the same for each of them
# (shared-parts D4): its configuration rendered from the proxy's model, checked
# and put in place, its data directory, its instance, its reload and its move
# onto the data disk and off it. An init script of a backend loads this once it
# has set
#   BACKEND   the backend, after which its service and instance are named
#   CONFIG    its configuration, which orbyt-proxy renders
# and defines the backend's own parts:
#   write_run <configuration file> <directory> <data directory>
#             makes the directory the backend runs: the configuration with the
#             firmware's part, which wins over it
#   check_run <directory>
#             the backend's own check of such a directory
#   set_instance <data directory>
#             the parameters of the backend's instance that are its own: its
#             command, how it is respawned, its user
#   holds     whether the backend's datapath is in place
#   reloading optional: what a running backend takes at a reload besides its
#             configuration
# POSIX sh, so no locals; only an init script loads this, whose names these are.
# shellcheck shell=sh disable=SC2154 # BACKEND and CONFIG, the init script's

# The configuration is rendered before every start and reload; a model that
# does not render leaves the last configuration that did. The backend runs a
# directory made around it, readable by root and the backend alone, since it
# holds the nodes' credentials: made anew beside the running one, checked, and
# only then put in its place, under the lock.
#
# The backend's data directory is on the data disk while that is mounted and
# writable, and in RAM otherwise: a backend writes to it all the time, so never
# to the boot disk. The data disk's mount and unmount restart a running backend
# onto it and off it, and leave a stopped one stopped (move_state).
#
# A backend starts at boot while its init script is enabled, as the proxy's page
# switches it, and it is the proxy's backend (/etc/config/orbyt-proxy). The
# image ships each disabled, and an upgrade keeps its rc.d links
# (/lib/upgrade/keep.d).

# shellcheck source=feed/utils/orbyt-data/files/lib/functions/orbyt-data.sh
. /lib/functions/orbyt-data.sh
# shellcheck source=feed/utils/orbyt-daemons/files/orbyt-proxy/lib/functions/orbyt-proxy.sh
. /lib/functions/orbyt-proxy.sh

RUN="/var/run/${BACKEND}"
LOCK="/var/lock/${BACKEND}.lock"
# The backend's data directory on the data disk, and in RAM.
STATE_DISK="${ORBYT_DATA}/${BACKEND}"
STATE_RAM="/var/lib/${BACKEND}"

# make_dir <directory>: the directory, root's alone, unless it is there.
make_dir() {
	[ -d "$1" ] || { mkdir -p "${1%/*}" && mkdir -m 0700 "$1"; }
}

# state_dir [make]: the backend's data directory as things are now: on the data
# disk while that is mounted and the directory there writable, in RAM
# otherwise; made there, root's alone, with make.
state_dir() {
	state=${STATE_RAM}
	if orbyt_data_mounted; then
		[ "${1:-}" != make ] || make_dir "${STATE_DISK}"
		[ ! -w "${STATE_DISK}" ] || state=${STATE_DISK}
	fi
	[ "${1:-}" != make ] || make_dir "${state}" || return 1
	echo "${state}"
}

# prepare: the configuration rendered from the model, then the directory the
# backend runs made anew, checked by the backend, and put in place.
prepare() {
	/usr/bin/orbyt-proxy --syslog --backend "${BACKEND}" --output "${CONFIG}" render ||
		logger -t "${BACKEND}" "the proxy's model does not render; the last configuration that did stays"
	state=$(state_dir make) || return 1
	(
		flock 9
		rm -rf "${RUN}.new" "${RUN}.old"
		write_run "${CONFIG}" "${RUN}.new" "${state}" && check_run "${RUN}.new" || exit 1
		if [ -e "${RUN}" ]; then
			mv "${RUN}" "${RUN}.old" || exit 1
		fi
		mv "${RUN}.new" "${RUN}" && rm -rf "${RUN}.old"
	) 9>"${LOCK}"
}

extra_command "check" "<file>: check a configuration as the service would run it"
extra_command "holds" "whether the backend's datapath is in place"
extra_command "move_state" "restart a running backend onto the data disk or off it"

# check <configuration file>: the backend's check of the directory the service
# would make around the file, in a directory of its own (orbyt-proxy and
# config-push validate this way).
check() {
	file=$(readlink -f "${1:?usage: /etc/init.d/${BACKEND} check <configuration file>}") || return 1
	scratch=$(mktemp -d "/tmp/${BACKEND}-check.XXXXXX") || return 1
	state=$(state_dir)
	write_run "${file}" "${scratch}/run" "${state}" && check_run "${scratch}/run"
	status=$?
	rm -rf "${scratch}"
	return "${status}"
}

start_service() {
	selected=$(orbyt_proxy_backend)
	if [ "${selected}" != "${BACKEND}" ]; then
		logger -t "${BACKEND}" "the proxy's backend is ${selected}: ${BACKEND} does not start"
		return 1
	fi
	prepare || return 1

	procd_open_instance "${BACKEND}"
	set_instance "${state}"
	# A connection takes two files or more. No core dumps: they would land in
	# /tmp, which is memory, one for every crash procd respawns.
	procd_set_param limits nofile="1048576 1048576"
	# A backend's graceful stop, which closes every connection, can take over
	# 10 s.
	procd_set_param term_timeout 30
	procd_set_param stdout 1
	procd_set_param stderr 1
	# The backend runs with the capabilities its datapath takes alone, and
	# gains none (no_new_privs): procd's jail applies both, without namespaces
	# (service-privileges D2).
	procd_set_param capabilities "/etc/capabilities/${BACKEND}.json"
	procd_set_param no_new_privs 1
	procd_add_jail "${BACKEND}"
	procd_close_instance
}

reloading() {
	:
}

# reload_service: a stopped backend stays stopped. A running one rereads its
# directory on SIGHUP.
reload_service() {
	procd_running "${BACKEND}" "${BACKEND}" || return 0
	prepare || return 1
	reloading
	procd_send_signal "${BACKEND}" "${BACKEND}" HUP
}

# move_state: after the data disk's mount or unmount, a running backend
# restarted with its data directory where it now belongs; a stopped one stays
# stopped (firmware-hygiene D9). procd's lock is held through the restart,
# whose start takes none of its own, so a stop issued meanwhile comes after it
# and stops it.
move_state() {
	procd_lock
	procd_running "${BACKEND}" "${BACKEND}" || return 0
	restart
}

service_triggers() {
	procd_add_reload_trigger "${BACKEND}"
	procd_add_action_mount_trigger move_state "${STATE_DISK}"
	procd_add_action_unmount_trigger move_state "${STATE_DISK}"
}
