#!/bin/sh
# config-push: push the private configuration to a router (r4s-release-pipeline D6).
# Usage: scripts/config-push.sh <host> [--identity <key>]
# Reads $ORBYT_CONFIG_DIR, config-init's repository. Its secrets are decrypted
# with sops into a temporary directory, which goes when the push ends; the uci
# templates are filled in from them. Each service's new files:
#   network, ... (one per uci/<config>.uci.tmpl)   uci batches
#   honk       honk/*.dae.enc, without lan_interface, wan_interface or data_dir
#              (the firmware's), its native API in token mode alone and never
#              writing the configuration (honk-datapath D8)
#   tailscale  the auth key and the login's options (secrets: tailscale.auth_key,
#              tailscale.login_server)
#   smb        the share users (secrets: smb.users)
#   pods       pods/*.yaml.enc, decrypted, and their .options
# Everything is validated before the router changes: what reaches the router's
# shell or its accounts here (the Tailscale login server, the share users'
# names and passwords), honk's configuration by honk's own check of the entry
# its service would run, on the router, and every uci batch on a copy of its
# configuration. Then each service whose files changed since its last push (a
# hash on the router) is written, reloaded and checked, and put back as it was
# if it does not come back, which fails the push: the network's first, honk's
# next, then the others. SSH authenticates with a key only (--identity, or the
# agent's), and only a router whose host key is the one the repository's
# known_hosts holds (config-trust) is talked to: a password is never tried, and
# the workstation's own known hosts and settings count for neither
# (release-chain-hardening D6). The files are root's alone here and on the
# router, the decrypted ones in the system's temporary directory, never on a
# work volume, and the router's copy goes however the push ends
# (device-integrity D8).
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use seeds
umask 077

# usage: fail, naming the arguments the script takes.
usage() {
	die "usage: config-push <host> [--identity <key>]"
}

[ "$#" -ge 1 ] || usage
host=$1
shift
identity=
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--identity) identity=$2 ;;
		*) usage ;;
	esac
	shift 2
done
config=${ORBYT_CONFIG_DIR:-}
[ -n "${config}" ] && [ -d "${config}" ] || die "ORBYT_CONFIG_DIR does not name the configuration repository"
known_hosts="${config}/known_hosts"
[ -s "${known_hosts}" ] ||
	die "${known_hosts} holds no host key of the router: run 'just config-trust ${host}' and commit it (docs/ops.md)"
device="$(dirname -- "$0")/config-push.d/device.uc"
# The decrypted secrets stay in the system's temporary directory, never on the
# work volume a build may name.
unset ORBYT_WORKDIR

# router <command>...: run a command on the router, over ssh authenticated by a
# key alone, to the host whose key known_hosts holds as the router's. A
# function rather than "$@": the exit trap runs where exit was called, as in
# die, whose "$@" is its message.
router() {
	set -- -o BatchMode=yes -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no \
		-o PreferredAuthentications=publickey -o ConnectTimeout=10 \
		-o StrictHostKeyChecking=yes -o HostKeyAlias=router -o UserKnownHostsFile="${known_hosts}" \
		-o GlobalKnownHostsFile=/dev/null -o UpdateHostKeys=no "root@${host}" "$@"
	[ -z "${identity}" ] || set -- -o IdentitiesOnly=yes -i "${identity}" "$@"
	ssh "$@"
}

# The router's copy of the push (device.uc's PUSH), in /var/run, where root
# alone makes entries: in /tmp another user could make the directory, or a link
# by its name, between the removal of the last push's and the new one's.
ROUTER_PUSH=/var/run/orbyt-push

# leave_router: remove the router's copy, once uploaded; the local one goes as
# well, however the push ends.
leave_router() {
	# shellcheck disable=SC2310 # router's status is ssh's alone
	[ "${uploaded}" -eq 0 ] || router "rm -rf ${ROUTER_PUSH}" || true
}
uploaded=0
scratch_dir orbyt-push leave_router
new="${scratch}/new"
mkdir -p "${new}"

sops decrypt --output-type json "${config}/secrets/secrets.enc.yaml" >"${scratch}/secrets.json" ||
	die "cannot decrypt the secrets (is the age key in \$SOPS_AGE_KEY_FILE?)"

for encrypted in "${config}"/honk/*.dae.enc; do
	[ -e "${encrypted}" ] || continue
	mkdir -p "${new}/honk"
	name=${encrypted##*/}
	sops decrypt --input-type binary --output-type binary "${encrypted}" >"${new}/honk/${name%.enc}" ||
		die "cannot decrypt honk/${name}"
