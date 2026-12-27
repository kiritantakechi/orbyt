#!/bin/sh
# config-init: create the private configuration repository.
# Usage: scripts/config-init.sh <directory>
# Scaffolds the repository read by config-push ($ORBYT_CONFIG_DIR) from
# config-init.d: .sops.yaml naming the age recipient, secrets/secrets.enc.yaml,
# proxy/*.toml.enc (seeded from the image's default proxy model),
# uci/*.uci.tmpl, and pods/. Uses the age key from $SOPS_AGE_KEY_FILE,
# $XDG_CONFIG_HOME/sops/age/keys.txt, ~/Library/Application Support/sops/age/keys.txt
# on macOS, or ~/.config/sops/age/keys.txt elsewhere, generating a post-quantum
# key there if none exists. Back the key up offline (docs/ops.md).
# Plaintext secrets are never written into the target repository.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"

[ "$#" -eq 1 ] || usage
case "$1" in
	-* | '') usage ;;
	*) ;;
esac
repo=$1
skeleton="$(dirname -- "$0")/config-init.d"
PROXY_MODEL="${REPO_DIR}/feed/utils/orbyt-daemons/files/orbyt-proxy/usr/share/orbyt-proxy"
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
	# Explicit -pq flag: age 1.3 generates an X25519 key without it.
	(umask 077 && age-keygen -pq -o "${key}.tmp" 2>/dev/null && mv "${key}.tmp" "${key}") || {
		rm -f -- "${key}.tmp"
		die "cannot generate age key in ${key}"
	}
	info "new age key in ${key}: back it up offline (docs/ops.md)"
fi
recipients=$(age-keygen -y "${key}")
recipient=$(printf '%s\n' "${recipients}" | awk '/^age1pq1/ { print; exit }')
[ -n "${recipient}" ] ||
	die "${key} holds no post-quantum key: make one beside it with age-keygen -pq -o, and append its lines (docs/ops.md)"

complete=0
# finish: remove partially created repository directory if initialization fails.
finish() {
	[ "${complete}" -eq 0 ] || return 0
	rm -rf -- "${repo}"
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "${repo}/pods" "${repo}/proxy" "${repo}/secrets"
cp -R "${skeleton}/uci" "${repo}/"
cp "${skeleton}/gitignore" "${repo}/.gitignore"
sed "s/@recipient@/${recipient}/" "${skeleton}/sops.yaml" >"${repo}/.sops.yaml"
touch "${repo}/pods/.keep"

# encrypt <source> <encrypted>: encrypt <source> directly into <repo>/<encrypted>
# using the recipient configured in .sops.yaml.
encrypt() (
	(cd "${repo}" && sops encrypt --filename-override "$2" /dev/stdin) <"$1" >"${repo}/$2"
)
encrypt "${skeleton}/secrets/secrets.yaml" secrets/secrets.enc.yaml
for part in "${PROXY_MODEL}"/*.toml; do
	encrypt "${part}" "proxy/${part##*/}.enc"
done

git -C "${repo}" init -q
git -C "${repo}" add -A
git -C "${repo}" -c user.name=orbyt -c user.email=orbyt@localhost -c commit.gpgsign=false \
	commit -q -m "orbyt-config: skeleton"
complete=1
info "private configuration repository in ${repo}; edit with: sops ${repo}/secrets/secrets.enc.yaml"
