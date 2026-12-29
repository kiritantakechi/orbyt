# manifest: a build's manifest: the files it lists, their checksums, the facts and
# the compiler flags it records, and the release a signed one names. build.sh,
# drill-base.sh and release-sign.sh write it, and the release scripts read it.
# Usage: use manifest   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# source_commit <repository>: print HEAD commit SHA of <repository>, suffixed
# with -dirty if the working tree has staged, unstaged, or untracked changes.
source_commit() (
	commit=$(git -C "$1" rev-parse HEAD)
	changes=$(git -C "$1" status --porcelain)
	printf '%s\n' "${commit}${changes:+-dirty}"
)

# source_date <repository>: the day of the commit a build ran in, as YYYY-MM-DD in
# UTC: the same for every board, and for a build of the commit made again.
source_date() (
	TZ=UTC0 git -C "$1" log -1 --no-show-signature --date=short-local --format=%cd
)

# manifest_files_check <manifest.json> [label]: fail unless the manifest lists
# files, each by a plain relative path inside its build with a 64-hex sha256.
manifest_files_check() (
	jq -e '
		.files | type == "object" and length > 0 and all(
			to_entries[];
			(.key | test("\\A[A-Za-z0-9._+~-]+(/[A-Za-z0-9._+~-]+)*\\z")
				and (split("/") | all(. != "." and . != "..")))
			and (.value | type == "string" and test("\\A[0-9a-f]{64}\\z")))
	' "$1" >/dev/null || die "${2:-$1} lists a file that is no plain path inside its build, or no sha256 of one"
)

# manifest_provenance_check <manifest.json>: fail unless the manifest's source
# provenance fields have their expected shapes before signing or assembling.
manifest_provenance_check() (
	jq -e '
		type == "object"
		and (.commit | type == "string" and test("\\A[0-9a-f]{40}(-dirty)?\\z"))
		and (.commit_date | type == "string" and test("\\A[0-9]{4}-[0-9]{2}-[0-9]{2}\\z"))
		and (.openwrt_head | type == "string" and test("\\A[0-9a-f]{40}\\z"))
		and (.patches_sha256 | type == "string" and test("\\A[0-9a-f]{64}\\z"))
		and (.upstream_lock_sha256 | type == "string" and test("\\A[0-9a-f]{64}\\z"))
		and (.kernel_version | type == "string"
			and test("\\A[0-9]+\\.[0-9]+\\.[0-9]+([+~-][A-Za-z0-9._+~-]+)?\\z"))
	' "$1" >/dev/null ||
		die "$1 lacks valid source provenance (commit, commit_date, openwrt_head, patches_sha256, upstream_lock_sha256, or kernel_version)"
)

# manifest_write <dir> [<list>]: write <dir>/manifest.json from the JSON object
# on standard input plus the sha256 map of <list> (or all files in <dir> except
# manifest.json), validating before placing the manifest on disk.
# shellcheck disable=SC2154 # scratch, which scratch_dir sets
manifest_write() (
	dir=$1 list=${2:-}
	scratch_dir orbyt-manifest
	cat >"${scratch}/fields.json"
	if [ -n "${list}" ]; then
		[ -s "${list}" ] || die "manifest_write: ${list} names no file"
		hashes=$(cd "${dir}" && xargs sha256sum -- <"${list}")
	else
		raw_hashes=$(cd "${dir}" && find . -type f ! -path ./manifest.json -exec sha256sum -- {} +)
		hashes=$(printf '%s\n' "${raw_hashes}" | sed 's|  \./|  |')
	fi
	case "${hashes}" in
		*\\*) die "a file's name holds a backslash or a line break: ${hashes}" ;;
		*) ;;
	esac
	printf '%s\n' "${hashes}" | LC_ALL=C sort -k 2 | jq -R -n --slurpfile fields "${scratch}/fields.json" '
		$fields[0] + {files: [inputs | capture("^(?<sha>[0-9a-f]+)  (?<path>.+)$") | {(.path): .sha}] | add}
	' >"${scratch}/manifest.json"
	manifest_files_check "${scratch}/manifest.json" "${dir}/manifest.json"
	cp "${scratch}/manifest.json" "${dir}/manifest.json"
)

