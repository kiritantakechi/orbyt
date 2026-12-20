#!/bin/sh
# config-init: create the private configuration repository (r4s-release-pipeline D6).
# Usage: scripts/config-init.sh <directory>
# The repository config-push reads ($ORBYT_CONFIG_DIR), made from config-init.d:
# .sops.yaml naming the age recipient, secrets/secrets.enc.yaml (credentials,
# encrypted), proxy/*.toml.enc (the proxy's model, encrypted: its subscriptions,
# nodes and API token are secrets; proxy.toml.enc starts as the image's
# template, PROXY_TEMPLATE), uci/*.uci.tmpl (uci batches, filled in from the
# secrets at push time) and pods/ (Pod declarations). The age key comes from
# where sops looks for it, and is created there if missing, post-quantum:
# $SOPS_AGE_KEY_FILE, else sops/age/keys.txt in $XDG_CONFIG_HOME, else in
# ~/Library/Application Support on macOS and ~/.config elsewhere. Back it up
# offline (docs/ops.md), as nothing decrypts the secrets without it.
# Nothing is committed in plain text.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || die "usage: config-init <directory>"
repo=$1
skeleton="$(dirname -- "$0")/config-init.d"
PROXY_TEMPLATE="${REPO_DIR}/feed/utils/orbyt-daemons/files/orbyt-proxy/etc/orbyt-proxy/proxy.toml"
[ ! -e "${repo}" ] || die "${repo} exists already"
system=$(uname -s)
if [ -n "${SOPS_AGE_KEY_FILE:-}" ]; then
	key=${SOPS_AGE_KEY_FILE}
elif [ -n "${XDG_CONFIG_HOME:-}" ]; then
	key=${XDG_CONFIG_HOME}/sops/age/keys.txt
elif [ "${system}" = Darwin ]; then
	key="${HOME}/Library/Application Support/sops/age/keys.txt"
else
	key=${HOME}/.config/sops/age/keys.txt
fi
if [ ! -f "${key}" ]; then
	mkdir -p "$(dirname -- "${key}")"
	# -pq by name: age 1.3 makes an X25519 key without it (age-post-quantum D1)
	(umask 077 && age-keygen -pq -o "${key}" 2>/dev/null)
	info "new age key in ${key}: back it up offline (docs/ops.md)"
fi
# The recipient of the file's first post-quantum key; of its first key when it
# holds none, named as a key to move (age-post-quantum D2).
recipients=$(age-keygen -y "${key}")
recipient=$(printf '%s\n' "${recipients}" | awk '/^age1pq1/ { print; exit }')
if [ -z "${recipient}" ]; then
	recipient=$(printf '%s\n' "${recipients}" | awk 'NR == 1')
	info "${key} holds no post-quantum key: the secrets are encrypted to X25519 alone until they move to one (docs/ops.md)"
fi

mkdir -p "${repo}/pods" "${repo}/proxy"
cp -R "${skeleton}/secrets" "${skeleton}/uci" "${repo}/"
cp "${PROXY_TEMPLATE}" "${repo}/proxy/proxy.toml"
cp "${skeleton}/gitignore" "${repo}/.gitignore"
sed "s/@recipient@/${recipient}/" "${skeleton}/sops.yaml" >"${repo}/.sops.yaml"
touch "${repo}/pods/.keep"

# encrypt <plain> <encrypted>: the skeleton's plain file becomes its encrypted
# self, for the recipient .sops.yaml names.
encrypt() {
	(cd "${repo}" && sops encrypt --filename-override "$2" /dev/stdin) <"${repo}/$1" >"${repo}/$2"
	rm "${repo}/$1"
}
encrypt secrets/secrets.yaml secrets/secrets.enc.yaml
encrypt proxy/proxy.toml proxy/proxy.toml.enc

git -C "${repo}" init -q
git -C "${repo}" add -A
git -C "${repo}" -c user.name=orbyt -c user.email=orbyt@localhost commit -q -m "orbyt-config: skeleton"
info "private configuration repository in ${repo}; edit with: sops ${repo}/secrets/secrets.enc.yaml"
