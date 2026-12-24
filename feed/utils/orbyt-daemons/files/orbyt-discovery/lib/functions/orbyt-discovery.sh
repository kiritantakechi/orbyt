# orbyt-discovery: the instance that announces the file share (rust-daemons D5),
# which ksmbd's init script opens beside its own while it shares (packages
# 0057), so that the router is announced exactly while it serves. POSIX sh, so
# no locals: the variables keep a discovery_ prefix.
# shellcheck shell=sh

# discovery_label <name>: <name>'s first label as one DNS label: letters, digits
# and inner hyphens, at most 63 of them; orbyt for none.
discovery_label() {
	discovery_name=$(printf '%s' "${1%%.*}" | tr -c 'A-Za-z0-9-' '-' | cut -c 1-63)
	discovery_name=$(printf '%s' "${discovery_name}" | sed -e 's/^-*//' -e 's/-*$//')
	printf '%s\n' "${discovery_name:-orbyt}"
}

# discovery_workgroup <name>: <name> as a workgroup orbyt-discovery takes: at most
# 15 letters, digits, hyphens and underscores; WORKGROUP for none.
discovery_workgroup() {
	discovery_name=$(printf '%s' "$1" | tr -cd 'A-Za-z0-9_-' | cut -c 1-15)
	printf '%s\n' "${discovery_name:-WORKGROUP}"
}

# orbyt_discovery_instance <network>: open an instance of the service being
# started that announces the router on <network>'s device with the network's
# IPv4 and unique local addresses, under the host's name, as ksmbd names
# itself, and ksmbd's workgroup. An address of the provider's prefix is left
# out: it changes without an event that would read it anew. Nothing while the
# network has no device or no address to announce. The instance starts anew with
# its device, runs as orbyt-discovery with no capability, and can gain none.
orbyt_discovery_instance() {
	# shellcheck source=/dev/null # base-files' on the router
	. /lib/functions/network.sh
	# What network.sh's getters set.
	discovery_device=''
	discovery_addresses=''
	discovery_addresses6=''
	network_get_device discovery_device "$1" || return 0
	network_get_ipaddrs discovery_addresses "$1"
	network_get_ipaddrs6 discovery_addresses6 "$1"
	for discovery_address in ${discovery_addresses6}; do
		case ${discovery_address} in
			f[cd][0-9a-f][0-9a-f]:*) discovery_addresses="${discovery_addresses} ${discovery_address}" ;;
			*) ;;
		esac
	done
	[ -n "${discovery_addresses}" ] || return 0
	discovery_host=$(cat /proc/sys/kernel/hostname)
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
