#!/bin/sh
# config-push: push the private configuration to a router.
# Usage: scripts/config-push.sh <host> [--identity <key>] [--new-host <host>]
# Reads $ORBYT_CONFIG_DIR (created by config-init). Decrypts secrets with sops
# into an isolated system temporary directory (never on $ORBYT_WORKDIR), renders
# UCI batch templates, and uploads each service's configuration alongside the
# device push runner (config-push.d):
#   network, ... (one per uci/<config>.uci.tmpl)   rendered UCI batches
#   proxy      proxy/*.toml.enc, decrypted proxy model files
#   tailscale  auth key and control server (secrets: tailscale.auth_key,
#              tailscale.login_server)
#   smb        share accounts (secrets: smb.users), one password file per user
#   pods       pods/*.yaml.enc (decrypted) and pods/*.options
# Host-side checks validate credentials that reach the router's shell or user
# accounts before connecting. On the router, the push runs detached from the SSH
# session: it validates every changed service before writing anything, applies
# services sequentially, verifies reachability over fresh SSH connections, and
# rolls back any service that fails to settle or cuts off management access. If
# a push changes the router's address, polling continues against --new-host.
# SSH authenticates strictly with public keys against the router host key pinned
# in $ORBYT_CONFIG_DIR/known_hosts (config-trust), ignoring host SSH configs.
set -eu
# shellcheck source=scripts/lib/core.sh
. "$(dirname -- "$0")/lib/core.sh"
umask 077

# The router's copy of the push (push.files' PUSH): the push's program beside the
# services' new files.
ROUTER_PUSH=/var/run/orbyt-push
# Maximum seconds to wait while the router is unreachable across network reloads
# and potential rollback.
LOST_WAIT=1200

[ "$#" -ge 1 ] || usage
case "$1" in
	-* | '') usage ;;
	*) ;;
esac
host=$1
shift
identity=
new_host=
while [ "$#" -gt 0 ]; do
	[ "$#" -ge 2 ] || usage
	case "$1" in
		--identity)
			[ -n "$2" ] || usage
			identity=$2
			;;
		--new-host)
			case "$2" in -* | '') usage ;; *) ;; esac
			new_host=$2
			;;
		*) usage ;;
	esac
	shift 2
done
config=${ORBYT_CONFIG_DIR:-}
if [ -z "${config}" ] || [ ! -d "${config}" ]; then
	die "ORBYT_CONFIG_DIR does not name the configuration repository"
fi
known_hosts="${config}/known_hosts"
[ -s "${known_hosts}" ] ||
	die "${known_hosts} holds no host key of the router: run 'just config-trust ${host}' and commit it (docs/ops.md)"
# Keep decrypted secrets in the host temporary directory, never on ORBYT_WORKDIR.
unset ORBYT_WORKDIR

# router <command>: run a command on the router over a dedicated public-key SSH
# connection verified against known_hosts, ignoring local SSH configurations.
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
		checking)
			# shellcheck disable=SC2310 # on_router's status is ssh's alone
			on_router leave || goes_on=1
			;;
		pushing) goes_on=1 ;;
		*)
			# shellcheck disable=SC2310 # on_router's status is ssh's alone
			on_router leave || true
			;;
	esac
	[ "${goes_on}" -eq 0 ] ||
		info "the push goes on on the router: unless a new connection follows it within a minute, it puts back the service it is at and ends (${ROUTER_PUSH}/log there)"
}

# secret <jq filter> [jq options]: what the filter finds in the decrypted secrets;
# its status is jq's.
secret() {
	filter=$1
	shift
	jq -er "$@" "${filter}" "${scratch}/secrets.json"
}