# manifest_fact <file> <what>: a fact of the build for its manifest, the contents
# of <file>, which the build leaves; a failure naming <what> when the file is
# missing or empty.
manifest_fact() (
	[ -s "$1" ] || die "the build left no $2 in $1"
	cat "$1"
)

# manifest_setting <name>: the value of <name> among the settings on the standard
# input, <name>=<value> or <name>="<value>" and a space apart, as a makefile
# hands them to the build it runs.
manifest_setting() (
	value=$(sed -n "s/^\(.* \)\{0,1\}$1=\"\([^\"]*\)\".*/\2/p; t
		s/^\(.* \)\{0,1\}$1=\([^ ]*\).*/\2/p")
	[ -n "${value}" ] || die "the build's settings hold no $1"
	printf '%s\n' "${value}"
)

# manifest_flags: the compiler flags on the standard input as a manifest records
# them: one space apart, without the maps of the build's paths (-f*-prefix-map=),
# which name the directories of the machine that built it.
manifest_flags() (
	flags=$(tr ' ' '\n' | grep -v -e '-prefix-map=' -e '^$' | paste -sd ' ' -)
	[ -n "${flags}" ] || die "no compiler flags to record"
	printf '%s\n' "${flags}"
)

# release_check <manifest.json>: fail unless the manifest records its signed
# release metadata: channel (stable or candidate) and positive integer sequence.
release_check() (
	jq -e '
		.release | type == "object" and keys == ["channel", "sequence"]
			and (.channel == "stable" or .channel == "candidate")
			and (.sequence | type == "number" and . >= 1 and . == floor)
	' "$1" >/dev/null ||
		die "$1 names no release: a channel, stable or candidate, and a sequence, a whole number from 1"
)

# manifest_checksums <manifest.json> [<pattern>]: the files the manifest lists,
# all or those whose path matches the jq regex, as sha256sum --check reads them.
manifest_checksums() (
	jq -r --arg pattern "${2:-}" '
		.files | to_entries[] | select(.key | test($pattern)) | "\(.value)  \(.key)"
	' "$1"
)

# manifest_verify <manifest.json> <dir> [<pattern>]: fail unless <dir> holds the
# files the manifest lists (manifest_checksums), each matching its sha256.
manifest_verify() (
	checksums=$(manifest_checksums "$1" "${3:-}")
	[ -n "${checksums}" ] || die "the files in $2 are not those $1 lists"
	printf '%s\n' "${checksums}" | (cd "$2" && sha256sum --check --quiet --strict) ||
		die "the files in $2 are not those $1 lists"
)

# manifest_image <manifest.json> <kind>: the path of the one image of <kind>,
# factory or sysupgrade, that the manifest lists; fails when it lists none, or
# more than one.
manifest_image() (
	jq -er --arg kind "$2" '
		[.files | keys[] | select(test("\\Atargets/[^/]+-\($kind)\\.(img|tar)\\.gz\\z"))]
		| select(length == 1) | .[0]
	' "$1" || die "$1 does not list one $2 image"
)

# list_files <dir>: the files in <dir>, by their paths in it, one a line in one
# order.
list_files() (
	cd "$1" && find . -type f | sed 's|^\./||' | LC_ALL=C sort
)

# write_checksums <dir>: write <dir>/SHA256SUMS listing every other file in <dir>.
write_checksums() (
	listed=$(list_files "$1")
	files=$(printf '%s\n' "${listed}" | grep -vFx SHA256SUMS) || die "$1 holds no file to list"
	sums=$(cd "$1" && printf '%s\n' "${files}" | xargs sha256sum --)
	printf '%s\n' "${sums}" >"$1/SHA256SUMS"
)
