#!/bin/sh
# config-trust: pin a router's SSH host key in the private configuration.
# Usage: scripts/config-trust.sh <host>
# Scans <host> for its Ed25519 SSH host key, writes it to $ORBYT_CONFIG_DIR's
# known_hosts under the alias `router`, and prints its SHA-256 fingerprint for
# out-of-band verification against the router (docs/ops.md) before committing.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || usage
case "$1" in
	-* | '') usage ;;
	*) ;;
esac
host=$1
config=${ORBYT_CONFIG_DIR:-}
if [ -z "${config}" ] || [ ! -d "${config}" ]; then
	die "ORBYT_CONFIG_DIR does not name the configuration repository"
fi

scratch_dir orbyt-trust
ssh-keyscan -T 10 -t ed25519 -- "${host}" 2>/dev/null >"${scratch}/scanned" || true
key=$(awk '$2 == "ssh-ed25519" { print $2 " " $3; exit }' "${scratch}/scanned")
[ -n "${key}" ] || die "${host} offered no Ed25519 host key"
printf 'router %s\n' "${key}" >"${scratch}/known_hosts"
listed=$(ssh-keygen -l -E sha256 -f "${scratch}/known_hosts")
fingerprint=$(printf '%s\n' "${listed}" | awk '{ print $2 }')
[ -n "${fingerprint}" ] || die "cannot read fingerprint of ${host}'s Ed25519 host key"
mv "${scratch}/known_hosts" "${config}/known_hosts"
info "the router's host key: ${fingerprint}"
info "compare it with the router's own (docs/ops.md), then commit known_hosts"
