# audit: what an audit finds, one finding a line as it holds or not, all of them in
# one run, and the audit's verdict.
# Usage: use audit   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# The findings that do not hold, one a line.
AUDIT_FAILED=

# audit_pass <finding>: report a finding that holds.
audit_pass() {
	printf 'ok    %s\n' "$*"
}

# audit_fail <finding>: report one that does not, and carry on.
audit_fail() {
	printf 'FAIL  %s\n' "$*"
	AUDIT_FAILED="${AUDIT_FAILED}${AUDIT_FAILED:+
}$*"
}

# audit_note <finding>: report what the audit cannot tell, which fails nothing.
audit_note() {
	printf 'note  %s\n' "$*"
}

# audit_expect <holds> <fails> <command>...: the finding <holds> when the command
# succeeds, and <fails> when it does not; what the command prints is no finding.
audit_expect() {
	holds=$1 fails=$2
	shift 2
	if "$@" >/dev/null; then
		audit_pass "${holds}"
	else
		audit_fail "${fails}"
	fi
}

# audit_end <holds> <fails>: the end of the audit: say <holds>, or fail with <fails>
# and the findings that made it.
audit_end() {
	[ -z "${AUDIT_FAILED}" ] || die "$2:" "${AUDIT_FAILED}"
	info "$1"
}
