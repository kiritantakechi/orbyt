# image-logs: the source package and the build log directory (under logs/) of
# every package of an image's manifest, from OpenWrt's package metadata
# (tmp/.packageinfo); the two files are its arguments, in that order
# (scripts/lib/warnings.sh: image_logs).

FILENAME == ARGV[1] { if ($2 == "-" && $1 != "kernel") wanted[$1] = 1; next }

# installed(): the name the package is installed under, its ABI version after
# it, as OpenWrt names it (FormatABISuffix) and stale-packages.awk reads it: a
# dash between them when the name ends in a digit, and never a version for a
# kernel module.
function installed() {
	if (abi == "" || name ~ /^kmod-/) return name
	return name (name ~ /[0-9]$/ ? "-" : "") abi
}

# found(): the package read so far, and nothing read of the next. A source's
# default variant is, as OpenWrt picks it (package-metadata.pl), that of the
# package marked so, else its first.
function found(    package) {
	package = installed()
	if (package in wanted) {
		shipped[package] = dir
		if (variant != "") { variants[dir] = variants[dir] " " variant; of[package] = variant }
	}
	if (variant != "" && (marked || !(dir in fallback))) fallback[dir] = variant
	name = abi = variant = ""
	marked = 0
}

/^Source-Makefile: / { found(); dir = $2; sub(/\/Makefile$/, "", dir); next }
/^Package: / { found(); name = $2; next }
/^ABI-Version: / { abi = $2; next }
/^Build-Variant: / { variant = $2; next }
/^Default-Variant: / { marked = 1; next }

END {
	found()
	for (package in wanted) {
		if (!(package in shipped)) {
			print "no package metadata for " package > "/dev/stderr"
			failed = 1
			continue
		}
		dir = shipped[package]
		source = dir
		sub(/.*\//, "", source)
		if (package in of) built = of[package]
		else if (dir in variants) built = variants[dir]
		else built = fallback[dir]
		n = split(built, list)
		if (n == 0) print source "\t" dir | "LC_ALL=C sort -u"
		for (i = 1; i <= n; i++) print source "\t" dir "/" list[i] | "LC_ALL=C sort -u"
	}
	close("LC_ALL=C sort -u")
	exit (failed ? 1 : 0)
}
