# honk: what honk's datapath holds, for the scripts that depend on it
# (firmware-hygiene D3), and honk's service cgroup, which its instance sets up
# and its init pins anew (firmware-hygiene D4). POSIX sh, so no locals: the
# variables keep a honk_ prefix.
# shellcheck shell=sh disable=SC2034 # for the scripts that source this

# procd runs honk's instance in services/honk/honk, below this service cgroup.
HONK_CGROUP=/sys/fs/cgroup/services/honk
# The LAN side, which honk binds as each device appears: br-lan, the container
# bridge, the tailnet's device and WireGuard's.
HONK_LAN="br-lan podman0 tailscale0 wg0"
# honk's bypass mark (so_mark_from_dae, honk's default): a packet the router
# sends that carries it leaves the WAN as it is, whatever the rules say, as
# honk's own connections do. A WireGuard interface gives it to its own packets
# (option fwmark), so they go direct; a LAN host's packets never carry it.
HONK_BYPASS_MARK=0x100

# honk_holds <device> [lan|wan]: whether honk's programs of that side (the LAN
# by default) sit on the device, on ingress and egress: <side>_<direction>_l2 on
# a device with Ethernet headers, _l3 on one without (pppoe-wan, tailscale0,
# wg0). A device that is not there, or no device, holds nothing: sysfs says so,
# where bpftool, asking the kernel for the device by its name, would have it
# run the module loader for a module of that name first, each time.
honk_holds() {
	[ -n "$1" ] && [ -e "/sys/class/net/$1" ] || return 1
	honk_programs=$(bpftool net show dev "$1" 2>/dev/null) || return 1
	for honk_direction in ingress egress; do
		echo "${honk_programs}" |
			grep -q -E " tcx/${honk_direction} ${2:-lan}_${honk_direction}_l[23] " || return 1
	done
}

# honk_wan: the device of the lowest-metric IPv4 default route, which honk binds
# as its WAN (wan_interface: auto, honk-router-traffic D1); nothing without one.
honk_wan() {
	ip -4 route show default 2>/dev/null | awk '
		{
			device = ""; metric = 0
			for (i = 1; i < NF; i++) {
				if ($i == "dev") device = $(i + 1)
				if ($i == "metric") metric = $(i + 1)
			}
		}
		device != "" && (best == "" || metric < lowest) { best = device; lowest = metric }
		END { if (best != "") print best }'
}

# honk_big_cores: the CPUs of the highest capacity, which are the big cores of a
# big.LITTLE SoC, as a CPU list; empty where the kernel reports no capacities
# (board-model D6).
honk_big_cores() {
	honk_highest=0
	honk_cores=
	for honk_file in /sys/devices/system/cpu/cpu[0-9]*/cpu_capacity; do
		[ -r "${honk_file}" ] || continue
		honk_capacity=$(cat "${honk_file}")
		honk_cpu=${honk_file%/cpu_capacity}
		honk_cpu=${honk_cpu##*/cpu}
		if [ "${honk_capacity}" -gt "${honk_highest}" ]; then
			honk_highest=${honk_capacity}
			honk_cores=${honk_cpu}
		elif [ "${honk_capacity}" -eq "${honk_highest}" ]; then
			honk_cores="${honk_cores},${honk_cpu}"
		fi
	done
	echo "${honk_cores}"
}

# honk_enable_controller <controller> <cgroup>...: the controller enabled for
# the children of each cgroup, where the kernel has it.
honk_enable_controller() {
	honk_controller=$1
	shift
	grep -qsw "${honk_controller}" /sys/fs/cgroup/cgroup.controllers || return 0
	for honk_parent in "$@"; do
		echo "+${honk_controller}" >"${honk_parent}/cgroup.subtree_control" ||
			logger -t honk "cannot enable the ${honk_controller} controller in ${honk_parent}"
	done
}

# honk_pin <cpu_pinning>: honk's cgroup on the big cores while cpu_pinning is 1,
# on every CPU otherwise. The cpuset holds every task of the cgroup at once, so a
# running honk moves without a restart.
honk_pin() {
	honk_cores=
	[ "$1" = 0 ] || honk_cores=$(honk_big_cores)
	if [ ! -e "${HONK_CGROUP}/cpuset.cpus" ]; then
		[ -z "${honk_cores}" ] || logger -t honk "no cpuset controller: honk is not pinned"
		return 0
	fi
	# Unpinned, honk has every CPU its parent has: the kernel keeps a cgroup
	# with tasks from going back to an empty cpuset (ENOSPC).
	[ -n "${honk_cores}" ] || honk_cores=$(cat "${HONK_CGROUP%/*}/cpuset.cpus.effective")
	echo "${honk_cores}" >"${HONK_CGROUP}/cpuset.cpus" ||
		logger -t honk "cannot give honk the CPUs ${honk_cores}"
}

# honk_setup_cgroup <cpu_pinning>: honk's service cgroup set up: the
# controllers honk needs, memory down to its instance, whose files honk's
# telemetry reads once, at startup, and cpuset for its own cgroup, which pins
# it (honk_pin).
honk_setup_cgroup() {
	honk_enable_controller memory /sys/fs/cgroup /sys/fs/cgroup/services "${HONK_CGROUP}"
	honk_enable_controller cpuset /sys/fs/cgroup /sys/fs/cgroup/services
	honk_pin "$1"
}