done
if [ -d "${new}/honk" ]; then
	if grep -n -E '^[[:space:]]*(lan_interface|wan_interface|data_dir)[[:space:]]*:' "${new}"/honk/*.dae >&2; then
		die "honk's lan_interface, wan_interface and data_dir are the firmware's (honk-datapath D4): remove them"
	fi
	# The native API's settings, key=value, across the files: its blocks are the
	# ones named native_api, comments go and quotes come off the values, and its
	# booleans, which honk takes as true, yes, 1 or on and false, no, 0 or off in
	# any case, are lowercased. Whichever file honk would take a setting from, a
	# forbidden value anywhere is refused. The router's honk turns password
	# login, anonymous loopback and configuration writes off whatever the files
	# say (the firmware's settings, included last); refusing them here says so.
	awk '
		{ sub(/(^|[[:space:]])#.*/, "") }
		/^[[:space:]]*[A-Za-z_][A-Za-z0-9_]*[[:space:]]*\{[[:space:]]*$/ {
			name = $0; gsub(/[[:space:]{]/, "", name); stack[++depth] = name; next
		}
		/^[[:space:]]*}[[:space:]]*$/ { if (depth) depth--; next }
		depth && stack[depth] == "native_api" && match($0, /^[[:space:]]*[A-Za-z_]+[[:space:]]*:/) {
			key = $0; sub(/:.*/, "", key); gsub(/[[:space:]]/, "", key)
			value = $0; sub(/^[^:]*:[[:space:]]*/, "", value); sub(/[[:space:]]+$/, "", value)
			gsub(/^["\047]|["\047]$/, "", value)
			if (key ~ /^(enabled|password_auth|allow_anonymous_loopback|config_write)$/)
				value = tolower(value)
			print key "=" value
		}
	' "${new}"/honk/*.dae >"${scratch}/native-api"
	# The booleans some file sets in a spelling other than false's, by name.
	on=$(grep -E '^(enabled|password_auth|allow_anonymous_loopback|config_write)=' "${scratch}/native-api" |
		grep -Evx '[a-z_]+=(false|no|0|off)' | cut -d= -f1 | LC_ALL=C sort -u | tr '\n' ' ')
	for key in password_auth allow_anonymous_loopback; do
		case " ${on}" in
			*" ${key} "*) die "honk's native API needs a token (secret), not ${key}: password login lets its first visitor create the administrator" ;;
			*) ;;
		esac
	done
	case " ${on}" in
		*" config_write "*) die "honk's native API: configuration writes stay off, as the configuration's canonical copy is this repository (honk-datapath D8)" ;;
		*) ;;
	esac
	! grep -Eq '^secret=[[:space:]]*$' "${scratch}/native-api" ||
		die "honk's native API: its secret is blank; set a token or remove the setting"
	case " ${on}" in
		*" enabled "*) grep -q '^secret=' "${scratch}/native-api" || die "honk's native API needs a token: set its secret" ;;
		*) ;;
	esac
fi

# The uci templates: comments and blank lines go, and @path@ is the secret at
# that path, quoted for uci.
for template in "${config}"/uci/*.uci.tmpl; do
	[ -e "${template}" ] || continue
	name=${template##*/}
	name=${name%.uci.tmpl}
	mkdir -p "${new}/${name}"
	jq -r -n --rawfile template "${template}" --slurpfile secrets "${scratch}/secrets.json" \
		--arg quote "'" --arg quoted "'\\''" '
		$template | split("\n") | map(select(test("^\\s*(#|$)") | not)) | join("\n")
		| gsub("@(?<path>[a-z0-9_.]+)@";
			.path as $path | $secrets[0] | getpath($path | split("."))
			| if . == null then error("no secret \($path)") else tostring end
			| gsub($quote; $quoted))' >"${new}/${name}/${name}.uci" ||
		die "cannot fill in ${template##*/}"
done

# What reaches the router's shell or its accounts: the login server, which
# tailscale's options carry, is an https URL of plain characters; a share user
# is named as an account is, and neither name nor password breaks its line.
jq -e '(.tailscale.login_server // "") | . == "" or test("\\Ahttps://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/-]*)?\\z")' \
	"${scratch}/secrets.json" >/dev/null ||
	die "tailscale.login_server is no https URL of letters, digits and ./:_~-"
