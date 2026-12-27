#!/bin/sh
# sandbox-prepare: open the host kernel's PPP and WireGuard to the test sandbox.
# Usage: scripts/sandbox-prepare.sh   (as root; again after each VM restart)
# Loads ppp_generic, ppp_async, and wireguard and grants world read/write on
# /dev/ppp so the emulated ISP (pppd) and WireGuard peers can operate inside
# unprivileged user and network namespaces (creating PPP units still requires
# CAP_NET_ADMIN within the target network namespace). Idempotent across runs.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 0 ] || usage
require_linux
require_root

modprobe -a ppp_generic ppp_async wireguard ||
	die "the kernel lacks one of the modules ppp_generic, ppp_async and wireguard"
chmod 0666 /dev/ppp
info "/dev/ppp and WireGuard are open to the test sandbox"
