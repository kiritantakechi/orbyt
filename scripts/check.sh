#!/bin/sh
# check: run the code-standard checks of r4s-build-foundation D12; changes nothing.
# Usage: scripts/check.sh [check...]   (all checks when none is named)
# Runs on Linux and macOS with the tools of the quality devShell, on NixOS inside
# orbyt-test-fhs (quality_prelude).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

CHECKS='shfmt shellcheck nixfmt actionlint zizmor editorconfig-checker gitleaks forbidden-patterns skeleton modules order marks board-schema ruff-format ruff-check ty tach eslint ucode rustfmt clippy spec-coverage openspec'
# rpcd's list of services reads an init script's START, STOP and USE_PROCD from
# its first lines alone (rc.c), as many as this.
RC_SETTINGS_LINES=11
requested=$*
for name in ${requested}; do
	case " ${CHECKS} " in
		*" ${name} "*) ;;
		*) die "unknown check '${name}' (checks: ${CHECKS})" ;;
	esac
done

quality_prelude "$@"
files=$(repo_files)
shell_files=$(format_files shell)
nix_files=$(format_files nix)
rust_files=$(format_files rust)
edition=$(rust_edition)
system=$(uname -s)

# forbidden_patterns: build steps must not run or apply downloaded content, nor
# edit upstream files in place (changes to upstream go through patches/). The
# device code (the feed's packages, the image's files, config-push's device side)
# handles structured data in ucode: no jsonfilter or jshn, and no /etc/opkg.
forbidden_patterns() {
	targets=$(printf '%s\n' "${files}" | grep -E '^(scripts/|\.github/|justfile$)' | grep -v '^scripts/check\.sh$')
	device=$(printf '%s\n' "${files}" | grep -E '^(feed/[^/]+/[^/]+/(Makefile$|files/)|files/|scripts/config-push\.d/)')
	status=0
	# shellcheck disable=SC2086 # device is a newline-separated list of plain paths
	if grep -nHE '\bjsonfilter\b|(^|[;&|[:space:]])(\.|source)[[:space:]]+[^[:space:]]*jshn\.sh|/etc/opkg\b' ${device}; then
		echo 'device code handles structured data in ucode: no jsonfilter, jshn or /etc/opkg' >&2
		status=1
	fi
	# shellcheck disable=SC2086 # targets is a newline-separated list of plain paths
	if grep -nE '(curl|wget)[^|]*\|[[:space:]]*(sudo[[:space:]]+)?(sh|bash|zsh|patch|git[[:space:]]+(am|apply))\b' ${targets}; then
		echo 'remote content piped into a shell or patch tool' >&2
		status=1
	fi
	# shellcheck disable=SC2086 # targets is a newline-separated list of plain paths
	if grep -nE '(bash|sh)[[:space:]]+<\((curl|wget)' ${targets}; then
		echo 'remote script executed via process substitution' >&2
		status=1
	fi
	# shellcheck disable=SC2086 # targets is a newline-separated list of plain paths
	if grep -nE '\bsed[[:space:]]+(-[a-zA-Z]*i|--in-place)' ${targets}; then
		echo 'in-place sed edit; change upstream files with patches instead' >&2
		status=1
	fi
	return "${status}"
}

# secrets: no secret in the history, nor in the files about to be committed
# (exactly repo_files, so ignored build and tool directories are never scanned).
secrets() {
	gitleaks git --no-banner --redact --log-level warn || return 1
	scratch_dir orbyt-secrets
	printf '%s\n' "${files}" | tar -cf - -T - | tar -xf - -C "${scratch}"
	gitleaks dir --no-banner --redact --log-level warn "${scratch}"
}

nl='
'
# shellcheck disable=SC2016 # the literal lines of the skeleton, not expansions
skeleton_body='set -eu
. "$(dirname -- "$0")/lib/core.sh"'

# complain <message>: report a skeleton violation of ${where}.
complain() {
	printf '%s: %s\n' "${where}" "$*" >&2
	status=1
}

