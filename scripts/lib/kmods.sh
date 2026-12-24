# kmods: the kernel modules' packages a build makes with nothing in them.
# Usage: use kmods   (POSIX sh; sourced)
# shellcheck shell=sh
: "${REPO_DIR:?load scripts/lib/core.sh first}"

# empty_kmods <config> <packageinfo> <kernel config>: the option lines of the
# configuration that select a kernel module of which the built kernel has nothing
# (empty-kmods.awk). OpenWrt packs such a module as an empty package, which
# installs like any other.
empty_kmods() (
	LC_ALL=C awk -f "${REPO_DIR}/scripts/lib/empty-kmods.awk" "$3" "$2" "$1"
)
