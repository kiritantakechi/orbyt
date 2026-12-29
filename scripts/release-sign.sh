#!/bin/sh
# release-sign: sign the outputs of one build for release.
# Usage: scripts/release-sign.sh <build> <signed> --board <board> --channel <channel> --sequence <n> --apk-key <file> --fw-key <file> [--keyring <dir>]
# Runs exclusively with pinned host signing tools (`nix run .#sign-tools -- ...`),
# never inside a build environment. Verifies <build> against its manifest.json
# for <board> and writes only the manifest-listed files into <signed>:
#  - verifies every listed path is plain and matches its sha256 before signing;
#  - signs every packages.adb index with --apk-key, stripping ephemeral build signatures;
#  - appends a ucert certificate chain and usign signature under --fw-key to the
#    sysupgrade image's fwtool trailer (requiring valid fwtool metadata);
#  - preserves the factory image unchanged, covered by the signed manifest;
#  - verifies all signatures against <keyring> (defaulting to orbyt-keyring);
#  - updates manifest.json with post-signing digests and {channel, sequence},
#    signs manifest.json.sig with --fw-key, and writes SHA256SUMS.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards manifest

[ "$#" -ge 2 ] || usage
build=$1
signed=$2
shift 2
board=
channel=
sequence=
apk_key=
fw_key=
keyring="${REPO_DIR}/feed/utils/orbyt-keyring/files"
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--board) board=$2 ;;
		--channel) channel=$2 ;;
		--sequence) sequence=$2 ;;
		--apk-key) apk_key=$2 ;;
		--fw-key) fw_key=$2 ;;
		--keyring) keyring=$2 ;;
		*) usage ;;
	esac
	shift 2
done
if [ -z "${board}" ] || [ -z "${channel}" ] || [ -z "${sequence}" ] ||
	[ -z "${apk_key}" ] || [ -z "${fw_key}" ]; then
	usage
fi
require_board "${board}"
case "${channel}" in
	stable | candidate) ;;
	*) die "the channel is stable or candidate, not ${channel}" ;;
esac
case "${sequence}" in
	'' | 0* | *[!0-9]*) die "the sequence is a whole number from 1, not ${sequence}" ;;
	*) ;;
esac
manifest="${build}/manifest.json"
[ -f "${manifest}" ] || die "no manifest.json in ${build}"
jq -e --arg board "${board}" '.board == $board' "${manifest}" >/dev/null ||
	die "the manifest of ${board}'s build names another board"
[ ! -e "${signed}" ] || die "${signed} exists already"
manifest_files_check "${manifest}"
manifest_provenance_check "${manifest}"
[ -d "${keyring}" ] || die "no keyring directory ${keyring}"
# apk resolves --keys-dir relative to --root (/), requiring an absolute path.
keyring=$(realpath "${keyring}")
apk_keys="${keyring}/etc/apk/keys"
fw_keys="${keyring}/etc/usign/keys"

complete=0
# clean_incomplete: remove partially signed output directory on failure.
clean_incomplete() {
	[ "${complete}" -eq 0 ] || return 0
	rm -rf -- "${signed}"
}
scratch_dir orbyt-sign clean_incomplete

manifest_verify "${manifest}" "${build}"
info "every artifact is the one manifest.json lists"

manifest_image "${manifest}" factory >/dev/null
upgrade=$(manifest_image "${manifest}" sysupgrade)
fwtool -q -i /dev/null "${build}/${upgrade}" ||
	die "${upgrade} has no metadata, without which no router takes it"

fw_id=$(usign -F -s "${fw_key}")
[ -f "${fw_keys}/${fw_id}" ] || die "firmware key ${fw_id} is not in ${fw_keys}"
ucert -I -c "${scratch}/fw.ucert" -p "${fw_keys}/${fw_id}" -s "${fw_key}" ||
	die "cannot issue a certificate for firmware key ${fw_id}"

jq -r '.files | keys[]' "${manifest}" >"${scratch}/files"
while IFS= read -r file; do
	mkdir -p "$(dirname -- "${signed}/${file}")"
	cp -- "${build}/${file}" "${signed}/${file}"
done <"${scratch}/files"

# sign_image <file>: append a usign signature under the key's ucert certificate
# to the fwtool trailer; verification below is authoritative (ucert -A returns
# non-zero despite writing).
sign_image() (
	usign -S -m "$1" -s "${fw_key}" -x "${scratch}/image.sig"
	cp "${scratch}/fw.ucert" "${scratch}/image.ucert"
	ucert -A -c "${scratch}/image.ucert" -x "${scratch}/image.sig" || true
	fwtool -S "${scratch}/image.ucert" "$1"
)

while IFS= read -r file; do
	path="${signed}/${file}"
	case "${file}" in
		*/packages.adb)
			apk --allow-untrusted --sign-key "${apk_key}" adbsign --reset-signatures "${path}" ||
				die "cannot sign ${file}"
			apk --keys-dir "${apk_keys}" verify "${path}" >/dev/null ||
				die "${file} does not verify with ${apk_keys}"
			info "signed ${file}"
			;;
		"${upgrade}")
			sign_image "${path}"
			# Verify the ucert chain against fw_keys as sysupgrade's fwtool_check_signature does.
			rm -f "${scratch}/check.ucert"
			fwtool -q -s "${scratch}/check.ucert" "${path}" || die "${file} has no signature"
			fwtool -q -T -s /dev/null "${path}" |
				ucert -V -q -m - -c "${scratch}/check.ucert" -P "${fw_keys}" ||
				die "${file} does not verify with ${fw_keys}"
			info "signed ${file}"
			;;
		*) ;;
	esac
done <"${scratch}/files"

jq --arg channel "${channel}" --argjson sequence "${sequence}" \
	'. + {release: {channel: $channel, sequence: $sequence}}' "${manifest}" >"${scratch}/fields.json"
manifest_write "${signed}" "${scratch}/files" <"${scratch}/fields.json"
release_check "${signed}/manifest.json"
usign -S -m "${signed}/manifest.json" -s "${fw_key}" -x "${signed}/manifest.json.sig"
usign -V -q -m "${signed}/manifest.json" -P "${fw_keys}" ||
	die "manifest.json does not verify with ${fw_keys}"
write_checksums "${signed}"
complete=1
info "signed release in ${signed}"
