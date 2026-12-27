# honk: datapath inspection and service cgroup helpers shared by honk's init
# script, wrapper, and health check. POSIX sh has no local variables, so all
# internal variables use the honk_ prefix.
# shellcheck shell=sh disable=SC2034 # sourced by honk's init and healthcheck

# Service cgroup above procd's services/honk/honk instance cgroup.
HONK_CGROUP=/sys/fs/cgroup/services/honk

# honk_holds <device> [lan|wan]: check whether honk's ingress and egress tcx
# programs for <side> (default: lan) are attached to <device> (_l2 on Ethernet,
# _l3 on L3 tunnels such as pppoe-wan, tailscale0, and wg0). Checks sysfs first
# so bpftool does not trigger kernel module autoloading for absent devices.
honk_holds() {
	[ -n "$1" ] && [ -e "/sys/class/net/$1" ] || return 1
	honk_programs=$(bpftool net show dev "$1" 2>/dev/null) || return 1
	for honk_direction in ingress egress; do
		printf '%s\n' "${honk_programs}" |
			grep -q -E " tcx/${honk_direction} ${2:-lan}_${honk_direction}_l[23] " || return 1
	done
}

# honk_wan: print the interface carrying the lowest-metric IPv4 default route
# (matching honk's wan_interface: auto selection), or nothing if absent.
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

# honk_big_cores: print a comma-separated list of highest-capacity CPUs on
# big.LITTLE SoCs, or empty output when the kernel exposes no cpu_capacity.
honk_big_cores() {
	honk_highest=0
	honk_cores=
	for honk_file in /sys/devices/system/cpu/cpu[0-9]*/cpu_capacity; do
		[ -r "${honk_file}" ] || continue
		honk_capacity=$(cat "${honk_file}" 2>/dev/null) || continue
		case "${honk_capacity}" in
			'' | *[!0-9]*) continue ;;
			*) ;;
		esac
		honk_cpu=${honk_file%/cpu_capacity}
		honk_cpu=${honk_cpu##*/cpu}
		if [ "${honk_capacity}" -gt "${honk_highest}" ]; then
			honk_highest=${honk_capacity}
			honk_cores=${honk_cpu}
		elif [ "${honk_capacity}" -eq "${honk_highest}" ] && [ -n "${honk_cores}" ]; then
			honk_cores="${honk_cores},${honk_cpu}"
		fi
	done
	printf '%s\n' "${honk_cores}"
}

# honk_enable_controller <controller> <cgroup>...: enable <controller> in
# cgroup.subtree_control for each parent cgroup when supported by the kernel.
honk_enable_controller() {
	honk_controller=$1
	shift
	grep -qsw "${honk_controller}" /sys/fs/cgroup/cgroup.controllers || return 0
	for honk_parent in "$@"; do
		printf '+%s\n' "${honk_controller}" >"${honk_parent}/cgroup.subtree_control" ||
			logger -t honk "cannot enable the ${honk_controller} controller in ${honk_parent}"
	done
}

# honk_pin <cpu_pinning>: pin honk's service cgroup to big cores when
# cpu_pinning is 1, or restore the parent effective CPU set otherwise.
honk_pin() {
	[ -d "${HONK_CGROUP}" ] || return 0
	honk_cores=
	[ "$1" = 0 ] || honk_cores=$(honk_big_cores)
	if [ ! -e "${HONK_CGROUP}/cpuset.cpus" ]; then
		[ -z "${honk_cores}" ] || logger -t honk "no cpuset controller: honk is not pinned"
		return 0
	fi
	# A populated cgroup cannot revert to an empty cpuset (ENOSPC), so unpinning
	# explicitly writes the parent's effective CPU mask.
	if [ -z "${honk_cores}" ]; then
		honk_cores=$(cat "${HONK_CGROUP%/*}/cpuset.cpus.effective" 2>/dev/null) || return 0
	fi
	[ -n "${honk_cores}" ] || return 0
	printf '%s\n' "${honk_cores}" >"${HONK_CGROUP}/cpuset.cpus" ||
		logger -t honk "cannot give honk the CPUs ${honk_cores}"
}

# honk_setup_cgroup <cpu_pinning>: enable memory (for honk startup telemetry)
# and cpuset controllers down to honk's cgroup and apply CPU pinning.
honk_setup_cgroup() {
	honk_enable_controller memory /sys/fs/cgroup /sys/fs/cgroup/services "${HONK_CGROUP}"
	honk_enable_controller cpuset /sys/fs/cgroup /sys/fs/cgroup/services
	honk_pin "$1"
}
