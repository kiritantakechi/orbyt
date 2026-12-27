# sing-box: kernel datapath helpers shared by sing-box's init script, wrapper,
# and health check. POSIX sh has no local variables, so internal variables use
# the sing_box_ prefix.
# shellcheck shell=sh disable=SC2034 # sourced by sing-box's init, wrapper, and healthcheck

# shellcheck source=feed/utils/orbyt-daemons/files/orbyt-proxy/lib/functions/orbyt-proxy.sh
. /lib/functions/orbyt-proxy.sh

SING_BOX_TUN=sing-box0
SING_BOX_TABLE=sing-box
SING_BOX_TCP_TABLE=sing-box-tcp
# Policy routing rule priority for router-originated traffic (after main and
# default, ahead of sing-box's fallback at 32769).
SING_BOX_LOCAL_RULE=32768
# All policy routing rule priorities managed by sing-box and its wrapper.
SING_BOX_RULES="1 9000 9001 9002 ${SING_BOX_LOCAL_RULE} 32769"

# sing_box_holds: check whether sing-box's TUN is IFF_UP and its nftables table exists.
sing_box_holds() {
	sing_box_flags=$(cat "/sys/class/net/${SING_BOX_TUN}/flags" 2>/dev/null) &&
		[ "$((sing_box_flags & 1))" -eq 1 ] &&
		nft list table inet "${SING_BOX_TABLE}" >/dev/null 2>&1
}

# sing_box_local_rule: return unreachable for router-originated packets (iif lo)
# unmatched by main or default tables so they do not fall through to sing-box's
# fallback rule at 32769. On IPv6 source-constrained routes installed by netifd,
# an unbound socket's initial route lookup misses main; returning unreachable
# lets the kernel select a router source address and retry in main rather than
# binding the TUN address.
sing_box_local_rule() {
	for sing_box_family in -4 -6; do
		ip "${sing_box_family}" rule add iif lo unreachable pref "${SING_BOX_LOCAL_RULE}" || return 1
	done
}

# sing_box_plain_tcp: strip MPTCP SYN options on LAN-side connections so clients
# negotiate standard TCP immediately rather than waiting for SYN drop fallback
# under auto_redirect.
sing_box_plain_tcp() {
	sing_box_lan=$(printf '%s' "${ORBYT_PROXY_LAN}" | sed 's/\([^ ][^ ]*\)/"\1"/g; s/ /, /g')
	nft -f - <<-EOT
		table inet ${SING_BOX_TCP_TABLE} {
			chain prerouting {
				type filter hook prerouting priority raw; policy accept;
				iifname { ${sing_box_lan} } tcp flags syn / syn,ack tcp option mptcp exists reset tcp option mptcp
			}
		}
	EOT
}

# sing_box_setup: install wrapper routing and nftables rules before sing-box starts.
sing_box_setup() {
	sing_box_local_rule && sing_box_plain_tcp
}

# sing_box_clean: remove all nftables tables, redirect route tables, and policy
# routing rules left by sing-box or its wrapper.
sing_box_clean() {
	for sing_box_table in "${SING_BOX_TABLE}" "${SING_BOX_TCP_TABLE}"; do
		nft delete table inet "${sing_box_table}" 2>/dev/null || true
	done
	for sing_box_family in -4 -6; do
		sing_box_tables=$(ip "${sing_box_family}" rule show pref 1 2>/dev/null |
			awk '{ for (i = 1; i < NF; i++) if ($i == "lookup") print $(i + 1) }' || true)
		for sing_box_table in ${sing_box_tables}; do
			ip "${sing_box_family}" route flush table "${sing_box_table}" 2>/dev/null || true
		done
		for sing_box_rule in ${SING_BOX_RULES}; do
			while ip "${sing_box_family}" rule del pref "${sing_box_rule}" 2>/dev/null; do :; done
		done
	done
	return 0
}
