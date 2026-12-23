#!/bin/sh
# fmt: format the files that have a formatter in r4s-build-foundation D12.
# Usage: scripts/fmt.sh [formatter...]   (all formatters when none is named)
# The writing counterpart of the format checks in scripts/check.sh, under the
# same names: shfmt, nixfmt, ruff-format and rustfmt.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use quality

FORMATTERS='shfmt nixfmt ruff-format rustfmt'
formatters=$(chosen formatter "${FORMATTERS}" "$@")

quality_prelude "$@"
shell_files=$(format_files shell)
nix_files=$(format_files nix)
rust_files=$(format_files rust)
edition=$(rust_edition)

# format <name> <command...>: run a requested formatter.
format() {
	name=$1
	shift
	case " ${formatters} " in
		*" ${name} "*) "$@" ;;
		*) ;;
	esac
}

# shellcheck disable=SC2086 # file lists are newline-separated plain paths
{
	format shfmt shfmt -w ${shell_files}
	format nixfmt nixfmt ${nix_files}
	format ruff-format uv run --directory tests --locked ruff format
	format rustfmt rustfmt --edition "${edition}" ${rust_files}
}
info "formatted"
