#!/bin/sh
# release-sign: sign the outputs of one build for release (r4s-release-pipeline D2).
# Usage: scripts/release-sign.sh <build> <signed> --board <board> --channel stable|candidate
#        --sequence <n> --apk-key <file> --fw-key <file> [--keyring <dir>]
# Runs with the pinned signing tools only (nix run .#sign-tools -- ...), never in
# a job that builds. <build> is the unsigned output of one build of <board>, a
# board of boards/: manifest.json, which must name that board, and the files it
# lists (release-integrity D2). <signed> receives it signed, the listed files
# and nothing else:
#  - every listed file must be a plain path inside <build> and match its sha256
#    in manifest.json, or nothing is signed;
#  - every package index is signed with the apk key, its build key's signature
#    dropped;
#  - every image with fwtool metadata gets a ucert chain in its trailer, a usign
#    signature under a certificate of the firmware key, as SIGN_FIRMWARE would;
#  - every signature is checked against <keyring> (default: orbyt-keyring's files,
#    what the release image trusts), so a key no device trusts fails here;
#  - manifest.json gets the signed files' sha256 and the release it is signed
#    as, its channel and sequence (release-chain-hardening D5), and is signed
#    with the firmware key (manifest.json.sig); SHA256SUMS lists every file.
# A router takes a release of its own channel (a candidate only when it asks
# for candidates) and never one older than its current release: the sequence
# grows with every release, as CI's run number does.
# The same script signs releases with the production keys and, in the tests,
# anything with keys made for the test.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use boards manifest

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: release-sign <build> <signed> --board <board> --channel stable|candidate --sequence <n> --apk-key <file> --fw-key <file> [--keyring <dir>]"
}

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
[ -n "${board}" ] && [ -n "${channel}" ] && [ -n "${sequence}" ] &&
	[ -n "${apk_key}" ] && [ -n "${fw_key}" ] || usage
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
# apk reads its keys directory relative to its root, /.
keyring=$(realpath "${keyring}")
apk_keys="${keyring}/etc/apk/keys"
fw_keys="${keyring}/etc/usign/keys"

scratch_dir orbyt-sign

manifest_checksums "${manifest}" >"${scratch}/expected"
(cd "${build}" && sha256sum --check --quiet --strict "${scratch}/expected") ||
	die "artifacts do not match manifest.json; nothing signed"
info "every artifact matches manifest.json"

fw_id=$(usign -F -s "${fw_key}")
[ -f "${fw_keys}/${fw_id}" ] || die "firmware key ${fw_id} is not in ${fw_keys}"
ucert -I -c "${scratch}/fw.ucert" -p "${fw_keys}/${fw_id}" -s "${fw_key}" ||
	die "cannot issue a certificate for firmware key ${fw_id}"

jq -r '.files | keys[]' "${manifest}" >"${scratch}/files"
while IFS= read -r file; do
	mkdir -p "$(dirname -- "${signed}/${file}")"
	cp -- "${build}/${file}" "${signed}/${file}"
done <"${scratch}/files"

# sign_image <file>: a usign signature under the key's certificate, in the
# fwtool trailer. ucert -A reports failure after appending (it returns the
# write's true), so the verification below is what decides.
sign_image() {
	usign -S -m "$1" -s "${fw_key}" -x "${scratch}/image.sig"
	cp "${scratch}/fw.ucert" "${scratch}/image.ucert"
	ucert -A -c "${scratch}/image.ucert" -x "${scratch}/image.sig" || true
	fwtool -S "${scratch}/image.ucert" "$1"
}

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
		*)
			fwtool -q -i /dev/null "${path}" 2>/dev/null || continue
			sign_image "${path}"
			# The chain against the firmware keys, as sysupgrade checks it
			# (fwtool_check_signature).
			rm -f "${scratch}/check.ucert"
			fwtool -q -s "${scratch}/check.ucert" "${path}" || die "${file} has no signature"
			fwtool -q -T -s /dev/null "${path}" |
				ucert -V -q -m - -c "${scratch}/check.ucert" -P "${fw_keys}" ||
				die "${file} does not verify with ${fw_keys}"
			info "signed ${file}"
			;;
	esac
done <"${scratch}/files"

# The manifest with the signed files' hashes and the release, signed; SHA256SUMS
# of everything.
jq --arg channel "${channel}" --argjson sequence "${sequence}" \
	'. + {release: {channel: $channel, sequence: $sequence}}' "${manifest}" >"${scratch}/fields.json"
manifest_write "${signed}" "${scratch}/files" <"${scratch}/fields.json"
release_check "${signed}/manifest.json"
usign -S -m "${signed}/manifest.json" -s "${fw_key}" -x "${signed}/manifest.json.sig"
usign -V -q -m "${signed}/manifest.json" -P "${fw_keys}" ||
	die "manifest.json does not verify with ${fw_keys}"
(cd "${signed}" && find . -type f | sed 's|^\./||' | LC_ALL=C sort | xargs sha256sum) >"${scratch}/sums"
mv "${scratch}/sums" "${signed}/SHA256SUMS"
info "signed release in ${signed}"
