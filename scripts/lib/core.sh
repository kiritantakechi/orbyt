# core: what every script needs: the repository's place, messages, the guards of
# the host and the environment, the build tree, and use, which loads the other
# library modules.
# Usage: . "$(dirname -- "$0")/lib/core.sh", then use <module>...   (POSIX sh; sourced)
# POSIX sh has no local variables. So the functions that compute, print or write
# run in a subshell, ( ... ), and their variables never reach the caller's; only
# use, ensure_fhs and scratch_dir change the caller, as their names say.
# shellcheck shell=sh

REPO_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)

# message <prefix> <text> [lines]: <text> after <prefix> on standard error, and
# below it each of <lines>, indented: what a check found, one a line.
message() {
	printf '%s %s\n' "$1" "$2" >&2
	[ "$#" -lt 3 ] || printf '%s\n' "$3" | sed 's/^/  /' >&2
}

# die <text> [lines]: fail with an error (message).
die() {
	message error: "$@"
	exit 1
}

# info <text> [lines]: say what the script does or found (message).
info() {
	message '==>' "$@"
}

# usage: fail, naming the arguments the script takes, as its header's Usage line
# has them.
usage() {
	synopsis=$(sed -n 's|^# Usage: scripts/\(.*\)\.sh|\1|p' "$0")
	die "usage: ${synopsis%%   (*}"
}

# use <module>...: load each library module (scripts/lib/<module>.sh) once; a
# module loads what it depends on itself.
use() {
	for lib_module in "$@"; do
		case " ${LIB_MODULES:-} " in
			*" ${lib_module} "*) ;;
			*)
				[ -f "${REPO_DIR}/scripts/lib/${lib_module}.sh" ] || die "no library module '${lib_module}'"
				LIB_MODULES="${LIB_MODULES:+${LIB_MODULES} }${lib_module}"
				# shellcheck source=/dev/null # the module that use names
				. "${REPO_DIR}/scripts/lib/${lib_module}.sh"
				;;
		esac
	done
}

# loaded_modules <script>...: the library modules the scripts load, with the
# modules those load in turn, core first; one file per line.
loaded_modules() (
	names=core
	todo=$(sed -n 's/^use //p' "$@")
	while [ -n "${todo}" ]; do
		next=
		for name in ${todo}; do
			case " ${names} " in
				*" ${name} "*) continue ;;
				*) ;;
			esac
			names="${names} ${name}"
			uses=$(sed -n 's/^use //p' "${REPO_DIR}/scripts/lib/${name}.sh")
			next="${next} ${uses}"
		done
		todo=${next}
	done
	for name in ${names}; do
		printf '%s\n' "${REPO_DIR}/scripts/lib/${name}.sh"
	done
)

# require_linux: fail before anything touches the filesystem when the host
# cannot build: BTF (pahole) and mold are unavailable on macOS hosts.
require_linux() (
	os=$(uname -s)
	[ "${os}" = Linux ] ||
		die "builds run only on Linux; use the OrbStack NixOS VM or CI (see docs/dev-setup.md)"
)

# require_root: fail unless the script runs as root, which mounting the work
# volume and preparing the host for the sandbox need.
require_root() (
	uid=$(id -u)
	[ "${uid}" -eq 0 ] || die "run as root"
)

# workdir_tree: the build tree, in the work directory, which lives outside the
# repository (ORBYT_WORKDIR).
workdir_tree() (
	[ -n "${ORBYT_WORKDIR:-}" ] || die "ORBYT_WORKDIR is not set (see docs/dev-setup.md)"
	[ -d "${ORBYT_WORKDIR}" ] || die "ORBYT_WORKDIR does not exist: ${ORBYT_WORKDIR}"
	case "${ORBYT_WORKDIR}" in
		"${REPO_DIR}" | "${REPO_DIR}"/*) die "ORBYT_WORKDIR must be outside the repository" ;;
		*) ;;
	esac
	printf '%s\n' "${ORBYT_WORKDIR}/openwrt"
)

# scratch_leave <status> <path> [command]: run <command> without aborting on
# failure, remove <path>, and exit with <status>.
scratch_leave() {
	set +e
	if [ -n "${3:-}" ]; then
		eval "$3"
	fi
	rm -rf -- "$2"
	exit "$1"
}

# scratch_dir <name> [command]: make a directory for this shell's temporary
# files, <name>.XXXXXX, and set scratch to it; when the shell exits, however it
# ends, <command> runs, if given, and the directory is removed. It is made on the
# work volume when ORBYT_WORKDIR is set, as the VM's /tmp is memory, else in
# $TMPDIR. One for each shell: the exit trap is the shell's own, and a subshell,
# a function in ( ... ) as well, starts without its parent's.
scratch_dir() {
	if [ -n "${ORBYT_WORKDIR:-}" ]; then
		[ -d "${ORBYT_WORKDIR}" ] || die "ORBYT_WORKDIR does not exist: ${ORBYT_WORKDIR}"
		scratch_root="${ORBYT_WORKDIR}/tmp"
		mkdir -p "${scratch_root}"
	else
		scratch_root=${TMPDIR:-/tmp}
	fi
	# shellcheck disable=SC2034 # read by the caller
	scratch=$(mktemp -d "${scratch_root%/}/$1.XXXXXX") ||
		die "cannot make a scratch directory in ${scratch_root}"
	scratch_quoted=$(printf '%s' "${scratch}" | sed "s/'/'\\\\''/g")
	scratch_action=$(printf '%s' "${2:-}" | sed "s/'/'\\\\''/g")
	# shellcheck disable=SC2064 # bind current scratch path and cleanup callback at registration time
	trap "scratch_leave \$? '${scratch_quoted}' '${scratch_action}'" EXIT
	trap 'exit 129' HUP
	trap 'exit 130' INT
	trap 'exit 143' TERM
}

# sha256: the SHA-256 of the standard input.
sha256() (
	sum=$(sha256sum)
	printf '%s\n' "${sum%% *}"
)

# build_jobs: how many jobs a build runs at once: ORBYT_JOBS, else one for each
# CPU.
build_jobs() (
	if [ -n "${ORBYT_JOBS:-}" ]; then
		printf '%s\n' "${ORBYT_JOBS}"
	else
		nproc
	fi
)

# ensure_fhs <build|test> [args]: re-execute the calling script inside the Nix FHS
# environment of that kind unless already there. The test environment is a
# superset of the build environment, so it satisfies both.
ensure_fhs() {
	case "${ORBYT_FHS:-}:${1:-}" in
		build:build | test:build | test:test) return 0 ;;
		build:test) die "inside orbyt-build-fhs; run this from the 'nix develop' shell instead" ;;
		:build | :test) ;;
		*) die "ensure_fhs: unknown environment '${1:-}'" ;;
	esac
	fhs_env="orbyt-$1-fhs"
	shift
	command -v "${fhs_env}" >/dev/null 2>&1 ||
		die "${fhs_env} not found; run through 'nix develop' (see docs/dev-setup.md)"
	# shellcheck disable=SC2016 # expanded by the inner shell, not here
	exec "${fhs_env}" -c 'exec "$0" "$@"' "$0" "$@"
}