# check_secret <name> <pattern> <form>: fail unless the secret is text the whole of
# which matches the pattern, as <form> says in words. One that is not set is empty.
check_secret() {
	# shellcheck disable=SC2016,SC2310 # the variables and the status are jq's
	secret 'try getpath($name / ".") catch false | if . == null then "" else . end
		| type == "string" and test("\\A(?:\($pattern))\\z")' \
		--arg name "$1" --arg pattern "$2" >/dev/null ||
		die "$1 must be $3"
}

# check_secrets: validate the secrets that shell commands, UCI batches or account
# databases on the router read.
check_secrets() {
	token='[!-~]{0,512}'
	check_secret tailscale.auth_key "${token}" "a single ASCII token without whitespace"
	check_secret tailscale.login_server '|https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._~/-]*)?' \
		"an https URL of letters, digits and ./:_~-"
	check_secret cloudflare.api_token '[A-Za-z0-9._-]{0,512}' \
		"letters, digits, ., _ or - (at most 512)"
	check_secret cloudflare.tunnel_token "${token}" "a single ASCII token without whitespace"
	check_secret wireguard.private_key '[A-Za-z0-9+/=]{0,128}' \
		"base64 characters (letters, digits, +, / and =, at most 128)"
	# shellcheck disable=SC2310 # secret's status is jq's alone
	secret 'try (.smb.users // []) catch false | type == "array" and all(.[];
		type == "object"
		and (.name | type == "string" and test("\\A[a-z_][a-z0-9_-]{0,31}\\z"))
		and (.password | type == "string" and length > 0 and (test("[[:cntrl:]]") | not)))' >/dev/null ||
		die "smb.users: a name is lowercase letters, digits, _ and - (at most 32, not starting with a digit or -), and a password is a line of its own"
	# shellcheck disable=SC2310 # secret's status is jq's alone
	secret '.smb.users // [] | map(.name) | length == (unique | length)' >/dev/null ||
		die "smb.users: duplicate user name"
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

# uci_batches: render UCI templates by stripping comments and blank lines and
# substituting @path@ placeholders with single-line UCI-quoted secret values.
uci_batches() {
	for template in "${config}"/uci/*.uci.tmpl; do
		[ -e "${template}" ] || continue
		name=${template##*/}
		name=${name%.uci.tmpl}
		case "${name}" in
			'' | *[!abcdefghijklmnopqrstuvwxyz0123456789_-]*)
				die "uci/${template##*/}: a template's name is lowercase letters, digits, _ and -"
				;;
			pods | proxy | smb | tailscale)
				die "uci/${template##*/}: ${name} is a non-UCI service of config-push, not a UCI batch template"
				;;
			orbyt-proxy)
				die "uci/${template##*/}: a push does not switch the proxy's backend: orbyt-proxy use does, on the router"
				;;
			*) ;;
		esac
		mkdir -p "${new}/${name}"
		jq -r -n --rawfile template "${template}" --slurpfile secrets "${scratch}/secrets.json" \
			--arg quote "'" --arg quoted "'\\''" '
			$template | split("\n") | map(select(test("^\\s*(#|$)") | not)) | join("\n")
			| gsub("@(?<path>[a-z0-9_.]+)@";
				.path as $path | $secrets[0] | getpath($path | split("."))
				| if . == null then error("no secret \($path)") else tostring end
				| if test("[\\r\\n]") then error("secret \($path) spans multiple lines") else . end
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
		# Subshell isolates redirections if a signal triggers leave_router mid-call.
		# shellcheck disable=SC2310 # on_router's status is ssh's alone
		(on_router follow "${seen}") >"${scratch}/answer" 2>"${scratch}/reason" || status=$?
		reason=$(cat "${scratch}/reason")
		case "${status}" in
			0)
				lost=0
				state=$(head -n 1 "${scratch}/answer")
				tail -n +2 "${scratch}/answer" >"${scratch}/said"
				cat "${scratch}/said" >&2
				bytes=$(wc -c <"${scratch}/said")
				seen=$((seen + bytes))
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
# shellcheck disable=SC2310 # router's status is ssh's alone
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
