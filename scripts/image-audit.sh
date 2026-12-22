#!/bin/sh
# image-audit: check a built factory image against the base system, datapath and services specs.
# Usage: scripts/image-audit.sh <openwrt-...-factory.img.gz>
# The datapath part is r4s-ebpf-datapath task 1.4: its packages, and an einat
# without libbpf or libelf. The services part: their packages, and no app that
# belongs in a container (qBittorrent, Qt, libtorrent). No image but the ubsan
# profile's holds orbyt-ubsan-probe (toolchain-o3 D5), and that one is not for release.
# Reads the image offline: partition 2 (slot A's root) is extracted with the tree's
# fsck.erofs and the package database is queried with the tree's apk. CI's
# firmware job runs it on each board's factory image, after the build.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use audit seeds

# The packages no image holds, and those every image does.
ABSENT='urngd opkg nginx nginx-ssl nginx-full uwsgi libpcre shortcut-fe natflow lrng upx dae luci-app-dae
qbittorrent qbittorrent-nox libtorrent libtorrent-rasterbar qt6-core qt5-core orbyt-ubsan-probe'
INSTALLED='uhttpd ucode luci-base luci-i18n-base-zh-cn zram-swap bash zsh zsh-plugins
kmod-tcp-bbr3 kmod-tcp-bbr kmod-sched-cake bpftool-minimal
honk sing-box sing-box-dashboard orbyt-proxy luci-app-orbyt-proxy einat luci-app-einat qosify luci-app-qosify
kmod-usb-storage-uas kmod-fs-btrfs btrfs-progs podman crun netavark ksmbd-server
kmod-wireguard tailscale luci-app-tailscale prometheus-node-exporter-ucode
orbyt-data orbyt-containers orbyt-metrics luci-app-orbyt'

[ "$#" -eq 1 ] || usage
image=$1
[ -f "${image}" ] || die "no image ${image}"

require_linux
tree=$(workdir_tree)
ensure_fhs build "$@"

host_bin="${tree}/staging_dir/host/bin"
for tool in fsck.erofs apk; do
	[ -x "${host_bin}/${tool}" ] || die "${host_bin}/${tool} missing; build the tree first"
done

scratch_dir orbyt-audit
disk="${scratch}/disk.img"
root="${scratch}/root"

# The metadata fwtool put after the gzip stream make gzip report "trailing garbage
# ignored" with exit status 2.
status=0
gzip -dc "${image}" >"${disk}" 2>/dev/null || status=$?
[ "${status}" -eq 0 ] || [ "${status}" -eq 2 ] || die "cannot decompress ${image}"

# Slot A's root filesystem is MBR partition 2: an EROFS image followed by the
# overlay area.
table=$(sfdisk -d "${disk}")
start=$(printf '%s\n' "${table}" | awk -F'[=,]' '/img2 /{ gsub(/ /, "", $2); print $2 }')
[ -n "${start}" ] || die "no second partition in ${image}"
dd if="${disk}" of="${scratch}/root.erofs" bs=512 skip="${start}" status=none
"${host_bin}/fsck.erofs" --extract="${root}" "${scratch}/root.erofs" >/dev/null ||
	die "partition 2 is not a readable EROFS image"

"${host_bin}/apk" --root "${root}" --no-network --no-cache list --installed 2>/dev/null |
	sed 's/-[0-9][^ ]* .*//' >"${scratch}/packages"
[ -s "${scratch}/packages" ] || die "could not read the installed package list from the image"

for package in ${ABSENT}; do
	if grep -Fqx -- "${package}" "${scratch}/packages"; then
		audit_fail "package ${package} is installed"
	else
		audit_pass "package ${package} absent"
	fi
done
for package in ${INSTALLED}; do
	audit_expect "package ${package} installed" "package ${package} missing" \
		grep -Fqx -- "${package}" "${scratch}/packages"
done

# LuCI runs as a ucode CGI script under uhttpd (upstream default).
audit_expect "LuCI served by uhttpd through the ucode CGI entry" "LuCI ucode CGI entry /www/cgi-bin/luci missing" \
	grep -qs '^#!.*ucode' "${root}/www/cgi-bin/luci"

packed=$(find "${root}" -type f \( -path '*/bin/*' -o -path '*/sbin/*' -o -path '*/lib/*' \) \
	-exec grep -l 'UPX!' {} + 2>/dev/null || true)
audit_expect "no UPX-packed executables" "UPX-packed files: ${packed}" [ -z "${packed}" ]

# einat uses its aya loader only: no libbpf or libelf behind it.
needed=$(readelf -d "${root}/usr/bin/einat" 2>/dev/null |
	sed -n 's/.*(NEEDED).*\[\(.*\)\]$/\1/p' | paste -sd ' ' -)
case "${needed}" in
	'') audit_fail "einat missing or not a dynamic executable" ;;
	*libbpf* | *libelf*) audit_fail "einat links ${needed}" ;;
	*) audit_pass "einat links neither libbpf nor libelf" ;;
esac

password=$(awk -F: '$1 == "root" { print $2 }' "${root}/etc/shadow")
audit_expect "no preset root password" "root has a password hash" [ -z "${password}" ]

address=$(lan_address)
audit_expect "default LAN address ${address}" "default LAN address is not ${address}" \
	grep -Fqs "${address}" "${root}/etc/board.d/99-lan-ip"

audit_end "the image meets its specs" "the image does not meet its specs"