# skeleton: every script follows the skeleton of r4s-build-foundation D12, and
# scripts and just recipes pair up one to one by name; a comment that names
# each of their functions introduces it; an init script names itself and sets
# what rpcd reads where rpcd reads it.
skeleton() {
	status=0
	recipes=$(just --summary)
	for where in scripts/lib/*.sh; do
		name=${where#scripts/lib/}
		name=${name%.sh}
		header=$(sed -n '1,4p' "${where}")
		[ ! -x "${where}" ] || complain "a sourced library module must not be executable"
		case "${header}" in
			"# ${name}: "*"${nl}# Usage: "*) ;;
			*) complain "header must be '# ${name}: <purpose>' and '# Usage: ...'" ;;
		esac
	done
	for where in scripts/*.sh; do
		name=${where#scripts/}
		name=${name%.sh}
		header=$(sed -n '1,3p' "${where}")
		[ -x "${where}" ] || complain "not executable"
		case "${header}" in
			"#!/bin/sh${nl}# ${name}: "*".${nl}# Usage: scripts/${name}.sh"*) ;;
			*) complain "header must be '#!/bin/sh', '# ${name}: <purpose>.' and '# Usage: scripts/${name}.sh ...'" ;;
		esac
		body=$(grep -v '^#' "${where}" | sed -n '1,2p')
		[ "${body}" = "${skeleton_body}" ] || complain "the body must start with:${nl}${skeleton_body}"
		# The modules beyond core, loaded by name on the line after core's alone.
		loads=$(grep -v '^#' "${where}" | grep -n '^[[:space:]]*use ' || true)
		case "${loads}" in
			'' | "3:use "*) ;;
			*) complain "the modules beyond core are loaded with one 'use' line after core's" ;;
		esac
		count=$(printf '%s\n' "${loads}" | grep -c . || true)
		[ "${count}" -le 1 ] ||
			complain "the modules beyond core are loaded with one 'use' line after core's"
		case " ${recipes} " in
			*" ${name} "*) ;;
			*) complain "no just recipe named ${name}" ;;
		esac
	done
	where=justfile
	for recipe in ${recipes}; do
		[ "${recipe}" = default ] || [ -f "scripts/${recipe}.sh" ] ||
			complain "recipe ${recipe} has no script scripts/${recipe}.sh"
	done
	# A function of the scripts and modules: the first line of the comment above
	# it is '# <name> [args]: ...'.
	for where in scripts/*.sh scripts/lib/*.sh; do
		unnamed=$(awk '
			/^[a-z_][a-z0-9_]*\(\) [({]$/ {
				name = substr($0, 1, index($0, "(") - 1)
				if (index(first " ", "# " name " ") != 1 && index(first, "# " name ":") != 1)
					print name
			}
			/^#/ {
				if (first == "")
					first = $0
				next
			}
			{ first = "" }
		' "${where}")
		for name in ${unnamed}; do
			complain "${name}() needs a comment above it that starts '# ${name}', its arguments and what it does"
		done
	done
	# An init script: its name and purpose on the line after the shebang, then
	# START, STOP if it stops at all, and USE_PROCD, where rpcd reads them.
	for where in $(printf '%s\n' "${files}" | grep -E '^(feed|files)/'); do
		shebang=$(sed -n 1p "${where}")
		[ "${shebang}" = '#!/bin/sh /etc/rc.common' ] || continue
		name=${where##*/}
		if [ "${name}" = init ]; then
			name=${where%/files/init}
			name=${name##*/}
		fi
		purpose=$(sed -n 2p "${where}")
		case "${purpose}" in
			"# ${name}: "*) ;;
			*) complain "line 2 must be '# ${name}: <purpose>'" ;;
		esac
		settings=$(awk -v lines="${RC_SETTINGS_LINES}" '
			/^(START|STOP|USE_PROCD)=/ {
				name = substr($0, 1, index($0, "=") - 1)
				order = order " " name
				if (NR > lines)
					late = late " " name
			}
			END {
				if (order != " START USE_PROCD" && order != " START STOP USE_PROCD")
					print "sets" order ", not START, STOP if it stops, and USE_PROCD in that order"
				if (late != "")
					print "sets" late " past line " lines ", where rpcd no longer reads"
			}
		' "${where}")
		[ -z "${settings}" ] || complain "${settings}"
	done
	return "${status}"
}

