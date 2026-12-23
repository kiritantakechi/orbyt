# quality: the files the code standards read, and the environment of the tools
# that read, format and test them.
# Usage: use quality   (POSIX sh; sourced)
# use_tests_venv and quality_prelude change the caller, as their names say.
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# repo_files: files of the repository (tracked and new, not ignored) that follow
# its code standards; upstream-format patches and generated tool files do not.
# The one list of what is exempt: every check takes its files from here, and
# editorconfig-checker's own configuration exempts only the generated lock
# files, which the other checks read as they are.
repo_files() (
	git -C "${REPO_DIR}" ls-files --cached --others --exclude-standard |
		grep -vE '^(patches|docs/upstream|\.agents|\.claude)/' |
		while IFS= read -r file; do
			[ ! -e "${REPO_DIR}/${file}" ] || printf '%s\n' "${file}"
		done
)

# format_files <shell|nix|rust>: the repository's files of that kind (repo_files),
# one per line, as the formatters and their checks take them. shfmt finds the
# shell files by their extension or interpreter line; preinit's hooks, which
# preinit sources, have neither, so they are added by their place.
format_files() (
	files=$(repo_files)
	case "$1" in
		shell)
			{
				printf '%s\n' "${files}" | xargs shfmt -f
				printf '%s\n' "${files}" | grep '/lib/preinit/'
			} | LC_ALL=C sort -u
			;;
		nix) printf '%s\n' "${files}" | grep -E '\.nix$' ;;
		rust) printf '%s\n' "${files}" | grep -E '^crates/.+\.rs$' ;;
		*) die "format_files: unknown kind '$1' (shell, nix, rust)" ;;
	esac
)

# rust_edition: the Rust daemons' edition (crates/Cargo.toml), which rustfmt
# reads the files by.
rust_edition() {
	sed -n 's/^edition = "\([0-9]*\)"$/\1/p' "${REPO_DIR}/crates/Cargo.toml"
}

# chosen <kind> <all> [name...]: the names a script was asked for of <all> it
# knows, every one when it was asked for none; one it does not know fails.
chosen() (
	kind=$1 all=$2
	shift 2
	for name in "$@"; do
		case " ${all} " in
			*" ${name} "*) ;;
			*) die "unknown ${kind} '${name}' (${kind}s: ${all})" ;;
		esac
	done
	printf '%s\n' "${*:-${all}}"
)

# use_tests_venv: point uv at the tests' virtual environment for this OS and
# architecture: macOS and the Linux VM share the repository, and a virtual
# environment only works on the host that created it. It lives outside the
# repository, one per checkout: a copy of the tree (a flake's path: source,
# which takes ignored files too, a test's scratch repository) must not carry
# it (python-style D5). ORBYT_TESTS_VENV, when set, names it, as a scratch
# copy shares its original's. Its Python warns of every text I/O that names no
# encoding (PYTHONWARNDEFAULTENCODING), which the tests' own modules turn into
# an error (tests/pytest.toml).
use_tests_venv() {
	if [ -z "${ORBYT_TESTS_VENV:-}" ]; then
		host=$(uname -sm | tr 'A-Z ' 'a-z-')
		checkout=$(printf '%s' "${REPO_DIR}" | cksum | cut -d ' ' -f 1)
		ORBYT_TESTS_VENV="${XDG_CACHE_HOME:-${HOME}/.cache}/orbyt/tests-${checkout}-${host}"
	fi
	UV_PROJECT_ENVIRONMENT=${ORBYT_TESTS_VENV}
	PYTHONWARNDEFAULTENCODING=1
	export ORBYT_TESTS_VENV UV_PROJECT_ENVIRONMENT PYTHONWARNDEFAULTENCODING
}

# quality_prelude [args]: what a script that runs the quality tools does first. On
# NixOS they re-execute inside orbyt-test-fhs: NixOS cannot run the generic Linux
# binaries that uv installs (Python, ruff, ty). Then the tests' environment, and
# the repository as the working directory. It changes the caller, as its name
# says.
quality_prelude() {
	if [ -e /etc/NIXOS ]; then
		ensure_fhs test "$@"
	fi
	use_tests_venv
	cd "${REPO_DIR}" || exit
}
