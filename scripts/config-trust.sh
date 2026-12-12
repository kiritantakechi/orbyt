#!/bin/sh
# config-trust: pin a router's SSH host key in the private configuration (release-chain-hardening D6).
# Usage: scripts/config-trust.sh <host>
# config-push talks only to the router whose host key $ORBYT_CONFIG_DIR's
# known_hosts holds, under the name router, whatever address reaches it. This
# asks the router at <host> for its Ed25519 host key, writes it there in place
# of any other, and prints its fingerprint: compare it with the one the router
# shows itself (docs/ops.md) before committing known_hosts. A new router, or
# one flashed anew, has a new key and needs this again.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || die "usage: config-trust <host>"
host=$1
config=${ORBYT_CONFIG_DIR:-}
[ -n "${config}" ] && [ -d "${config}" ] || die "ORBYT_CONFIG_DIR does not name the configuration repository"

scratch_dir orbyt-trust
ssh-keyscan -T 10 -t ed25519 "${host}" 2>/dev/null >"${scratch}/scanned" || true
key=$(awk '$2 == "ssh-ed25519" { print $2 " " $3; exit }' "${scratch}/scanned")
[ -n "${key}" ] || die "${host} offered no Ed25519 host key"
printf 'router %s\n' "${key}" >"${scratch}/known_hosts"
fingerprint=$(ssh-keygen -l -E sha256 -f "${scratch}/known_hosts" | awk '{ print $2 }')
mv "${scratch}/known_hosts" "${config}/known_hosts"
info "the router's host key: ${fingerprint}"
info "compare it with the router's own (docs/ops.md), then commit known_hosts"
