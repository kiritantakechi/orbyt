# orbyt-proxy: which backend runs the proxy, and what the scripts that depend on
# the proxy ask of it, whichever backend it is (sing-box-backend D2). POSIX sh,
# so no locals: the variables keep an orbyt_proxy_ prefix.
# shellcheck shell=sh disable=SC2034 # for the scripts that source this

# The LAN side, which the backend binds as each device appears: br-lan, the
# container bridge, the tailnet's device and WireGuard's.
ORBYT_PROXY_LAN="br-lan podman0 tailscale0 wg0"
# The bypass mark: a packet the router sends that carries it leaves the WAN as
# it is, whatever the rules say. The backend's own connections carry it, and
# orbyt-proxy's; a WireGuard interface gives it to its own packets (option
# fwmark), so they go direct; a LAN host's packets never carry it. sing-box
# takes it as its output mark (auto_redirect_output_mark) and compares this
# bit, honk as its socket mark (so_mark_from_dae, its default) and compares the
# whole mark.
ORBYT_PROXY_BYPASS_MARK=0x100

# orbyt_proxy_backend: the backend the proxy runs, sing-box or honk: option
# backend of /etc/config/orbyt-proxy, sing-box without one.
orbyt_proxy_backend() {
	uci -q get orbyt-proxy.proxy.backend || echo sing-box
}

# orbyt_proxy_enabled: whether the proxy is on: the backend's init is there and
# enabled, so it starts at boot.
orbyt_proxy_enabled() {
	orbyt_proxy_init=/etc/init.d/$(orbyt_proxy_backend)
	[ -x "${orbyt_proxy_init}" ] && "${orbyt_proxy_init}" enabled
}

# orbyt_proxy_holds: whether the backend's datapath is in place, so that the
# router's own traffic goes by the proxy's rules.
orbyt_proxy_holds() {
	"/etc/init.d/$(orbyt_proxy_backend)" holds
}