# quiet <command...>: run a command whose report matters only when it fails.
quiet() {
	report=$("$@" 2>&1) && return 0
	printf '%s\n' "${report}"
	return 1
}

# wanted <name>: whether the check <name> runs (every check when none is named).
wanted() {
	case " ${requested:-${1}} " in
		*" ${1} "*) return 0 ;;
		*) return 1 ;;
	esac
}

failed=
# run <name> <command...>: run a requested check. The command runs in a subshell,
# so the check functions above cannot clobber these variables (POSIX sh has no
# local variables).
run() {
	check=$1
	shift
	# shellcheck disable=SC2310 # its status is case's alone
	wanted "${check}" || return 0
	if ("$@"); then
		printf 'ok    %s\n' "${check}"
	else
		printf 'FAIL  %s\n' "${check}"
		failed="${failed} ${check}"
	fi
}

# skip <name> <why...>: report a requested check this host cannot run.
skip() {
	check=$1
	shift
	# shellcheck disable=SC2310 # its status is case's alone
	wanted "${check}" || return 0
	printf 'skip  %s (%s)\n' "${check}" "$*"
}

# shellcheck disable=SC2086 # file lists are newline-separated plain paths
{
	run shfmt shfmt -d ${shell_files}
	run shellcheck shellcheck ${shell_files}
	run nixfmt nixfmt --check ${nix_files}
	run actionlint actionlint
	# The default audits; .github/zizmor.yml says why one is off.
	run zizmor quiet zizmor --offline --no-progress --quiet .github
	run editorconfig-checker editorconfig-checker ${files}
	run gitleaks secrets
	run forbidden-patterns forbidden_patterns
	run skeleton skeleton
	# The shell library: every script loads what it calls, and no function is dead.
	run modules uv run --directory tests --locked lib-check
	# Every module reads top-down: a function before the first that calls it.
	run order uv run --directory tests --locked order-check
	run marks "${REPO_DIR}/scripts/marks.sh"
	run board-schema uv run --directory tests --locked board-schema
	run ruff-format uv run --directory tests --locked ruff format --check
	run ruff-check uv run --directory tests --locked ruff check
	run ty uv run --directory tests --locked ty check
	# The harness's layers (tests/tach.toml): no import from a layer above.
	run tach uv run --directory tests --locked tach check
	# The LuCI apps' views and the theme's scripts as LuCI loads them.
	run eslint eslint --max-warnings 0 feed/luci
	# The device's ucode, compiled as the router compiles it.
	if command -v ucode >/dev/null 2>&1; then
		run ucode uv run --directory tests --locked ucode-check
	else
		skip ucode "the quality devShell has ucode on Linux alone"
	fi
	# The Rust daemons, at the quality shell's Rust (rust-daemons D6); they build
	# for Linux alone. cargo would look for its clippy subcommand in CARGO_HOME's
	# bin before PATH, where rustup's proxies stand on many hosts: the quality
	# shell's clippy runs straight, as rustfmt does.
	# shellcheck disable=SC2086 # rust_files is a newline-separated list of plain paths
	run rustfmt rustfmt --check --edition "${edition}" ${rust_files}
	if [ "${system}" = Linux ]; then
		run clippy quiet cargo-clippy clippy --manifest-path crates/Cargo.toml --locked --all-targets -- -D warnings
	else
		skip clippy "the Rust daemons build for Linux alone"
	fi
	# Structure only: dangling markers, duplicates, the directory rule.
	run spec-coverage uv run --directory tests --locked spec-coverage --summary
	# Every spec and change, by OpenSpec's strict rules.
	run openspec quiet env OPENSPEC_TELEMETRY=0 openspec validate --all --strict --no-interactive
}

[ -z "${failed}" ] || die "failed:${failed}"
info "checks passed"
