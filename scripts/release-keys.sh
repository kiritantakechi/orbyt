#!/bin/sh
# release-keys: create release keys and put them where they belong (r4s-release-pipeline D1, D2).
# Usage: scripts/release-keys.sh <directory> [--upload] [--keyring <dir>]   (on the maintainer's workstation)
# Makes the two release keys in <directory>, which must not exist yet and belongs
# on the offline backup medium:
#  - the apk key, EC P-256, which signs package indexes: release-apk.key and its
#    public half release-apk.pem, trusted as etc/apk/keys/orbyt-release-<id>.pem,
#    <id> the first 8 hex digits of the public key's SHA-256; RELEASE_APK_KEY;
#  - the firmware key, Ed25519 in usign's format, which signs images and
#    manifests: release-fw.key and its public half release-fw.pub, trusted as
#    etc/usign/keys/<fingerprint>; RELEASE_FW_KEY.
# The public halves go into orbyt-keyring (feed/utils/orbyt-keyring/files, or
# <dir>), next to any key there already, so that a rotation trusts old and new
# keys until the old are removed. --upload stores the private halves as the
# release-signing environment's secrets named above, and checks that it can
# before any key is made. The private keys are never printed and never enter
# the repository. A run that fails before the keys are in place leaves nothing
# behind.
# OpenSSL alone makes them, so that the quality shell does on Linux and macOS
# alike (release-keys-anywhere D1, D2), with POSIX tools besides.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use github

ENVIRONMENT=release-signing
# The DER prefix of a PKCS#8 Ed25519 private key, which its 32-byte seed
# follows (RFC 8410), as printf's octal escapes.
ED25519_PKCS8='\060\056\002\001\000\060\005\006\003\053\145\160\004\042\004\040'

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: release-keys <directory> [--upload] [--keyring <dir>]"
}

[ "$#" -ge 1 ] || usage
directory=$1
shift
upload=0
keyring="${REPO_DIR}/feed/utils/orbyt-keyring/files"
while [ "$#" -gt 0 ]; do
	case "$1" in
		--upload) upload=1 ;;
		--keyring)
			[ "$#" -ge 2 ] || usage
			keyring=$2
			shift
			;;
		*) usage ;;
	esac
	shift
done
[ ! -e "${directory}" ] || die "${directory} exists already; the keys go into a new directory"
command -v openssl >/dev/null || die "openssl not found; run it in the quality shell (nix develop)"
openssl genpkey -algorithm ed25519 >/dev/null 2>&1 ||
	die "this openssl makes no Ed25519 key; run it in the quality shell (nix develop)"
if [ "${upload}" -eq 1 ]; then
	command -v gh >/dev/null || die "gh not found; run it in the quality shell (nix develop)"
	repository=$(github_repository)
	gh secret list --repo "${repository}" --env "${ENVIRONMENT}" >/dev/null ||
		die "gh cannot reach the ${ENVIRONMENT} environment of ${repository}; sign in as its administrator (gh auth login)"
fi

# apk_key <directory>: make the apk key in <directory>; print where the keyring
# trusts it. The private key is in the SEC1 form OpenWrt's build makes.
apk_key() (
	openssl ecparam -name prime256v1 -genkey -noout -out "$1/release-apk.key"
	openssl pkey -in "$1/release-apk.key" -pubout -out "$1/release-apk.pem"
	id=$(openssl pkey -pubin -in "$1/release-apk.pem" -outform DER | openssl dgst -sha256 -r)
	printf 'etc/apk/keys/orbyt-release-%.8s.pem\n' "${id}"
)

