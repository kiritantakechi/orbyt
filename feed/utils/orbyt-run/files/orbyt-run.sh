# orbyt-run: daemon supervision and teardown helpers. orbyt_run wraps a daemon
# between kernel setup and cleanup hooks so kernel rules never outlive the
# daemon process (sing-box-start, einat-start). orbyt_run_ended waits for a
# procd service instance cgroup to empty. POSIX sh has no local variables, so
# internal variables use the orbyt_run_ prefix.
# shellcheck shell=sh # sourced by daemon wrappers and init scripts

# orbyt_run_signal <signal>: forward <signal> to the child process, resolving
# $! only after background launch forks a new PID before orbyt_run_child is set.
# shellcheck disable=SC2329 # invoked by orbyt_run signal traps
orbyt_run_signal() {
	if [ "${orbyt_run_started}" -ne 0 ] && [ -z "${orbyt_run_child}" ] &&
		[ "${!:-}" != "${orbyt_run_prev}" ]; then
		orbyt_run_child=${!:-}
	fi
	[ -n "${orbyt_run_child}" ] && kill "-$1" "${orbyt_run_child}" 2>/dev/null
}

# orbyt_run_cancel: terminate the timer subshell's sleep child on USR1,
# resolving $! if the signal lands between background fork and assignment.
# shellcheck disable=SC2329 # invoked by orbyt_run_stop's USR1 trap
orbyt_run_cancel() {
	if [ "${orbyt_run_sleeping}" -ne 0 ] && [ -z "${orbyt_run_sleep}" ] &&
		[ "${!:-}" != "${orbyt_run_sleep_prev}" ]; then
		orbyt_run_sleep=${!:-}
	fi
	[ -z "${orbyt_run_sleep}" ] || kill -KILL "${orbyt_run_sleep}" 2>/dev/null || true
	exit 0
}

# orbyt_run_stop <status>: send SIGTERM to the child and arm a one-shot SIGKILL
# timer for <orbyt_run_seconds>. If the child has not forked yet, run cleanup
# immediately and exit with <status>; if the child already exited, let the main
# wait loop reap and clean up once.
# shellcheck disable=SC2329 # invoked by orbyt_run signal traps
orbyt_run_stop() {
	if ! orbyt_run_signal TERM; then
		if [ -z "${orbyt_run_child}" ]; then
			"${orbyt_run_clean}" || true
			exit "$1"
		fi
		return 0
	fi
	if [ "${orbyt_run_arming}" -ne 0 ] && [ -z "${orbyt_run_timer}" ] &&
		[ "${!:-}" != "${orbyt_run_timer_prev}" ]; then
		orbyt_run_timer=${!:-}
	fi
	[ -z "${orbyt_run_timer}" ] || return 0
	orbyt_run_timer_prev=${!:-}
	orbyt_run_arming=1
	# Forked inside an INT/TERM trap handler, the subshell inherits that signal
	# blocked in its kernel signal mask, so USR1 cancels the timer instead.
	(
		orbyt_run_sleep=
		orbyt_run_sleep_prev=${!:-}
		orbyt_run_sleeping=0
		trap 'orbyt_run_cancel' USR1
		orbyt_run_sleeping=1
		sleep "${orbyt_run_seconds}" &
		orbyt_run_sleep=$!
		wait "${orbyt_run_sleep}" && kill -KILL "${orbyt_run_child}" 2>/dev/null || true
	) >/dev/null 2>&1 &
	orbyt_run_timer=$!
}

# orbyt_run <setup> <clean> <seconds> <command> [argument...]: run <command>
# between <setup> and <clean>, forwarding procd signals and exiting with the
# command's status (or 1 if <setup> fails). Runs <clean> beforehand as well to
# clear state left by an ungraceful prior termination. Force-kills the child
# <seconds> after SIGTERM/SIGINT so cleanup finishes ahead of procd's
# term_timeout.
orbyt_run() {
	orbyt_run_setup=$1
	orbyt_run_clean=$2
	orbyt_run_seconds=$3
	shift 3
	orbyt_run_child=
	orbyt_run_timer=
	orbyt_run_timer_prev=
	orbyt_run_arming=0
	orbyt_run_prev=${!:-}
	orbyt_run_started=0
	orbyt_run_trapped=0
	trap 'orbyt_run_trapped=1; orbyt_run_signal HUP || true' HUP
	trap 'orbyt_run_trapped=1; orbyt_run_stop 130' INT
	trap 'orbyt_run_trapped=1; orbyt_run_stop 143' TERM

	"${orbyt_run_clean}" || true
	if ! "${orbyt_run_setup}"; then
		"${orbyt_run_clean}" || true
		exit 1
	fi
	orbyt_run_started=1
	"$@" &
	orbyt_run_child=$!

	# A trapped signal interrupts wait with status >= 128 without consuming
	# the child's exit status, even if the child exits during the trap
	# handler and SIGCHLD reaps it before wait returns.
	while :; do
		orbyt_run_trapped=0
		orbyt_run_status=0
		wait "${orbyt_run_child}" || orbyt_run_status=$?
		if [ "${orbyt_run_trapped}" -eq 0 ] || [ "${orbyt_run_status}" -lt 128 ]; then
			break
		fi
	done
	trap '' HUP INT TERM
	if [ "${orbyt_run_arming}" -ne 0 ] && [ -z "${orbyt_run_timer}" ] &&
		[ "${!:-}" != "${orbyt_run_timer_prev}" ]; then
		orbyt_run_timer=${!:-}
	fi
	if [ -n "${orbyt_run_timer}" ]; then
		kill -USR1 "${orbyt_run_timer}" 2>/dev/null || true
		wait "${orbyt_run_timer}" 2>/dev/null || true
	fi
	"${orbyt_run_clean}" || true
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
