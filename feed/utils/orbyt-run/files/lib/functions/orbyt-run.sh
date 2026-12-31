# orbyt-run: a daemon's run between the kernel state it needs and that state's
# removal (sing-box-start, einat-start), and the wait for its end. procd kills a
# daemon that ignores SIGTERM together with its wrapper, so the init script's
# service_stopped removes the state once more. POSIX sh has no local variables, so
# internal variables use the orbyt_run_ prefix.
# shellcheck shell=sh # sourced by daemon wrappers and init scripts

# orbyt_run <setup> <clean> <command> [argument...]: run <command> between <setup>
# and <clean>, hand it the signals procd sends, and exit with its status, or with
# 1 if <setup> fails. <clean> runs first as well, for a run that was killed. The
# wrapper starts nothing else in the background, so $! is the daemon.
orbyt_run() {
	orbyt_run_setup=$1
	orbyt_run_clean=$2
	shift 2
	trap 'kill -HUP "${!:-}" 2>/dev/null || true' HUP
	"${orbyt_run_clean}"
	"${orbyt_run_setup}" || {
		"${orbyt_run_clean}"
		exit 1
	}
	"$@" &
	trap 'kill -TERM "$!" 2>/dev/null || true' INT TERM
	# A signal ends wait before the daemon does.
	orbyt_run_status=0
	while kill -0 "$!" 2>/dev/null; do
		orbyt_run_status=0
		wait "$!" || orbyt_run_status=$?
	done
	"${orbyt_run_clean}"
	exit "${orbyt_run_status}"
}

# orbyt_run_ended <service> <instance> <seconds>: wait up to <seconds> for all
# processes in a procd instance's cgroup to exit.
orbyt_run_ended() {
	orbyt_run_waited=0
	while [ "${orbyt_run_waited}" -lt "$3" ] &&
		grep -qs '^populated 1$' "/sys/fs/cgroup/services/$1/$2/cgroup.events"; do
		sleep 1
		orbyt_run_waited=$((orbyt_run_waited + 1))
	done
}
