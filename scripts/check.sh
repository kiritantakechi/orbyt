#!/bin/sh
# check: run the code-standard checks of r4s-build-foundation D12; changes nothing.
# Usage: scripts/check.sh [check...]   (all checks when none is named)
# Runs on Linux and macOS with the tools of the quality devShell, on NixOS inside
# orbyt-test-fhs (quality_prelude).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use quality

CHECKS='shfmt shellcheck nixfmt actionlint zizmor editorconfig-checker gitleaks marks forbidden-patterns skeleton modules order paths board-schema ucode ruff-format ruff-check ty tach eslint rustfmt clippy spec-coverage openspec'
checks=$(chosen check "${CHECKS}" "$@")

quality_prelude "$@"
files=$(repo_files)
shell_files=$(format_files shell)
nix_files=$(format_files nix)
rust_files=$(format_files rust)
edition=$(rust_edition)
system=$(uname -s)

# secrets: no secret in the history, nor in the files about to be committed
# (exactly repo_files, so ignored build and tool directories are never scanned);
# each found is named by its place, its text redacted. gitleaks passes over a
# history that git cannot read whole.
secrets() {
	git rev-list --all >/dev/null || return 1
	gitleaks git --no-banner --redact --verbose --log-level warn || return 1
	scratch_dir orbyt-secrets
	mkdir "${scratch}/files" || return 1
	printf '%s\n' "${files}" | tar -cf "${scratch}/files.tar" -T - || return 1
	tar -xf "${scratch}/files.tar" -C "${scratch}/files" || return 1
	gitleaks dir --no-banner --redact --verbose --log-level warn "${scratch}/files"
}

# harness <command...>: run a command of the tests' environment, where the
# Python tools and the repository's own checks (code-check) are.
harness() {
	uv run --directory tests --locked "$@"
}

# quiet <command...>: run a command whose report matters only when it fails.
quiet() {
	report=$("$@" 2>&1) && return 0
	printf '%s\n' "${report}"
	return 1
}

# wanted <name>: whether the check <name> runs.
wanted() {
	case " ${checks} " in
		*" ${1} "*) return 0 ;;
		*) return 1 ;;
	esac
}

failed=
# check <name> <command...>: run a requested check. The command runs in a subshell,
# so the check functions above cannot clobber these variables (POSIX sh has no
# local variables). It is an if's condition, where set -e has no effect: a check
# of several commands returns at the first that fails.
check() {
	name=$1
	shift
	# shellcheck disable=SC2310 # its status is case's alone
	wanted "${name}" || return 0
	if ("$@"); then
		printf 'ok    %s\n' "${name}"
	else
		printf 'FAIL  %s\n' "${name}"
		failed="${failed} ${name}"
	fi
}

# skip <name> <why...>: report a requested check this host cannot run.
skip() {
	name=$1
	shift
	# shellcheck disable=SC2310 # its status is case's alone
	wanted "${name}" || return 0
	printf 'skip  %s (%s)\n' "${name}" "$*"
}

# shellcheck disable=SC2086 # file lists are newline-separated plain paths
{
	check shfmt shfmt -d ${shell_files}
	check shellcheck shellcheck ${shell_files}
	check nixfmt nixfmt --check ${nix_files}
	check actionlint actionlint
	# The default audits; .github/zizmor.yml says why one is off.
	check zizmor quiet zizmor --offline --no-progress --quiet .github
	check editorconfig-checker editorconfig-checker ${files}
	check gitleaks secrets
	check marks "${REPO_DIR}/scripts/marks.sh"
	# The repository's own checks (tests/orbyt_tests/model/checks) say what each
	# is for.
	check forbidden-patterns harness code-check forbidden-patterns
	check skeleton harness code-check skeleton
	check modules harness code-check modules
	check order harness code-check order
	check paths harness code-check paths
	check board-schema harness code-check board-schema
	# The device's ucode, compiled as the router compiles it.
	if command -v ucode >/dev/null 2>&1; then
		check ucode harness code-check ucode
	else
		skip ucode "the quality devShell has ucode on Linux alone"
	fi
	check ruff-format harness ruff format --check
	check ruff-check harness ruff check
	check ty harness ty check
	# The harness's layers (tests/tach.toml): no import from a layer above.
	check tach harness tach check
	# The LuCI apps' views and the theme's scripts as LuCI loads them.
	check eslint eslint --max-warnings 0 feed/luci
	# The Rust daemons, at the quality shell's Rust (rust-daemons D6); they build
	# for Linux alone. cargo would look for its clippy subcommand in CARGO_HOME's
	# bin before PATH, where rustup's proxies stand on many hosts: the quality
	# shell's clippy runs straight, as rustfmt does.
	# shellcheck disable=SC2086 # rust_files is a newline-separated list of plain paths
	check rustfmt rustfmt --check --edition "${edition}" ${rust_files}
	if [ "${system}" = Linux ]; then
		check clippy quiet cargo-clippy clippy --manifest-path crates/Cargo.toml --locked --all-targets -- -D warnings
	else
		skip clippy "the Rust daemons build for Linux alone"
	fi
	# Structure only: dangling markers, duplicates, the directory rule.
	check spec-coverage harness spec-coverage --summary
	# Every spec and change, by OpenSpec's strict rules.
	check openspec quiet env OPENSPEC_TELEMETRY=0 openspec validate --all --strict --no-interactive
}

[ -z "${failed}" ] || die "failed:${failed}"
info "checks passed"
