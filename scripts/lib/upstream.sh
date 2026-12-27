# upstream: the upstream sources pinned in upstream.lock, fetched and put on
# their pinned commits with the repository's patches applied.
# Usage: use upstream   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"
use tree

LOCK_FILE="${REPO_DIR}/upstream.lock"

# lock_field <name> <field>: field is url, sha or epoch.
lock_field() (
	awk -v name="$1" -v field="$2" '
		/^[[:space:]]*(#|$)/ { next }
		$1 == name {
			if (field == "url") print $2
			else if (field == "sha") print $3
			else if (field == "epoch") print $4
			found = 1
		}
		END { if (!found) exit 1 }
	' "${LOCK_FILE}" || die "upstream.lock has no entry for '$1'"
)

# lock_sha256: the hash of upstream.lock, which names every upstream source.
lock_sha256() (
	sha256 <"${LOCK_FILE}"
)

# lock_names: every source's name, in lock order.
lock_names() (
	awk '/^[[:space:]]*(#|$)/ { next } { print $1 }' "${LOCK_FILE}"
)

# lock_feeds: feed names in lock order (everything except openwrt itself).
lock_feeds() (
	lock_names | awk '$1 != "openwrt"'
)

# fetch_locked <name> <dir>: shallow-fetch the pinned commit of <name> into
# <dir> and check it out if <dir> is newly initialized; leaves an existing
# checkout untouched until patch_tree moves it.
fetch_locked() (
	dir=$2
	url=$(lock_field "$1" url)
	sha=$(lock_field "$1" sha)
	if [ ! -d "${dir}/.git" ]; then
		mkdir -p "${dir}"
		git -C "${dir}" init -q
		git -C "${dir}" remote add origin "${url}"
	fi
	git -C "${dir}" remote set-url origin "${url}"
	if ! git -C "${dir}" cat-file -e "${sha}^{commit}" 2>/dev/null; then
		git -C "${dir}" fetch -q --depth 1 origin "${sha}"
	fi
	git -C "${dir}" rev-parse -q --verify HEAD >/dev/null || move_tree "${dir}" "${sha}"
)

# series_commit <patch dir> <repository> <base>: apply <patch dir>/*.patch onto
# <base> in byte-sorted order using a private git index, leaving the work tree
# untouched. Preserves each patch's author and timestamp with a deterministic
# committer while ignoring user and system gitconfig. Dies naming the first
# patch that fails to apply, noting when it applies in reverse (already upstream).
# shellcheck disable=SC2154 # scratch, which scratch_dir sets
series_commit() (
	LC_ALL=C
	export LC_ALL
	dir=$1 repository=$2 commit=$3
	scratch_dir orbyt-series
	export GIT_INDEX_FILE="${scratch}/index" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
		GIT_COMMITTER_NAME=orbyt GIT_COMMITTER_EMAIL=orbyt@localhost
	git -C "${repository}" read-tree "${commit}"
	for patch in "${dir}"/*.patch; do
		[ -e "${patch}" ] || continue
		name=${patch#"${REPO_DIR}/"}
		git -C "${repository}" mailinfo "${scratch}/message" "${scratch}/diff" \
			<"${patch}" >"${scratch}/info" || die "not a patch: ${name}"
		if ! git -C "${repository}" apply --cached "${scratch}/diff"; then
			git -C "${repository}" apply --cached --reverse --check "${scratch}/diff" 2>/dev/null &&
				die "patch does not apply: ${name}: upstream has its change (it applies in reverse); drop the patch"
			die "patch does not apply: ${name}"
		fi
		tree=$(git -C "${repository}" write-tree)
		author=$(sed -n 's/^Author: //p' "${scratch}/info")
		email=$(sed -n 's/^Email: //p' "${scratch}/info")
		date=$(sed -n 's/^Date: //p' "${scratch}/info")
		subject=$(sed -n 's/^Subject: //p' "${scratch}/info")
		commit=$(
			{
				printf '%s\n\n' "${subject}"
				cat "${scratch}/message"
			} | git stripspace |
				GIT_AUTHOR_NAME=${author} GIT_AUTHOR_EMAIL=${email} \
					GIT_AUTHOR_DATE=${date} GIT_COMMITTER_DATE=${date} \
					git -C "${repository}" commit-tree "${tree}" -p "${commit}"
		)
		info "applied ${name}"
	done
	printf '%s\n' "${commit}"
)

# patch_tree <name> <dir>: put <dir> on the pinned commit of <name> with
# patches/<name>/*.patch applied (series_commit, then move_tree).
patch_tree() (
	sha=$(lock_field "$1" sha)
	commit=$(series_commit "${REPO_DIR}/patches/$1" "$2" "${sha}")
	move_tree "$2" "${commit}"
)
