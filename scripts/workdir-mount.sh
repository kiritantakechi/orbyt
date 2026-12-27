#!/bin/sh
# workdir-mount: loop-mount the ext4 build volume inside the Linux VM.
# Usage: scripts/workdir-mount.sh [--format [--owner <user>]] [image] [mountpoint]   (as root)
# Mounts the sparse ext4 image file (stored on an external SSD and named by
# [image] or ORBYT_WORKDIR_IMAGE) at [mountpoint] (default /mnt/orbyt).
# Mounting an already-mounted path is a no-op. --format initializes an empty
# image file once (never overwriting an existing filesystem) and assigns root
# directory ownership to --owner, sudo's invoking user, or the checkout owner.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

format=0
owner=
while [ "$#" -gt 0 ]; do
	case "$1" in
		--format) format=1 ;;
		--owner)
			[ "$#" -ge 2 ] || usage
			user=$(id -u "$2") || die "no user $2"
			group=$(id -g "$2")
			owner=${user}:${group}
			shift
			;;
		-*) usage ;;
		*) break ;;
	esac
	shift
done
[ "$#" -le 2 ] || usage
if [ "${format}" -eq 0 ] && [ -n "${owner}" ]; then
	usage
fi
image=${1:-${ORBYT_WORKDIR_IMAGE:-}}
mountpoint=${2:-/mnt/orbyt}

[ -n "${image}" ] || die "no image named, and ORBYT_WORKDIR_IMAGE is not set"

require_linux
require_root
[ -f "${image}" ] || die "image not found: ${image} (is the SSD connected?)"

if findmnt -rn --mountpoint "${mountpoint}" >/dev/null 2>&1; then
	info "${mountpoint} is already mounted"
	exit 0
fi

fstype=$(blkid -o value -s TYPE "${image}" 2>/dev/null || true)
created=0
if [ -z "${fstype}" ]; then
	[ "${format}" -eq 1 ] || die "${image} has no filesystem; rerun with --format to create one"
	[ -n "${owner}" ] || owner=${SUDO_UID:+${SUDO_UID}:${SUDO_GID:-0}}
	[ -n "${owner}" ] || owner=$(stat -c %u:%g "${REPO_DIR}")
	[ "${owner%%:*}" -ne 0 ] || die "cannot tell whose the volume is; rerun with --owner <user>"
	# Lazy init and no discard: the backing file lives on HFS+, which cannot punch holes.
	mkfs.ext4 -q -L orbytwork -m 0 -E lazy_itable_init=1,lazy_journal_init=1,nodiscard "${image}"
	fstype=ext4
	created=1
fi
[ "${fstype}" = ext4 ] || die "${image} contains ${fstype}, expected ext4"

mkdir -p "${mountpoint}"
mount -o loop,noatime "${image}" "${mountpoint}"
# Direct I/O: the image already sits in the host's page cache, so the loop
# device reads and writes it without keeping a second copy in this system's.
loop=$(findmnt -rno SOURCE --mountpoint "${mountpoint}")
losetup --direct-io=on "${loop}"
[ "${created}" -eq 0 ] || chown "${owner}" "${mountpoint}"
info "mounted ${image} on ${mountpoint}"
