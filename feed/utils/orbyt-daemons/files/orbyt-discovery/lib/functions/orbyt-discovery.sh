# orbyt-discovery: procd instance helper invoked by ksmbd's init script while
# SMB shares are active, keeping share announcements synchronized with the file
# server. POSIX sh has no local variables, so internal variables use the
# discovery_ prefix.
# shellcheck shell=sh

# discovery_label <name>: sanitize <name>'s first DNS label to <= 63 ASCII
# letters, digits, and interior hyphens (default: orbyt).
discovery_label() {
	discovery_name=$(printf '%s' "${1%%.*}" | tr -c 'A-Za-z0-9-' '-' | cut -c 1-63)
	discovery_name=$(printf '%s' "${discovery_name}" | sed -e 's/^-*//' -e 's/-*$//')
	printf '%s\n' "${discovery_name:-orbyt}"
}

# discovery_workgroup <name>: sanitize <name> to a <= 15 character NetBIOS/SMB
# workgroup identifier (default: WORKGROUP).
discovery_workgroup() {
	discovery_name=$(printf '%s' "$1" | tr -cd 'A-Za-z0-9_-' | cut -c 1-15)
	printf '%s\n' "${discovery_name:-WORKGROUP}"
}

# orbyt_discovery_instance <network>: register an unprivileged procd instance
# announcing SMB shares on <network>'s L2 device using its IPv4 and IPv6 ULA
# addresses (omitting delegated GUA addresses that rotate without hotplug
# events). Skips registration when the network has no device or stable address.
orbyt_discovery_instance() {
	# shellcheck source=/dev/null # base-files' on the router
	. /lib/functions/network.sh
	discovery_device=''
	discovery_addresses=''
	discovery_addresses6=''
	network_get_device discovery_device "$1" || return 0
	network_get_ipaddrs discovery_addresses "$1"
	network_get_ipaddrs6 discovery_addresses6 "$1"
	for discovery_address in ${discovery_addresses6}; do
		case "${discovery_address}" in
			f[cd][0-9a-fA-F][0-9a-fA-F]:*) discovery_addresses="${discovery_addresses} ${discovery_address}" ;;
			*) ;;
		esac
	done
	[ -n "${discovery_addresses}" ] || return 0
	read -r discovery_host </proc/sys/kernel/hostname || discovery_host=''
	discovery_host=$(discovery_label "${discovery_host}")
	discovery_group=$(uci -q get 'ksmbd.@globals[0].workgroup') || discovery_group=''
	discovery_group=$(discovery_workgroup "${discovery_group}")

	procd_open_instance "discovery_$1"
	procd_set_param command /usr/bin/orbyt-discovery --syslog \
		--interface "${discovery_device}" --hostname "${discovery_host}" \
		--workgroup "${discovery_group}"
	for discovery_address in ${discovery_addresses}; do
		procd_append_param command --address "${discovery_address}"
	done
	procd_set_param netdev "${discovery_device}"
	procd_set_param respawn
	procd_set_param stderr 1
	procd_set_param user orbyt-discovery
	procd_set_param group orbyt-discovery
	procd_set_param capabilities /etc/capabilities/orbyt-discovery.json
	procd_set_param no_new_privs 1
	procd_add_jail orbyt-discovery
	procd_close_instance
}
