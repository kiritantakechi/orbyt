#!/bin/sh
# toolchain-pack: pack the built host tools and the toolchain of every language into a tarball.
# Usage: scripts/toolchain-pack.sh <archive.tar.zst>
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || usage
archive=$1

require_linux
tree=$(workdir_tree)
ensure_fhs build "$@"

# The archive where the caller named it, as toolchain-unpack reads it: the
# directory changes below (release-integrity D8).
case "${archive}" in
	/*) ;;
	*) archive="${PWD}/${archive}" ;;
esac
cd "${tree}"
# The toolchain the tree is configured for, as toolchain-build leaves it; not a
# directory another configuration left.
toolchain_dir=$(make -s val.TOOLCHAIN_DIR)
toolchain="staging_dir/${toolchain_dir##*/}"
# Without its compile stamp, make world rebuilds the toolchain (toolchain-build).
[ -f "${toolchain}/stamp/.toolchain_compile" ] ||
	die "the toolchain has no compile stamp; build it with toolchain-build"
# Of the build directories of the host tools and the host packages, only the stamps
# that tell make they are built: their empty dot files (.prepared*, .configured,
# .built*). Nothing reads the rest, several GB, once they are installed: Rust and
# the other tools in staging_dir/host, Go in staging_dir/hostpkg. Nor does
# anything read cargo's home there, the crates of the tools written in Rust.
scratch_dir orbyt-toolchain-pack
stamps="${scratch}/stamps"
find build_dir/host build_dir/hostpkg -mindepth 2 -maxdepth 2 -type f -name '.*' -size 0 >"${stamps}"
tar -I 'zstd -T0 -3' -cf "${archive}" --exclude=staging_dir/hostpkg/cargo \
	"${toolchain}" staging_dir/host staging_dir/hostpkg -T "${stamps}"
ls -lh "${archive}"