# firmware_key <directory>: make the firmware key in <directory>; print where
# the keyring trusts it. usign -G writes the same (usign's main.c: struct
# seckey, struct pubkey; no passphrase): the private key is "Ed", "BK", 0 KDF
# rounds, a random salt, the first 8 bytes of SHA-512 over the secret key, a
# random fingerprint and the secret key, which is the 32-byte seed and the
# 32-byte public key; the public half is "Ed", the fingerprint and the public
# key. Each file is a comment line and its record in base64. The seed and the
# public key end OpenSSL's DER forms of the key; the seed must give the public
# key back.
firmware_key() (
	parts="$1/.firmware"
	mkdir "${parts}"
	openssl genpkey -algorithm ed25519 -out "${parts}/key.pem"
	openssl pkey -in "${parts}/key.pem" -outform DER | tail -c 32 >"${parts}/seed"
	openssl pkey -in "${parts}/key.pem" -pubout -outform DER | tail -c 32 >"${parts}/public"
	# shellcheck disable=SC2059 # the prefix is printf's octal escapes
	printf "${ED25519_PKCS8}" | cat - "${parts}/seed" |
		openssl pkey -inform DER -pubout -outform DER | tail -c 32 | cmp -s - "${parts}/public" ||
		die "the firmware key's seed does not give its public key"
	cat "${parts}/seed" "${parts}/public" >"${parts}/secret"
	openssl dgst -sha512 -binary -out "${parts}/digest" "${parts}/secret"
	dd if="${parts}/digest" of="${parts}/checksum" bs=8 count=1 2>/dev/null
	openssl rand -out "${parts}/salt" 16
	openssl rand -out "${parts}/fingerprint" 8
	{
		printf 'EdBK\000\000\000\000'
		cat "${parts}/salt" "${parts}/checksum" "${parts}/fingerprint" "${parts}/secret"
	} >"${parts}/private"
	{
		printf 'Ed'
		cat "${parts}/fingerprint" "${parts}/public"
	} >"${parts}/half"
	comment="untrusted comment: Orbyt release key $(date -u +%Y-%m-%d)"
	for record in private:release-fw.key half:release-fw.pub; do
		{
			printf '%s\n' "${comment}"
			openssl base64 -A -in "${parts}/${record%%:*}"
			echo
		} >"$1/${record#*:}"
	done
	id=$(od -A n -t x1 -v "${parts}/fingerprint" | tr -d ' \n')
	rm -rf "${parts}"
	printf 'etc/usign/keys/%s\n' "${id}"
)

complete=0
trusted=
# finish: until the keys are in place (complete), a failure takes everything
# made with it: the directory and the trust anchors put in the keyring
# (trusted).
finish() {
	[ "${complete}" -eq 0 ] || return 0
	rm -rf "${directory}"
	for anchor in ${trusted}; do
		rm -f "${keyring}/${anchor}"
	done
}
trap finish EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

umask 077
mkdir -p "${directory}"
apk_anchor=$(apk_key "${directory}")
firmware_anchor=$(firmware_key "${directory}")

# The public halves, readable by all, as the image holds them.
umask 022
mkdir -p "${keyring}/etc/apk/keys" "${keyring}/etc/usign/keys"
for half in "release-apk.pem:${apk_anchor}" "release-fw.pub:${firmware_anchor}"; do
	trusted="${trusted} ${half#*:}"
	cat "${directory}/${half%%:*}" >"${keyring}/${half#*:}"
done
complete=1
info "public keys added to orbyt-keyring: ${apk_anchor##*/}, ${firmware_anchor##*/}"
info "private keys in ${directory}: back them up offline, then keep them only there"

[ "${upload}" -eq 1 ] || exit 0
for secret in RELEASE_APK_KEY:release-apk.key RELEASE_FW_KEY:release-fw.key; do
	gh secret set "${secret%%:*}" --repo "${repository}" --env "${ENVIRONMENT}" <"${directory}/${secret#*:}" ||
		die "${secret%%:*} not stored; store it with: gh secret set ${secret%%:*} --repo ${repository} --env ${ENVIRONMENT} < ${directory}/${secret#*:}"
done
info "private keys stored in the ${ENVIRONMENT} environment of ${repository}"
