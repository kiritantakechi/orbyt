# orbyt-run: a daemon's run, for the scripts around it. orbyt_run is for a
# wrapper: it runs the daemon as its child, so that what it sets up in the kernel
# for it goes with it, however it ends, and no rule sends traffic to a daemon that
# is gone (sing-box-start, einat-start). orbyt_run_ended is for an init script
# that goes on once its daemon has ended. POSIX sh, so no locals: the variables
# keep an orbyt_run_ prefix.
# shellcheck shell=sh # for the scripts that source this

# orbyt_run_signal <signal>: the signal passed to the command, which a trap may
# find started and not yet named; fails while there is none.
# shellcheck disable=SC2329 # orbyt_run's traps call it
orbyt_run_signal() {
	: "${orbyt_run_child:=$!}"
	[ -n "${orbyt_run_child}" ] && kill "-$1" "${orbyt_run_child}" 2>/dev/null
}

# orbyt_run_stop: the command told to end, and, the first time, killed after
# orbyt_run's seconds unless it has exited by then. Before it has started, there
# is only what is set up to remove.
# shellcheck disable=SC2329 # orbyt_run's trap calls it
orbyt_run_stop() {
	if ! orbyt_run_signal TERM; then
		"${orbyt_run_clean}"
		exit 143
	fi
	[ -z "${orbyt_run_timer}" ] || return 0
	(
		sleep "${orbyt_run_seconds}"
		kill -KILL "${orbyt_run_child}" 2>/dev/null
	) &
	orbyt_run_timer=$!
}

# orbyt_run <setup> <clean> <seconds> <command> [argument...]: run the command
# between the two functions, passing it the signals procd sends, and exit with
# its status, or with 1 when setup fails. clean runs before setup too, for what
# a wrapper that was killed itself left. A command still there <seconds> after
# it was told to end is killed: they are fewer than the instance's term_timeout,
# after which procd kills the wrapper, and nothing is cleaned.
orbyt_run() {
	orbyt_run_setup=$1
	orbyt_run_clean=$2
	orbyt_run_seconds=$3
	shift 3
	orbyt_run_child=
	orbyt_run_timer=
	trap 'orbyt_run_signal HUP' HUP
	trap 'orbyt_run_stop' INT TERM

	"${orbyt_run_clean}"
	if ! "${orbyt_run_setup}"; then
		"${orbyt_run_clean}"
		exit 1
	fi
	"$@" &
	orbyt_run_child=$!

	# A trapped signal ends a wait early: wait until the command has exited.
	while :; do
		wait "${orbyt_run_child}"
		orbyt_run_status=$?
		kill -0 "${orbyt_run_child}" 2>/dev/null || break
	done
	trap '' HUP INT TERM
	[ -z "${orbyt_run_timer}" ] || kill "${orbyt_run_timer}" 2>/dev/null
	"${orbyt_run_clean}"
	exit "${orbyt_run_status}"
}

# orbyt_run_ended <service> <instance> <seconds>: wait until an instance that procd
# was told to stop has ended, with all that ran in its cgroup, for at most as long
# as procd takes to kill it. The image's sleep takes whole seconds alone.
orbyt_run_ended() {
	orbyt_run_waited=0
	while [ "${orbyt_run_waited}" -lt "$3" ] &&
		grep -qs '^populated 1$' "/sys/fs/cgroup/services/$1/$2/cgroup.events"; do
		sleep 1
		orbyt_run_waited=$((orbyt_run_waited + 1))
	done
}
