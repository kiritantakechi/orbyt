#!/bin/sh
# config-push: push the private configuration to a router (r4s-release-pipeline D6).
# Usage: scripts/config-push.sh <host> [--identity <key>]
# Reads $ORBYT_CONFIG_DIR, config-init's repository. Its secrets are decrypted
# with sops into a temporary directory, which goes when the push ends; the uci
# templates are filled in from them. Each service's new files:
#   network, ... (one per uci/<config>.uci.tmpl)   uci batches
#   proxy      proxy/*.toml.enc, the proxy's model (proxy-engine D2), which has
#              no key for what the firmware sets
#   tailscale  the auth key and the login's options (secrets: tailscale.auth_key,
#              tailscale.login_server)
#   smb        the share users (secrets: smb.users)
#   pods       pods/*.yaml.enc, decrypted, and their .options
# Everything is validated before the router changes: what reaches the router's
# shell or its accounts here (the Tailscale login server, the share users' names
# and passwords), the proxy's model by the engine's checks and its backend's of
# what the engine renders, as the backend's service would run it, on the router,
# and every uci batch on a copy of its configuration. Then each service whose
# files changed since its last push (a hash on the router) is written, reloaded
# and checked, and put back as it was if it does not come back, which fails the
# push: the network's first, the proxy's next, then the others. SSH
# authenticates with a key only (--identity, or the agent's), and only a router
# whose host key is the one the repository's known_hosts holds (config-trust) is
# talked to: a password is never tried, and the workstation's own known hosts
# and settings count for neither (release-chain-hardening D6). The files are
# root's alone here and on the router, the decrypted ones in the system's
# temporary directory, never on a work volume, and the router's copy goes
# however the push ends (device-integrity D8).
# shellcheck disable=SC2310 # router's status is ssh's alone
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
use seeds
umask 077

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

# The router's copy of the push (push.files' PUSH), in /var/run, where root
# alone makes entries: in /tmp another user could make the directory, or a link
# by its name, between the removal of the last push's and the new one's. It holds
# the push's program, config-push.d, beside the services' new files.
ROUTER_PUSH=/var/run/orbyt-push

# on_router <command>...: run a command of the push's program on the router.
on_router() {
	router "ucode -L '${ROUTER_PUSH}/*.uc' ${ROUTER_PUSH}/push.uc $*" </dev/null
}

# leave_router: remove the router's copy, once uploaded; the local one goes as
# well, however the push ends.
leave_router() {
	[ "${uploaded}" -eq 0 ] || router "rm -rf ${ROUTER_PUSH}" || true
}

# secret <jq filter>: what the filter finds in the decrypted secrets; its status
# is jq's.
secret() {
	jq -er "$1" "${scratch}/secrets.json"
}

# check_secrets: what reaches the router's shell or its accounts: the login
# server, which tailscale's options carry, is an https URL of plain characters; a
# share user is named as an account is, and neither name nor password breaks its
# line.
check_secrets() {
	secret '(.tailscale.login_server // "") | . == "" or test("\\Ahttps://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/-]*)?\\z")' >/dev/null ||
		die "tailscale.login_server is no https URL of letters, digits and ./:_~-"
	secret '.smb.users // [] | all(.[];
		(.name | type == "string" and test("\\A[a-z_][a-z0-9_-]{0,31}\\z"))
		and (.password | type == "string" and length > 0 and (test("[[:cntrl:]]") | not)))' >/dev/null ||
		die "smb.users: a name is lowercase letters, digits, _ and - (at most 32, not starting with a digit or -), and a password is a line of its own"
}

# decrypt_files <service> <extension>: the service's files with that extension,
# which may hold secrets and so are committed encrypted, as <name>.enc, decrypted
# among its new files; one in plain text is refused.
decrypt_files() {
	for plain in "${config}/$1"/*."$2"; do
		[ ! -e "${plain}" ] || die "$1/${plain##*/} is in plain text: encrypt it as $1/${plain##*/}.enc (docs/ops.md)"
	done
	for encrypted in "${config}/$1"/*."$2".enc; do
		[ -e "${encrypted}" ] || continue
		mkdir -p "${new}/$1"
		name=${encrypted##*/}
		sops decrypt --input-type binary --output-type binary "${encrypted}" >"${new}/$1/${name%.enc}" ||
			die "cannot decrypt $1/${name}"
	done
}

