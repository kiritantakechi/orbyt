#!/bin/sh
# marks: check the packet marks the configuration templates use against config/marks.tsv.
# Usage: scripts/marks.sh [dir...]   (default: files feed)
# Verifies that no bit in config/marks.tsv is assigned to multiple owners, and
# that every packet mark referenced under feed/*/<owner>/ (or files/ for the
# rootfs overlay) falls strictly within that owner's registered bitmasks.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use audit

[ "$#" -gt 0 ] || set -- "${REPO_DIR}/files" "${REPO_DIR}/feed"

# owner_of <path>: the package a template belongs to.
owner_of() (
	case "/$1" in
		*/feed/*/*/*)
			package="/$1"
			package=${package#*/feed/*/}
			printf '%s\n' "${package%%/*}"
			;;
		*) echo files ;;
	esac
)

# One "mask owner" per well-formed row of the table (four fields, the mask as 0x and
# eight hexadecimal digits), and one "path mark" per hexadecimal value on a template
# line that mentions a mark.
rows=$(awk -F'\t' '
	NR == 1 { next }
	NF == 4 && length($1) == 10 && $1 ~ /^0x[0-9a-f]+$/ { print $1, $2; next }
	{ printf "config/marks.tsv:%d: want mask, owner, purpose and source, the mask as 0x%%08x\n", NR > "/dev/stderr"; bad = 1 }
	END { exit (bad ? 1 : 0) }
' "${REPO_DIR}/config/marks.tsv") || die "config/marks.tsv is no table of masks"
# grep exits 1 when a directory contains no marks, and 2 on an unreadable path.
found=$(grep -rHoiE 'mark[^0-9]*0x[0-9a-f]+' "$@") || [ "$?" -eq 1 ] ||
	die "cannot read every template under $*"
marks=$(printf '%s\n' "${found}" | sed -E 's/^([^:]+):.*(0x[0-9a-fA-F]+)$/\1 \2/')

set -f
IFS='
'
seen=
for row in ${rows}; do
	for earlier in ${seen}; do
		[ "$((${row%% *} & ${earlier%% *}))" -eq 0 ] ||
			audit_fail "config/marks.tsv: ${row%% *} (${row#* }) overlaps ${earlier%% *} (${earlier#* })"
	done
	seen="${seen}${row}${IFS}"
done

for found in ${marks}; do
	path=${found%% *}
	mark=${found#* }
	owner=$(owner_of "${path}")
	registered=0
	for row in ${rows}; do
		mask=${row%% *}
		[ "$((mark & mask))" -ne 0 ] || continue
		registered=$((registered | mask))
		[ "${row#* }" = "${owner}" ] ||
			audit_fail "${path#"${REPO_DIR}"/}: mark ${mark} (${owner}) overlaps ${mask} (${row#* })"
	done
	[ "$((mark & ~registered))" -eq 0 ] ||
		audit_fail "${path#"${REPO_DIR}"/}: mark ${mark} (${owner}) is not in config/marks.tsv"
done

audit_end "every mark is its owner's" "the marks are not as config/marks.tsv gives them"
