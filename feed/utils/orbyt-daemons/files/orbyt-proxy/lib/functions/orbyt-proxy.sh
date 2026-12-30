# orbyt-proxy: shared constants and status queries for the active proxy backend.
# POSIX sh has no local variables, so internal variables use the orbyt_proxy_ prefix.
# shellcheck shell=sh disable=SC2034 # sourced by proxy backends and healthchecks

# LAN-side interfaces bound by the proxy backend as they appear.
ORBYT_PROXY_LAN="br-lan podman0 tailscale0 wg0"
# Packet mark bypassing proxy redirection on router-originated traffic: set on
# backend outbound sockets, orbyt-proxy subscription fetches, and wg0's fwmark.
ORBYT_PROXY_BYPASS_MARK=0x100
# The networks behind the router, on the LAN, the bridges, and the VPNs. Both
# backends leave them to the kernel ahead of the model's rules: through a
# proxy, a connection would leave from the router's own address, past the
# firewall's zones and outside the VPNs' routing tables.
ORBYT_PROXY_PRIVATE="10.0.0.0/8 100.64.0.0/10 169.254.0.0/16 172.16.0.0/12 192.168.0.0/16 fc00::/7 fe80::/10"

# orbyt_proxy_backend: print the configured proxy backend (default: sing-box).
orbyt_proxy_backend() {
	uci -q get orbyt-proxy.proxy.backend || echo sing-box
}

# orbyt_proxy_enabled: check whether the configured backend's init script is enabled.
orbyt_proxy_enabled() {
	orbyt_proxy_name=$(orbyt_proxy_backend)
	case "${orbyt_proxy_name}" in
		sing-box | honk) ;;
		*) return 1 ;;
	esac
	orbyt_proxy_init="/etc/init.d/${orbyt_proxy_name}"
	[ -x "${orbyt_proxy_init}" ] && "${orbyt_proxy_init}" enabled
}

# orbyt_proxy_holds: check whether the configured backend's kernel datapath is active.
orbyt_proxy_holds() {
	orbyt_proxy_name=$(orbyt_proxy_backend)
	case "${orbyt_proxy_name}" in
		sing-box | honk) ;;
		*) return 1 ;;
	esac
	orbyt_proxy_init="/etc/init.d/${orbyt_proxy_name}"
	[ -x "${orbyt_proxy_init}" ] && "${orbyt_proxy_init}" holds
}
