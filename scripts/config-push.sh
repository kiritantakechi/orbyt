#!/bin/sh
# config-push: push the private configuration to a router (r4s-release-pipeline D6).
# Usage: scripts/config-push.sh <host> [--identity <key>] [--new-host <host>]
# Reads $ORBYT_CONFIG_DIR, config-init's repository. Its secrets are decrypted
# with sops into a temporary directory, which goes when the push ends; the uci
# templates are filled in from them. Each service's new files:
#   network, ... (one per uci/<config>.uci.tmpl)   uci batches
#   proxy      proxy/*.toml.enc, the proxy's model (proxy-engine D2), which has
#              no key for what the firmware sets
#   tailscale  the auth key and the control server (secrets: tailscale.auth_key,
#              tailscale.login_server)
#   smb        the share users (secrets: smb.users), a file each
#   pods       pods/*.yaml.enc, decrypted, and their .options
# What reaches the router's shell or its accounts is validated here: the Tailscale
# login server, the share users' names and passwords. The rest is the router's own
# to do, with the program sent along (config-push.d): it validates every service
# whose files changed since its last push before it changes anything, then pushes
# them one after the other, and puts back one that does not come back. It does so
# apart from any connection (failure-paths D11), and this script follows it, each
# time over a new one, which is what tells the router that it can still be reached.
# A push that moves the router to another address goes on at --new-host, which the
# workstation must be able to reach by then.
# SSH authenticates with a key only (--identity, or the agent's), and only a router
# whose host key is the one the repository's known_hosts holds (config-trust) is
# talked to: a password is never tried, and the workstation's own known hosts and
# settings count for nothing (release-chain-hardening D6). The files are root's
# alone here and on the router, the decrypted ones in the system's temporary
# directory, never on a work volume, and the router's copy goes however the push
# ends (device-integrity D8).
# shellcheck disable=SC2310 # router's status is ssh's alone
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
umask 077

# The router's copy of the push (push.files' PUSH): the push's program beside the
# services' new files.
ROUTER_PUSH=/var/run/orbyt-push
# Seconds the router may take no connection for: longer than a push that cuts it off
# takes. It waits for the service to come back (push.daemons: QUEUE_WAIT, WAIT and
# the daemons' quiet time, a minute with the image's), then a minute for a connection
# (push.uc, READ_WAIT), and once more for what it put back: 15 minutes in all.
LOST_WAIT=1200

[ "$#" -ge 1 ] || usage
host=$1
shift
identity=
new_host=
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--identity) identity=$2 ;;
		--new-host) new_host=$2 ;;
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

# router <command>: run a command on the router, over an ssh connection of its own,
# authenticated by a key alone, to the host whose key known_hosts holds as the
# router's; one that dies is given up after 15 s. The workstation's settings are
# left out whole (-F none): one that shares connections would have the command run
# over an old one. A function rather than "$@": the exit trap runs where exit was
# called, as in die, whose "$@" is its message.
router() {
	set -- -F none -o BatchMode=yes -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no \
		-o PreferredAuthentications=publickey -o ConnectTimeout=10 \
		-o ServerAliveInterval=5 -o ServerAliveCountMax=3 \
		-o StrictHostKeyChecking=yes -o HostKeyAlias=router -o UserKnownHostsFile="${known_hosts}" \
		-o GlobalKnownHostsFile=/dev/null -o UpdateHostKeys=no "root@${host}" "$@"
	[ -z "${identity}" ] || set -- -o IdentitiesOnly=yes -i "${identity}" "$@"
	ssh "$@"
}

# on_router <command> [argument]: run a command of the push's program on the
# router, for this push.
on_router() {
	router "ucode -L '${ROUTER_PUSH}/*.uc' ${ROUTER_PUSH}/push.uc $1 ${push} ${2:-}" </dev/null
}

# leave_router: leave the push on the router, however this script ends: one that has
# ended or has yet to change anything goes, and one that changes the router ends by
# itself.
leave_router() {
	goes_on=0
	case "${state}" in
		'') ;;
		checking) on_router leave || goes_on=1 ;;
		pushing) goes_on=1 ;;
		*) on_router leave || true ;;
	esac
	[ "${goes_on}" -eq 0 ] ||
		info "the push goes on on the router: unless a new connection follows it within a minute, it puts back the service it is at and ends (${ROUTER_PUSH}/log there)"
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

