# orbyt-proxy-backend: shared procd service lifecycle for proxy backends
# (sing-box and honk): model rendering, offline validation, atomic runtime
# directory swap, data-disk state migration, and capability jailing.
# Before sourcing this file, a backend init script sets:
#   BACKEND   service and instance name
#   CONFIG    rendered configuration path produced by orbyt-proxy
# and defines:
#   write_run <configuration file> <directory> <data directory>
#   check_run <directory>
#   set_instance <data directory>
#   holds
#   prepare_instance <data directory> (optional)
#   reloading (optional)
#   clean (optional)
# shellcheck shell=sh disable=SC2154 # BACKEND and CONFIG are set by the caller

# shellcheck source=feed/utils/orbyt-data/files/lib/functions/orbyt-data.sh
. /lib/functions/orbyt-data.sh
# shellcheck source=feed/utils/orbyt-daemons/files/orbyt-proxy/lib/functions/orbyt-proxy.sh
. /lib/functions/orbyt-proxy.sh
# shellcheck source=feed/utils/orbyt-run/files/lib/functions/orbyt-run.sh
. /lib/functions/orbyt-run.sh

RUN="/var/run/${BACKEND}"
LOCK="/var/lock/${BACKEND}.lock"
STATE_DISK="${ORBYT_DATA}/${BACKEND}"
STATE_RAM="/var/lib/${BACKEND}"
# Graceful connection drain allowance in seconds; procd grants jailed instances
# twice term_timeout before sending SIGKILL.
TERM_TIMEOUT=30

# make_dir <directory>: ensure <directory> exists with 0700 permissions.
make_dir() {
	[ -d "$1" ] || { mkdir -p "${1%/*}" && mkdir -m 0700 "$1"; }
}

# state_dir [make]: print the active data directory (on the data disk when it
# takes writes, otherwise in RAM), creating it first when passed 'make'.
state_dir() (
	if orbyt_data_writable && { [ "${1:-}" != make ] || make_dir "${STATE_DISK}"; }; then
		printf '%s\n' "${STATE_DISK}"
		return
	fi
	if [ "${1:-}" = make ]; then
		make_dir "${STATE_RAM}" || return 1
		! orbyt_data_mounted ||
			logger -t "${BACKEND}" "cannot write to ${STATE_DISK}: the state goes to RAM (is the data disk full or read-only?)"
	fi
	printf '%s\n' "${STATE_RAM}"
)

# prepare: render the proxy model, validate the merged runtime directory under
# LOCK, and atomically swap it into ${RUN}.
prepare() {
	/usr/bin/orbyt-proxy --syslog --backend "${BACKEND}" --output "${CONFIG}" render ||
		logger -t "${BACKEND}" "the proxy's model does not render; the last configuration that did stays"
	state=$(state_dir make) || return 1
	(
		flock 9
		rm -rf "${RUN}.new" "${RUN}.old"
		if ! write_run "${CONFIG}" "${RUN}.new" "${state}" || ! check_run "${RUN}.new"; then
			rm -rf "${RUN}.new"
			exit 1
		fi
		if [ -e "${RUN}" ]; then
			mv "${RUN}" "${RUN}.old" || {
				rm -rf "${RUN}.new"
				exit 1
			}
		fi
		if ! mv "${RUN}.new" "${RUN}"; then
			[ ! -e "${RUN}.old" ] || mv "${RUN}.old" "${RUN}" 2>/dev/null || true
			rm -rf "${RUN}.new"
			exit 1
		fi
		rm -rf "${RUN}.old"
	) 9>"${LOCK}"
}

extra_command "check" "<file>: check a configuration as the service would run it"
extra_command "holds" "whether the backend's datapath is in place"
extra_command "started" "whether the backend was started, and not stopped since"
extra_command "move_state" "restart a started backend onto the data disk or off it"

