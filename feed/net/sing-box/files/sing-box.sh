# sing-box: what sing-box's datapath holds, for its init, its wrapper and its
# health check (sing-box-backend D3, D5). POSIX sh, so no locals: the variables
# keep a sing_box_ prefix.
# shellcheck shell=sh disable=SC2034 # for the scripts that source this

# The TUN, and the nftables table auto_redirect keeps its chains in.
SING_BOX_TUN=sing-box0
SING_BOX_TABLE=sing-box
# The wrapper's routing rule for the router's own traffic (sing_box_local_rule),
# behind main and default and before sing-box's fallback.
SING_BOX_LOCAL_RULE=32768
# The routing rules of sing-box's datapath: sing-box's at the priorities it
# gives them, its redirect routes' table at 1, the TUN's rules from
# iproute2_rule_index's default, 9000, to 9002 in auto_redirect's mark mode and
# its fallback at 32769 (sing-box-firmware's), and the wrapper's.
SING_BOX_RULES="1 9000 9001 9002 ${SING_BOX_LOCAL_RULE} 32769"

# sing_box_holds: whether sing-box's datapath is in place: its TUN is up (a TUN
# reports no operational state, only its flags, IFF_UP the lowest) and its
# table there, which sends the LAN's and the router's traffic to it.
sing_box_holds() {
	sing_box_flags=$(cat "/sys/class/net/${SING_BOX_TUN}/flags" 2>/dev/null) &&
		[ "$((sing_box_flags & 1))" -eq 1 ] &&
		nft list table inet "${SING_BOX_TABLE}" >/dev/null 2>&1
}

# sing_box_local_rule: the router's own traffic (iif lo) that main and default
# do not route made unreachable, as it is without sing-box, rather than left to
# sing-box's fallback behind them, which sends it into the TUN. netifd's IPv6
# routes out name a source prefix, so a socket's first lookup, made before it
# has a source, finds none in main: through the fallback the kernel would take
# the TUN's address for the socket's source, which no bypass takes out of the
# WAN. Unreachable, the kernel picks a source among the router's addresses and
# looks again with it, as it does without sing-box.
sing_box_local_rule() {
	for sing_box_family in -4 -6; do
		ip "${sing_box_family}" rule add iif lo unreachable pref "${SING_BOX_LOCAL_RULE}" || return 1
	done
}

# sing_box_clean: whatever a sing-box that is gone left in the kernel removed: a
# sing-box that is killed leaves its table, which sends TCP to a port nothing
# listens on, and the routing rules, one of sing-box's to a table of its own.
sing_box_clean() {
	nft delete table inet "${SING_BOX_TABLE}" 2>/dev/null
	for sing_box_family in -4 -6; do
		for sing_box_table in $(ip "${sing_box_family}" rule show pref 1 2>/dev/null |
			awk '{ for (i = 1; i < NF; i++) if ($i == "lookup") print $(i + 1) }'); do
			ip "${sing_box_family}" route flush table "${sing_box_table}" 2>/dev/null
		done
		for sing_box_rule in ${SING_BOX_RULES}; do
			while ip "${sing_box_family}" rule del pref "${sing_box_rule}" 2>/dev/null; do :; done
		done
	done
	return 0
}