# tailscale_login: Tailscale's login, once there is an auth key: the key and the
# control server, a file each.
tailscale_login() {
	auth_key=$(secret '.tailscale.auth_key // ""')
	[ -n "${auth_key}" ] || return 0
	mkdir "${new}/tailscale"
	printf '%s\n' "${auth_key}" >"${new}/tailscale/auth_key"
	secret '.tailscale.login_server // ""' >"${new}/tailscale/login_server"
}

# share_users: a file for each share user, which holds the password alone.
share_users() {
	users=$(secret '.smb.users // [] | map(.name) | join("\n")')
	for user in ${users}; do
		jq -j --arg user "${user}" 'last(.smb.users[] | select(.name == $user)).password' \
			"${scratch}/secrets.json" >"${new}/smb/${user}"
	done
}

# lost_router <reason>: the router took no connection, as it does while it takes a
# new network configuration: the next is tried at the other address, where there is
# one. Fails once that has lasted for LOST_WAIT.
lost_router() {
	now=$(date +%s)
	[ "${lost}" -ne 0 ] || {
		lost=${now}
		info "${host} does not answer; trying again" "$1"
	}
	[ $((now - lost)) -lt "${LOST_WAIT}" ] || die "${host} has not answered for ${LOST_WAIT} s"
	[ -z "${new_host}" ] || {
		other=${host}
		host=${new_host}
		new_host=${other}
	}
}

# follow: say what the push on the router says, as it comes, until it has ended;
# state is how it stands, and then how it ended.
follow() {
	seen=0
	lost=0
	while [ "${state}" = checking ] || [ "${state}" = pushing ]; do
		sleep 2
		status=0
		# A subshell: bash runs a trap where the signal finds it, and what leave_router
		# says would go to the function's standard error.
		(on_router follow "${seen}") >"${scratch}/answer" 2>"${scratch}/reason" || status=$?
		reason=$(cat "${scratch}/reason")
		case "${status}" in
			0)
				lost=0
				state=$(head -n 1 "${scratch}/answer")
				tail -n +2 "${scratch}/answer" >"${scratch}/said"
				cat "${scratch}/said" >&2
				seen=$((seen + $(wc -c <"${scratch}/said")))
				;;
			255) lost_router "${reason}" ;;
			*)
				state=
				die "the push is no longer on ${host}, which restarted or took another: the service it was at is as before it" "${reason}"
				;;
		esac
	done
}

# How the push stands on the router (push.uc); nothing while there is none.
state=
scratch_dir orbyt-push leave_router
new="${scratch}/push/new"
# The Pods and the share users are all that the router is to have: none is said too.
mkdir -p "${new}/pods" "${new}/smb"
cp -R "${REPO_DIR}/scripts/config-push.d/push.uc" "${REPO_DIR}/scripts/config-push.d/push" "${scratch}/push"

sops decrypt --output-type json "${config}/secrets/secrets.enc.yaml" >"${scratch}/secrets.json" ||
	die "cannot decrypt the secrets (is the age key in \$SOPS_AGE_KEY_FILE?)"
check_secrets
decrypt_files proxy toml
decrypt_files pods yaml
pod_options
uci_batches
tailscale_login
share_users

tar -C "${scratch}/push" -cf "${scratch}/archive" .
push=$(sha256 <"${scratch}/archive")
receive=$(cat "${REPO_DIR}/scripts/config-push.d/receive.sh")
status=0
router "set -- ${push}
${receive}" <"${scratch}/archive" || status=$?
case "${status}" in
	0) state=checking ;;
	255) die "cannot log in to ${host} with a key, or the connection was lost" ;;
	*) die "the router takes no push; ${host} is unchanged" ;;
esac

follow
case "${state}" in
	pushed) info "pushed to ${host}" ;;
	refused) die "the configuration was not pushed; ${host} is unchanged" ;;
	*) die "${host} does not run all of the new configuration: what did not come back was put back, unless it says otherwise above" ;;
esac