# check <configuration file>: validate <configuration file> inside an isolated
# scratch directory cleaned up on exit or signal.
check() (
	target=${1:?usage: /etc/init.d/${BACKEND} check <configuration file>}
	[ -f "${target}" ] || {
		printf '%s: %s: no such configuration file\n' "${BACKEND}" "${target}" >&2
		return 1
	}
	file=$(readlink -f "${target}") || return 1
	scratch=$(mktemp -d "/tmp/${BACKEND}-check.XXXXXX") || return 1
	trap 'rm -rf -- "${scratch}"' EXIT
	trap 'exit 129' HUP
	trap 'exit 130' INT
	trap 'exit 143' TERM
	current_state=$(state_dir)
	write_run "${file}" "${scratch}/run" "${current_state}" && check_run "${scratch}/run"
)

# prepare_instance, reloading, clean: what a backend does before an instance
# starts, before a reload, and once its instance has ended; nothing by default.
prepare_instance() {
	:
}
reloading() {
	:
}
clean() {
	:
}

# leave_state <data directory>: end an instance, running or about to respawn,
# that keeps its state in another directory. procd answers every change of a
# running instance with reload_signal, and no backend moves its state on a signal.
leave_state() {
	if [ "$1" != "$(cat "${RUN}.state" 2>/dev/null || true)" ] && started; then
		# In a subshell, as procd_kill overwrites the message that start_service
		# composes.
		(procd_kill "${BACKEND}" "${BACKEND}")
		service_stopped
	fi
	printf '%s\n' "$1" >"${RUN}.state"
}

# ready: set up everything an instance starts with; fail as well when the data
# disk took the state directory away meanwhile.
ready() {
	prepare && prepare_instance "${state}" && [ -d "${state}" ]
}

start_service() {
	selected=$(orbyt_proxy_backend)
	if [ "${selected}" != "${BACKEND}" ]; then
		logger -t "${BACKEND}" "the proxy's backend is ${selected}: ${BACKEND} does not start"
		return 1
	fi
	# Set first, so that a mount or an unmount from here on reaches move_state.
	procd_set_triggers
	# Start over once when the data disk goes in between: the state is RAM's
	# then. Exit the subshell rather than returning so procd preserves an already
	# running instance instead of registering an empty service and stopping it.
	ready || { [ ! -d "${state}" ] && ready; } || exit 1
	leave_state "${state}"

	procd_open_instance "${BACKEND}"
	set_instance "${state}"
	files=$(find "${RUN}" -type f | LC_ALL=C sort)
	# shellcheck disable=SC2086 # one argument per tracked file
	procd_set_param file ${files}
	procd_set_param reload_signal HUP
	procd_set_param respawn 3600 5 0
	procd_set_param limits nofile="1048576 1048576"
	procd_set_param term_timeout "${TERM_TIMEOUT}"
	procd_set_param stdout 1
	procd_set_param stderr 1
	procd_set_param capabilities "/etc/capabilities/${BACKEND}.json"
	procd_set_param no_new_privs 1
	procd_add_jail "${BACKEND}"
	procd_close_instance
}

# started: check whether the backend is currently running or queued by procd to
# respawn after an exit (status 5).
started() {
	procd_running "${BACKEND}" "${BACKEND}" && return
	status "${BACKEND}" >/dev/null
	[ "$?" -eq 5 ]
}

# reload_service: refresh a running backend's runtime directory (procd sends
# SIGHUP only when tracked file hashes change, and leave_state restarts a backend
# whose data directory changes); leave a stopped backend stopped.
reload_service() {
	started || return 0
	reloading
	start
}

# service_stopped: block until the backend and its wrapper have exited, and remove
# what a killed one leaves, so subsequent starts or backend switches find ports,
# tables, and state free.
service_stopped() {
	orbyt_run_ended "${BACKEND}" "${BACKEND}" "$((TERM_TIMEOUT * 2))"
	clean
}

# move_state: migrate an active backend onto or off the data disk following a
# mount or unmount event while holding procd's lock against concurrent stops.
move_state() {
	procd_lock
	started || return 0
	restart
}

service_triggers() {
	procd_add_reload_trigger "${BACKEND}"
	procd_add_action_mount_trigger move_state "${STATE_DISK}"
	procd_add_action_unmount_trigger move_state "${STATE_DISK}"
}