jq -e '.smb.users // [] | all(.[];
	(.name | type == "string" and test("\\A[a-z_][a-z0-9_-]{0,31}\\z"))
	and (.password | type == "string" and length > 0 and (test("[[:cntrl:]]") | not)))' \
	"${scratch}/secrets.json" >/dev/null ||
	die "smb.users: a name is lowercase letters, digits, _ and - (at most 32, not starting with a digit or -), and a password is a line of its own"

# The auth key in a file of its own, which tailscale reads (--auth-key=file:):
# never on a command line.
auth_key=$(jq -r '.tailscale.auth_key // ""' "${scratch}/secrets.json")
if [ -n "${auth_key}" ]; then
	mkdir -p "${new}/tailscale"
	printf '%s\n' "${auth_key}" >"${new}/tailscale/auth_key"
	subnet=$(lan_subnet)
	jq -r --arg subnet "${subnet}" '(if (.tailscale.login_server // "") != "" then "--login-server=\(.tailscale.login_server) " else "" end)
		+ "--advertise-routes=\($subnet) --accept-dns=false"' "${scratch}/secrets.json" \
		>"${new}/tailscale/options"
fi
users=$(jq -r '.smb.users // [] | .[] | "\(.name) \(.password)"' "${scratch}/secrets.json")
if [ -n "${users}" ]; then
	mkdir -p "${new}/smb"
	printf '%s\n' "${users}" >"${new}/smb/users"
fi
# A Pod may hold secrets: it is committed encrypted, as honk's files are.
for plain in "${config}"/pods/*.yaml; do
	[ ! -e "${plain}" ] || die "pods/${plain##*/} is in plain text: encrypt it as pods/${plain##*/}.enc (docs/ops.md)"
done
for encrypted in "${config}"/pods/*.yaml.enc; do
	[ -e "${encrypted}" ] || continue
	mkdir -p "${new}/pods"
	name=${encrypted##*/}
	sops decrypt --input-type binary --output-type binary "${encrypted}" >"${new}/pods/${name%.enc}" ||
		die "cannot decrypt pods/${name}"
done
for options in "${config}"/pods/*.options; do
	[ -e "${options}" ] || continue
	mkdir -p "${new}/pods"
	cp "${options}" "${new}/pods/"
done

# A hash of each service's files: what the router compares with its last push.
# The names in one order wherever the push runs, whatever they hold.
for service in "${new}"/*/; do
	service=${service%/}
	sums=$(cd "${service}" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) ||
		die "cannot hash the files of ${service##*/}"
	sum=$(printf '%s\n' "${sums}" | sha256sum)
	printf '%s\n' "${sum%% *}" >"${service}.sha256"
done

uploaded=1
# shellcheck disable=SC2310 # router's status is ssh's alone
tar -C "${new}" -cf - . | router "umask 077 && rm -rf ${ROUTER_PUSH} && mkdir -p ${ROUTER_PUSH}/new &&
	tar -xf - -C ${ROUTER_PUSH}/new" ||
	die "cannot log in to ${host} with a key"
# shellcheck disable=SC2310 # router's status is ssh's alone
router ucode - validate <"${device}" ||
	die "the configuration does not validate; ${host} is unchanged"
info "the configuration validates"

router ucode - hashes <"${device}" >"${scratch}/pushed"
# The services whose files changed since their last push, in the order they are
# pushed (first-push D1): the network's first, as a new router dials only now,
# and honk's next, the router's DNS and its route out; then the others, which
# reach the internet through both, in name order.
first=
second=
others=
for service in "${new}"/*/; do
	service=${service%/}
	name=${service##*/}
	sum=$(cat "${service}.sha256")
	if grep -qx "${name} ${sum}" "${scratch}/pushed"; then
		info "${name}: unchanged"
		continue
	fi
	case "${name}" in
		network) first="${name} " ;;
		honk) second="${name} " ;;
		*) others="${others}${name} " ;;
	esac
done
changed="${first}${second}${others}"
status=0
if [ -n "${changed}" ]; then
	# shellcheck disable=SC2310 # router's status is ssh's alone
	router ucode - unsteady <"${device}" ||
		die "cannot watch the daemons on ${host}; ${host} is unchanged"
fi
for name in ${changed}; do
	# shellcheck disable=SC2310 # router's status is ssh's alone
	if router ucode - apply "${name}" <"${device}"; then
		info "${name}: pushed"
	else
		status=1
	fi
done
[ "${status}" -eq 0 ] || die "a service did not come back with its new configuration and was put back"
info "pushed to ${host}"
