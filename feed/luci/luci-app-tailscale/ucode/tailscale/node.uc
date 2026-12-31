// luci.tailscale.node: local Tailscale node status, tailnet peer projection,
// editable node and UDP peer-relay preferences, and fixed CLI lifecycle
// operations (login, logout, up, down, set) with dynamic firewall set
// reconciliation.
'use strict';

import { glob, open, unlink } from 'fs';
import { LOG_LINES, answered, detached, logged, output, parsed, processes, quoted, run } from 'luci.page';
import { reserved_ports, validate_relay } from 'tailscale.relay';
import { connect } from 'ubus';

// Syslog tag for Tailscale operations.
const TAG = 'tailscale';
// Firewall helper reconciling dynamic WAN relay port sets.
const FIREWALL = '/usr/libexec/orbyt-tailscale-firewall';
// Diagnostic substring printed when tailscaled is not reachable.
const TAILSCALE_DOWN = /failed to connect to local tailscaled/;
// BackendState values representing an unauthenticated node.
const LOGGED_OUT = [ 'NoState', 'NeedsLogin' ];
// Prefix for root-only temporary auth-key files used during detached login.
const TAILSCALE_KEY = '/tmp/luci-tailscale';
// Prefix for in-flight detached login marker files held until post-login hooks finish.
const LOGIN_PENDING = '/var/run/luci-tailscale-login';
// Maximum wait for interactive link authentication before timing out.
const LOGIN_TIMEOUT = '10m';
// Synchronous wait bound in seconds for tailscale up when already logged in.
const UP_TIMEOUT = 5;
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
// Default routes managed exclusively through advertise-exit-node.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];
const SERVER = /^(https?:\/\/([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// Allowed scheme pattern for interactive login URLs surfaced to the browser.
const LOGIN_URL = /^https?:\/\//;
// Printable non-whitespace auth key characters; length checked separately
// because POSIX BRE/ERE repetition bounds top out at 255 in musl.
const AUTH_KEY = /^[[:graph:]]*$/;
const AUTH_KEY_LENGTH = 512;

// tailscale_status(): return parsed tailscale status JSON, or null when tailscaled is down.
export function tailscale_status() {
	let found = parsed(output('tailscale status --json'));

	return type(found) == 'object' ? found : null;
}

// logged_in(status): return whether status represents an authenticated node.
export function logged_in(status) {
	return status != null && !(status.BackendState in LOGGED_OUT);
}

// tailscale_settings(): read editable node and peer-relay preferences via tailscale get.
export function tailscale_settings() {
	let got = parsed(output('tailscale get --json')) ?? {};
	let port = got['relay-server-port'];

	return {
		hostname: got.hostname ?? '',
		routes: filter(split(got['advertise-routes'] ?? '', ','), length),
		exit_node: got['advertise-exit-node'] === true,
		accept_routes: got['accept-routes'] === true,
		relay_port: port != null && `${port}` != '0' ? `${port}` : '',
		relay_endpoints: filter(split(got['relay-server-static-endpoints'] ?? '', ','), length)
	};
}

// up_flags(settings): format node flags accepted by both tailscale up and tailscale set.
function up_flags(settings) {
	return join(' ', [
		`--hostname=${quoted(settings.hostname)}`,
		`--advertise-routes=${quoted(join(',', settings.routes))}`,
		`--advertise-exit-node=${settings.exit_node}`,
		`--accept-routes=${settings.accept_routes}`
	]);
}

// relay_flags(settings): format peer-relay flags accepted by tailscale set.
function relay_flags(settings) {
	return join(' ', [
		`--relay-server-port=${quoted(settings.relay_port ?? '')}`,
		`--relay-server-static-endpoints=${quoted(join(',', settings.relay_endpoints ?? []))}`
	]);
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

// settings_valid(settings): validate node preferences received from the web UI.
function settings_valid(settings) {
	return type(settings) == 'object' &&
		type(settings.hostname) == 'string' && match(settings.hostname, HOSTNAME) &&
		type(settings.routes) == 'array' && length(settings.routes) <= 32 &&
		length(filter(settings.routes, (route) => !route_valid(route))) == 0 &&
		type(settings.exit_node) == 'bool' && type(settings.accept_routes) == 'bool';
}

// secret(path, text): write text to a newly created 0600 file owned by root,
// unlinking path on partial write so truncated files never linger.
function secret(path, text) {
	let file = open(path, 'wx', 0o600);

	if (!file)
		return false;

	let content = `${text}\n`;
	let written = file.write(content);

	file.close();

	if (written != length(content)) {
		unlink(path);

		return false;
	}

	return true;
}

// lan_prefix(): compute the primary LAN IPv4 subnet in CIDR notation, or null when unaddressed.
function lan_prefix() {
	let connection = connect();
	let address = connection?.call('network.interface.lan', 'status')?.['ipv4-address']?.[0];

	connection?.disconnect();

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
		peer_relay: found.PeerRelay ?? '',
		relay: found.Relay,
		routes: filter(found.PrimaryRoutes ?? [], (route) => !(route in EXIT_ROUTES)),
		exit_node: found.ExitNodeOption,
		expiry: found.KeyExpiry
	};
}

// node_guard(joined): verify that tailscaled is running with logged_in == joined
// and no logout is currently in flight.
function node_guard(joined) {
	let status = tailscale_status();

	if (!status)
		return { error: 'stopped' };

	if (logged_in(status) != joined)
		return { error: joined ? 'logged_out' : 'logged_in' };

	return length(processes('tailscale', 'logout')) ? { error: 'running' } : null;
}

// node_status(): read local node status, peers, preferences, and primary LAN CIDR.
export function node_status() {
	let status = tailscale_status();

	if (!status) {
		let said = run('tailscale status').output;

		return { running: false, unreachable: match(said, TAILSCALE_DOWN) ? null : said };
	}

	let settling = status.BackendState == 'Running' && length(glob(`${LOGIN_PENDING}-*`) ?? []) > 0;
	let authenticated = logged_in(status);

	return {
		running: true,
		state: settling ? 'Starting' : status.BackendState,
		logged_in: authenticated,
		login_url: match(status.AuthURL ?? '', LOGIN_URL) ? status.AuthURL : null,
		log: logged(LOG_LINES, TAG),
		tailnet: status.CurrentTailnet?.Name,
		self: authenticated && status.Self ? node(status.Self) : null,
		health: status.Health ?? [],
		peers: map(values(status.Peer ?? {}), node),
		settings: tailscale_settings(),
		lan: lan_prefix()
	};
}

// node_login(request): authenticate via interactive link or root-only auth-key
// file, reapplying peer-relay settings cleared by tailscale up --reset and
// reconciling dynamic WAN firewall sets before reporting Running.
export function node_login(request) {
	let refused = node_guard(false);

	if (refused)
		return refused;

	let server = request?.args?.server ?? '', key = request?.args?.key ?? '';

	if (type(server) != 'string' || !match(server, SERVER))
		return { error: 'login' };

	if (type(key) != 'string' || !match(key, AUTH_KEY) || length(key) > AUTH_KEY_LENGTH)
		return { error: 'login' };

	let current = tailscale_settings();
	let flags = [ '--reset', '--force-reauth', up_flags(current), '--accept-dns=false', `--timeout=${LOGIN_TIMEOUT}` ];

	if (length(server))
		push(flags, `--login-server=${quoted(server)}`);

	let waiting = processes('tailscale', 'up');

	if (length(waiting))
		run(`kill ${join(' ', waiting)}`);

	let stamp = join('', clock());
	let pending = `${LOGIN_PENDING}-${stamp}`;
	let marker = open(pending, 'wx', 0o600);

	if (!marker)
		return { error: 'login' };

	marker.close();

	let safePending = quoted(pending);
	let cleanup = [ safePending ];
	let up = `tailscale up ${join(' ', flags)}`;
	let post = '';

	if (length(key)) {
		let file = `${TAILSCALE_KEY}-${stamp}.key`;

		if (!secret(file, key)) {
			unlink(pending);

			return { error: 'login' };
		}

		let safeFile = quoted(file);

		push(cleanup, safeFile);
		up = `${up} --auth-key=${quoted(`file:${file}`)}`;
		post = `rm -f ${safeFile}; `;
	}

	let restore = (length(current.relay_port) || length(current.relay_endpoints))
		? `[ "$rc" -eq 0 ] && tailscale set ${relay_flags(current)}; `
		: '';
	let trap = quoted(`rm -f ${join(' ', cleanup)}`);
	let command = `trap ${trap} EXIT INT TERM HUP; ${up}; rc=$?; ${post}${restore}${FIREWALL}`;

	return detached(command, TAG);
}

// node_logout(): leave the tailnet and reconcile dynamic WAN relay sets.
export function node_logout() {
	let refused = node_guard(true);

	return refused ?? detached(`tailscale logout; ${FIREWALL}`, TAG);
}

// node_up(): reconnect an authenticated node and reconcile dynamic WAN relay sets.
export function node_up() {
	let refused = node_guard(true);

	if (refused)
		return refused;

	let found = run(`timeout ${UP_TIMEOUT} tailscale up`);
	let state = tailscale_status()?.BackendState;

	run(FIREWALL);

	return state != null && state != 'Stopped' ? { ok: true } : { error: 'up', output: found.output };
}

// node_down(): disconnect an authenticated node and remove its peer-relay port from WAN.
export function node_down() {
	let refused = node_guard(true);

	if (refused)
		return refused;

	let found = run('tailscale down');

	run(FIREWALL);

	return answered(found, 'down');
}

// node_set(request): validate and apply node and peer-relay preferences, then
// reconcile dynamic WAN relay sets.
export function node_set(request) {
	let settings = request?.args ?? {};

	if (!tailscale_status())
		return { error: 'stopped' };

	if (!settings_valid(settings))
		return { error: 'settings' };

	let relay_port = settings.relay_port ?? '';
	let relay_endpoints = settings.relay_endpoints ?? [];

	if (type(relay_port) != 'string' || type(relay_endpoints) != 'array')
		return { error: 'settings' };

	let checked = validate_relay(relay_port, relay_endpoints, reserved_ports({ exclude_relay: true }));

	if (!checked?.ok)
		return { error: checked?.field == 'relay_port' ? 'relay_port' : 'settings', output: checked?.error ?? '' };

	let found = run(`tailscale set ${up_flags(settings)} ${relay_flags(checked)}`);

	run(FIREWALL);

	return answered(found, 'set');
}