# pod_options: the Pods' options, beside the Pods.
pod_options() {
	for options in "${config}"/pods/*.options; do
		[ -e "${options}" ] || continue
		mkdir -p "${new}/pods"
		cp "${options}" "${new}/pods/"
	done
}

# uci_batches: the uci templates filled in: comments and blank lines go, and
# @path@ is the secret at that path, quoted for uci.
uci_batches() {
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
}

# tailscale_login: Tailscale's login, once there is an auth key: the key in a file
# of its own, which tailscale reads (--auth-key=file:), never on a command line,
# and the options.
tailscale_login() {
	auth_key=$(secret '.tailscale.auth_key // ""')
	[ -n "${auth_key}" ] || return 0
	server=$(secret '.tailscale.login_server // ""')
	subnet=$(lan_subnet)
	mkdir -p "${new}/tailscale"
	printf '%s\n' "${auth_key}" >"${new}/tailscale/auth_key"
	printf '%s\n' "${server:+--login-server=${server} }--advertise-routes=${subnet} --accept-dns=false" \
		>"${new}/tailscale/options"
}

# share_users: the share users, a name and its password a line.
share_users() {
	users=$(secret '.smb.users // [] | map("\(.name) \(.password)") | join("\n")')
	[ -n "${users}" ] || return 0
	mkdir -p "${new}/smb"
	printf '%s\n' "${users}" >"${new}/smb/users"
}

# hash_services: a hash of each service's files, beside them: what the router
# compares with its last push. The names in one order wherever the push runs,
# whatever they hold.
hash_services() {
	for service in "${new}"/*/; do
		service=${service%/}
		sums=$(cd "${service}" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum) ||
			die "cannot hash the files of ${service##*/}"
		printf '%s\n' "${sums}" | sha256 >"${service}.sha256"
	done
}

# changed_services: the services whose files changed since their last push, in the
# order they are pushed (first-push D1): the network's first, as a new router
# dials only now, and the proxy's next, the router's DNS and its route out; then
# the others, which reach the internet through both, in name order.
changed_services() {
	on_router hashes >"${scratch}/pushed"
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
			proxy) second="${name} " ;;
			*) others="${others}${name} " ;;
		esac
	done
	printf '%s\n' "${first}${second}${others}"
}

uploaded=0
scratch_dir orbyt-push leave_router
cp -R "${REPO_DIR}/scripts/config-push.d" "${scratch}/push"
new="${scratch}/push/new"
mkdir "${new}"

sops decrypt --output-type json "${config}/secrets/secrets.enc.yaml" >"${scratch}/secrets.json" ||
	die "cannot decrypt the secrets (is the age key in \$SOPS_AGE_KEY_FILE?)"
check_secrets
decrypt_files proxy toml
decrypt_files pods yaml
pod_options
uci_batches
tailscale_login
share_users
hash_services

uploaded=1
tar -C "${scratch}/push" -cf - . | router "umask 077 && rm -rf ${ROUTER_PUSH} && mkdir -p ${ROUTER_PUSH} &&
	tar -xf - -C ${ROUTER_PUSH}" ||
	die "cannot log in to ${host} with a key"
on_router validate ||
	die "the configuration does not validate; ${host} is unchanged"
info "the configuration validates"

changed=$(changed_services)
status=0
if [ -n "${changed}" ]; then
	on_router unsteady ||
		die "cannot watch the daemons on ${host}; ${host} is unchanged"
fi
for name in ${changed}; do
	if on_router apply "${name}"; then
		info "${name}: pushed"
	else
		status=1
	fi
done
[ "${status}" -eq 0 ] || die "a service did not come back with its new configuration and was put back"
info "pushed to ${host}"
