// luci.tailscale.node: the router's own Tailscale node, its tailnet's peers, the
// settings of the node and its Peer Relay, and fixed operations on them (login,
// logout, up, down, set), all through tailscaled's LocalAPI.
'use strict';

import { LOG_LINES, called, detached, guarded, logged, processes } from 'luci.page';
import { relay_grant } from 'luci.tailscale.snippets';
import { request as localapi } from 'tailscale.localapi';
import { port_conflict } from 'tailscale.ports';

// Syslog tags of the tailscale command's operations and of the daemon.
const TAG = 'tailscale';
const DAEMON = 'tailscaled';
// BackendState values representing an unauthenticated node.
const LOGGED_OUT = [ 'NoState', 'NeedsLogin' ];
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
// Default routes, which a node advertises to offer itself as an exit node.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];
const SERVER = /^(https?:\/\/([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// Allowed scheme pattern for interactive login URLs surfaced to the browser.
const LOGIN_URL = /^https?:\/\//;
// Printable non-whitespace auth key characters; length checked separately
// because POSIX BRE/ERE repetition bounds top out at 255 in musl.
const AUTH_KEY = /^[[:graph:]]*$/;
const AUTH_KEY_LENGTH = 512;
// Peer Relay's port: empty for none, 0 for a random one.
const RELAY_PORT = /^(0|[1-9][0-9]{0,4})?$/;
// Upper bound on the routes and on the static endpoints.
const MAX_ENTRIES = 32;

// replied(answer, failure): convert tailscaled's answer into an operation reply.
function replied(answer, failure) {
	return answer.ok ? { ok: true } : { error: failure, output: answer.output };
}

// tailscale_status(): return tailscaled's status, or null when it is down.
function tailscale_status() {
	let answer = localapi('GET', 'status');

	return answer.ok ? answer.body : null;
}

// logged_in(status): return whether status represents an authenticated node.
function logged_in(status) {
	return !(status.BackendState in LOGGED_OUT);
}

// tailscale_settings(): read the settings of the node and its Peer Relay, whose
// port is empty while it is off, or null when tailscaled is down.
function tailscale_settings() {
	let answer = localapi('GET', 'prefs');

	if (!answer.ok)
		return null;

	let routes = answer.body.AdvertiseRoutes ?? [];

	return {
		hostname: answer.body.Hostname ?? '',
		routes: filter(routes, (route) => !(route in EXIT_ROUTES)),
		exit_node: length(filter(routes, (route) => route in EXIT_ROUTES)) == length(EXIT_ROUTES),
		accept_routes: answer.body.RouteAll === true,
		relay_port: `${answer.body.RelayServerPort ?? ''}`,
		relay_endpoints: answer.body.RelayServerStaticEndpoints ?? []
	};
}

// route_valid(route): verify that route is a valid non-default IPv4 or IPv6 CIDR prefix.
function route_valid(route) {
	if (type(route) != 'string' || route in EXIT_ROUTES)
		return false;

	let parts = match(route, /^([^\/]+)\/([0-9]{1,3})$/);

	if (!parts || match(parts[2], /^0[0-9]/))
		return false;

	let bytes = iptoarr(parts[1]);
	let prefix = +parts[2];

	return bytes != null && prefix > 0 && prefix <= 8 * length(bytes);
}

// endpoint_valid(endpoint): verify that endpoint is an address and port, as
// 198.51.100.1:41642 or [2001:db8::1]:41642.
function endpoint_valid(endpoint) {
	let parts = type(endpoint) == 'string'
		? match(endpoint, /^([0-9.]+|\[([0-9A-Fa-f:.]+)\]):([1-9][0-9]{0,4})$/)
		: null;

	return parts != null && +parts[3] <= 65535 && length(iptoarr(parts[2] ?? parts[1])) == (parts[2] ? 16 : 4);
}

// entries_valid(entries, valid): verify that entries is a list of valid ones.
function entries_valid(entries, valid) {
	return type(entries) == 'array' && length(entries) <= MAX_ENTRIES &&
		length(filter(entries, (entry) => !valid(entry))) == 0;
}

// settings_valid(settings): validate the settings of the node and its Peer Relay.
function settings_valid(settings) {
	return type(settings.hostname) == 'string' && match(settings.hostname, HOSTNAME) &&
		entries_valid(settings.routes, route_valid) &&
		type(settings.exit_node) == 'bool' && type(settings.accept_routes) == 'bool' &&
		type(settings.relay_port) == 'string' && match(settings.relay_port, RELAY_PORT) &&
		+settings.relay_port <= 65535 &&
		entries_valid(settings.relay_endpoints, endpoint_valid);
}

// lan_prefix(): compute the primary LAN IPv4 subnet in CIDR notation, or null when unaddressed.
function lan_prefix() {
	let address = called('network.interface.lan', 'status')?.['ipv4-address']?.[0];
	let bytes = address ? iptoarr(address.address) : null;

	if (!bytes)
		return null;

	for (let i = 0; i < 4; i++)
		bytes[i] &= (0xff00 >> min(8, max(0, address.mask - 8 * i))) & 0xff;

	return `${arrtoip(bytes)}/${address.mask}`;
}

// node(found): project tailscale status node fields used by the UI.
function node(found) {
	return {
		name: found.HostName,
		dns: rtrim(found.DNSName ?? '', '.'),
		addresses: found.TailscaleIPs ?? [],
		os: found.OS,
		online: found.Online,
		seen: found.LastSeen,
		address: found.CurAddr,
		// tailscaled adds the relayed connection's number, as in :vni:1.
		peer_relay: replace(found.PeerRelay ?? '', /:vni:[0-9]+$/, ''),
		relay: found.Relay,
		routes: filter(found.PrimaryRoutes ?? [], (route) => !(route in EXIT_ROUTES)),
		exit_node: found.ExitNodeOption,
		expiry: found.KeyExpiry
	};
}

// node_is(joined, operation): guard an operation requiring logged_in == joined
// while tailscaled is running and no logout is in progress.
function node_is(joined, operation) {
	return guarded(() => {
		let status = tailscale_status();

		if (!status)
			return { error: 'stopped' };

		if (logged_in(status) != joined)
			return { error: joined ? 'logged_out' : 'logged_in' };

		return length(processes('tailscale', 'logout')) ? { error: 'running' } : null;
	}, operation);
}

// node_status(): report the node, its peers, its settings and its Peer Relay, or
// what the daemon last logged when it is down.
export function node_status() {
	let status = tailscale_status();

	if (!status)
		return { running: false, log: logged(LOG_LINES, DAEMON) };

	let self = logged_in(status) && status.Self ? node(status.Self) : null;

	return {
		running: true,
		state: status.BackendState,
		logged_in: logged_in(status),
		login_url: match(status.AuthURL ?? '', LOGIN_URL) ? status.AuthURL : null,
		log: logged(LOG_LINES, TAG),
		tailnet: status.CurrentTailnet?.Name,
		self,
		health: status.Health ?? [],
		peers: map(values(status.Peer ?? {}), node),
		settings: tailscale_settings(),
		lan: lan_prefix(),
		// Whether Peer Relay listens, and what lets the peers use it.
		relaying: localapi('GET', 'debug-peer-relay-sessions').body?.UDPPort != null,
		grant: relay_grant(self)
	};
}

export const methods = {
	// Log in with an auth key, or have tailscaled ask the control server for a
	// login link. The node keeps its settings; DNS stays with dnsmasq.
	login: node_is(false, {
		args: { server: '', key: '' },
		call: function(request) {
			let server = request.args?.server ?? '', key = request.args?.key ?? '';

			if (type(server) != 'string' || !match(server, SERVER))
				return { error: 'login' };

			if (type(key) != 'string' || !match(key, AUTH_KEY) || length(key) > AUTH_KEY_LENGTH)
				return { error: 'login' };

			let answer = localapi('GET', 'prefs');

			if (answer.ok)
				answer = localapi('POST', 'start', {
					AuthKey: key,
					UpdatePrefs: { ...answer.body, ControlURL: server, WantRunning: true, LoggedOut: false, CorpDNS: false }
				});

			if (answer.ok)
				answer = localapi('POST', 'login-interactive');

			return replied(answer, 'login');
		}
	}),

	// The control server may take longer to answer than rpcd waits.
	logout: node_is(true, {
		call: () => detached('tailscale logout', TAG)
	}),

	up: node_is(true, {
		call: () => replied(localapi('PATCH', 'prefs', { WantRunning: true, WantRunningSet: true }), 'up')
	}),

	down: node_is(true, {
		call: () => replied(localapi('PATCH', 'prefs', { WantRunning: false, WantRunningSet: true }), 'down')
	}),

	// Apply the given settings, the others staying as they are.
	set: {
		args: { settings: {} },
		call: function(request) {
			let current = tailscale_settings();

			if (!current)
				return { error: 'stopped' };

			let settings = { ...current, ...(request.args?.settings ?? {}) };

			if (!settings_valid(settings))
				return { error: 'settings' };

			// tailscaled itself holds the port that the relay has now.
			let conflict = settings.relay_port != current.relay_port && +settings.relay_port
				? port_conflict('udp', +settings.relay_port)
				: null;

			if (conflict)
				return { error: 'relay_port', output: conflict };

			return replied(localapi('PATCH', 'prefs', {
				Hostname: settings.hostname,
				HostnameSet: true,
				AdvertiseRoutes: uniq([ ...settings.routes, ...(settings.exit_node ? EXIT_ROUTES : []) ]),
				AdvertiseRoutesSet: true,
				RouteAll: settings.accept_routes,
				RouteAllSet: true,
				RelayServerPort: length(settings.relay_port) ? +settings.relay_port : null,
				RelayServerPortSet: true,
				RelayServerStaticEndpoints: uniq(settings.relay_endpoints),
				RelayServerStaticEndpointsSet: true
			}), 'set');
		}
	}
};
