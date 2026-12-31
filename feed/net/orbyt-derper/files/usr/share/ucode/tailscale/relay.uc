// tailscale.relay: shared configuration constants, input and port-collision
// validation, and client configuration snippet builders for Orbyt's Tailscale
// UDP Peer Relay and local DERP/STUN server.
'use strict';

import { popen, readfile } from 'fs';
import { cursor } from 'uci';

export const DERPER_CONFIG = '/etc/config/derper';
export const DERPER_STATE = '/var/run/derper/state.json';
export const DERPER_KEY = '/etc/derper/derper.key';
export const DERPER_CERT_DIR = '/var/run/derper/certs';
export const DERPER_SELFSIGNED_DIR = '/etc/derper/selfsigned';
export const ACME_CERT_DIR = '/etc/ssl/acme';

export const DEFAULTS = {
	enabled: false,
	hostname: '',
	port: 8443,
	stun: true,
	stun_port: 3478,
	verify_clients: true,
	region_id: 900,
	region_code: 'orbyt',
	region_name: 'Orbyt',
};

const LABEL = /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/;
const REGION_CODE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/;

// quoted(word): single-quote word for safe shell execution.
function quoted(word) {
	return `'${replace(`${word ?? ''}`, "'", "'\\''")}'`;
}

// command_json(command): run command, discard stderr, and parse stdout as JSON.
function command_json(command) {
	let pipe = popen(`${command} 2>/dev/null`);
	let text = pipe?.read('all') ?? '';

	if ((pipe?.close() ?? -1) != 0 || !length(trim(text)))
		return null;

	try {
		let parsed = json(text);

		return type(parsed) == 'object' ? parsed : null;
	}
	catch (e) {
		return null;
	}
}

// parse_bool(value, fallback): convert UCI or JSON booleans into true/false, or
// null when malformed.
function parse_bool(value, fallback) {
	if (value == null)
		return fallback;

	if (type(value) == 'bool')
		return value;

	if (value === 1 || value === '1' || value === 'true')
		return true;

	if (value === 0 || value === '0' || value === 'false')
		return false;

	return null;
}

// keyname(host): strip characters derper's manual cert manager removes when
// resolving <keyname>.crt and <keyname>.key inside certdir.
export function keyname(host) {
	return replace(`${host ?? ''}`, /[^A-Za-z0-9.-]/g, '');
}

// valid_port(value): verify that value is an integer TCP/UDP port in 1..65535.
export function valid_port(value) {
	if (type(value) == 'int')
		return value >= 1 && value <= 65535;

	if (type(value) != 'string' || !match(value, /^[1-9][0-9]{0,4}$/))
		return false;

	let port = int(value, 10);

	return port >= 1 && port <= 65535;
}

// valid_hostname(host): verify that host is a valid RFC 1123 DNS hostname (not
// an IP literal or wildcard).
export function valid_hostname(host) {
	if (type(host) != 'string' || !length(host) || length(host) > 253)
		return false;

	let labels = split(host, '.');

	for (let label in labels)
		if (!length(label) || length(label) > 63 || !match(label, LABEL))
			return false;

	return !match(labels[length(labels) - 1], /^[0-9]+$/);
}

// valid_endpoint(ep): verify a static Peer Relay endpoint (IPv4:port or [IPv6]:port).
export function valid_endpoint(ep) {
	if (type(ep) != 'string' || !length(ep))
		return false;

	if (substr(ep, 0, 1) == '[') {
		let parts = match(ep, /^\[([^\]]+)\]:([1-9][0-9]{0,4})$/);

		return parts != null && length(iptoarr(parts[1])) == 16 && valid_port(parts[2]);
	}

	let parts = match(ep, /^([^:\[\]]+):([1-9][0-9]{0,4})$/);

	return parts != null && length(iptoarr(parts[1])) == 4 && valid_port(parts[2]);
}

// valid_region_code(code): verify a short DERP region code (e.g. "orbyt").
export function valid_region_code(code) {
	return type(code) == 'string' && match(code, REGION_CODE) != null;
}

// valid_region_name(name): verify a human-readable DERP region name.
export function valid_region_name(name) {
	return type(name) == 'string' &&
		length(trim(name)) > 0 &&
		length(name) <= 64 &&
		!match(name, /[[:cntrl:]]/);
}

// sanitize_label(name): extract and sanitize the leading DNS label of name.
function sanitize_label(name) {
	let first = split(lc(trim(`${name ?? ''}`)), '.')[0] ?? '';
	let cleaned = replace(first, /[^a-z0-9-]+/g, '-');

	cleaned = replace(cleaned, /^-+/, '');
	cleaned = replace(cleaned, /-+$/, '');
	cleaned = substr(cleaned, 0, 63);
	cleaned = replace(cleaned, /-+$/, '');

	return length(cleaned) ? cleaned : 'orbyt';
}

// system_hostname(uci_dir): read the router's configured hostname from UCI or procfs.
function system_hostname(uci_dir) {
	let dir = uci_dir ?? getenv('ORBYT_DERPER_CONFIG_DIR') ?? null;
	let uci = dir ? cursor(dir) : cursor();
	let configured = null;

	uci.foreach('system', 'system', (section) => {
		if (configured == null && length(trim(section.hostname ?? '')))
			configured = trim(section.hostname);
	});

	if (configured != null)
		return configured;

	return trim(readfile('/proc/sys/kernel/hostname') ?? '');
}

// effective_hostname(configured, sys_hostname): return lowercased configured
// hostname when set, or <sanitized-system-hostname>.derp.internal when blank.
export function effective_hostname(configured, sys_hostname) {
	let explicit = lc(trim(`${configured ?? ''}`));

	if (length(explicit))
		return explicit;

	let base = sys_hostname != null ? `${sys_hostname}` : system_hostname(null);

	return `${sanitize_label(base)}.derp.internal`;
}

// add_listen_ports(target, raw, owner): extract trailing port numbers from UCI
// listener specifications ("22", "0.0.0.0:80", "[::]:443", arrays, or lists).
function add_listen_ports(target, raw, owner) {
	if (raw == null)
		return;

	let items = type(raw) == 'array' ? raw : split(`${raw}`, /[[:space:],]+/);

	for (let item in items) {
		let trimmed = trim(`${item ?? ''}`);

		if (!length(trimmed))
			continue;

		let found = match(trimmed, /(^|:)([1-9][0-9]{0,4})$/);

		if (found && valid_port(found[2]))
			target[`${int(found[2], 10)}`] = owner;
	}
}

// parse_ranges(raw, owner): normalize port range specifications ("20000-29999",
// [20000, 29999], or { low, high }) into [ { low, high, owner }, ... ].
function parse_ranges(raw, owner) {
	if (raw == null || raw === '')
		return [];

	if (type(raw) == 'object') {
		if (valid_port(raw.low) && valid_port(raw.high) && +raw.low <= +raw.high)
			return [ { low: +raw.low, high: +raw.high, owner } ];

		return [];
	}

	if (type(raw) == 'array') {
		if (length(raw) == 2 && type(raw[0]) == 'int' && type(raw[1]) == 'int') {
			if (valid_port(raw[0]) && valid_port(raw[1]) && raw[0] <= raw[1])
				return [ { low: raw[0], high: raw[1], owner } ];

			return [];
		}

		let merged = [];

		for (let entry in raw)
			for (let item in parse_ranges(entry, owner))
				push(merged, item);

		return merged;
	}

	let found = [];

	for (let token in split(`${raw}`, /[[:space:],]+/)) {
		let trimmed = trim(token);

		if (!length(trimmed))
			continue;

		let range = match(trimmed, /^([1-9][0-9]{0,4})-([1-9][0-9]{0,4})$/);

		if (range && valid_port(range[1]) && valid_port(range[2]) && +range[1] <= +range[2]) {
			push(found, { low: int(range[1], 10), high: int(range[2], 10), owner });
			continue;
		}

		if (valid_port(trimmed)) {
			let single = int(trimmed, 10);

			push(found, { low: single, high: single, owner });
		}
	}

	return found;
}

// reserved_ports(opts): collect TCP/UDP ports and NAT port ranges reserved on
// the router, with optional overrides and self-exclusion flags for validation
// and hermetic unit tests.
export function reserved_ports(opts) {
	let options = type(opts) == 'object' ? opts : {};
	let uci_dir = options.uci_dir ?? getenv('ORBYT_DERPER_CONFIG_DIR') ?? null;
	let uci = uci_dir ? cursor(uci_dir) : cursor();

	let tcp = {
		'53': 'dnsmasq',
	};
	let udp = {
		'53': 'dnsmasq',
		'67': 'dhcp',
		'68': 'dhcp',
		'546': 'dhcpv6',
		'547': 'dhcpv6',
	};
	let ranges = [];

	uci.foreach('dropbear', 'dropbear', (section) => {
		if (section.enable == '0' || section.enabled == '0')
			return;

		add_listen_ports(tcp, section.Port ?? '22', 'dropbear');
	});

	uci.foreach('uhttpd', 'uhttpd', (section) => {
		add_listen_ports(tcp, section.listen_http, 'uhttpd');
		add_listen_ports(tcp, section.listen_https, 'uhttpd');
	});

	let has_ksmbd = false;

	uci.foreach('ksmbd', null, (section) => {
		if (section['.type'] == 'globals' && (section.enabled == '0' || section.enable == '0'))
			return;

		has_ksmbd = true;
	});

	if (has_ksmbd)
		tcp['445'] = 'ksmbd';

	if ('wg_port' in options) {
		if (valid_port(options.wg_port))
			udp[`${int(options.wg_port, 10)}`] = 'wireguard';
	}
	else {
		let wg_port = uci.get('network', 'wg0', 'listen_port');

		if (valid_port(wg_port))
			udp[`${int(wg_port, 10)}`] = 'wireguard';
	}

	if ('tailscale_port' in options) {
		if (valid_port(options.tailscale_port))
			udp[`${int(options.tailscale_port, 10)}`] = 'tailscale';
	}
	else {
		let ts_port = uci.get('tailscale', 'settings', 'port');

		if (valid_port(ts_port))
			udp[`${int(ts_port, 10)}`] = 'tailscale';
	}

	if ('einat_range' in options) {
		ranges = parse_ranges(options.einat_range, 'einat');
	}
	else if (uci.get('einat', 'config', 'enabled') == '1') {
		ranges = parse_ranges(uci.get('einat', 'config', 'ports'), 'einat');
	}

	if (!options.exclude_derper) {
		if ('derp_port' in options || 'derp_stun_port' in options) {
			if (valid_port(options.derp_port))
				tcp[`${int(options.derp_port, 10)}`] = 'derper';

			if (valid_port(options.derp_stun_port))
				udp[`${int(options.derp_stun_port, 10)}`] = 'derper-stun';
		}
		else {
			let derp = uci.get_all('derper', 'config');

			if (derp?.enabled == '1') {
				let derp_port = derp.port ?? DEFAULTS.port;

				if (valid_port(derp_port))
					tcp[`${int(derp_port, 10)}`] = 'derper';

				if ((derp.stun ?? '1') == '1') {
					let stun_port = derp.stun_port ?? DEFAULTS.stun_port;

					if (valid_port(stun_port))
						udp[`${int(stun_port, 10)}`] = 'derper-stun';
				}
			}
		}
	}

	if (!options.exclude_relay) {
		if ('peer_relay_port' in options) {
			if (valid_port(options.peer_relay_port))
				udp[`${int(options.peer_relay_port, 10)}`] = 'tailscale-relay';
		}
		else {
			let ts_bin = getenv('ORBYT_TAILSCALE_BIN');

			if (ts_bin || !uci_dir) {
				let got = command_json(`${quoted(ts_bin ?? 'tailscale')} get --json`);
				let relay_port = got?.['relay-server-port'];

				if (valid_port(relay_port))
					udp[`${int(relay_port, 10)}`] = 'tailscale-relay';
			}
		}
	}

	return { tcp, udp, ranges };
}

// check_port_conflict(proto, port, reserved): return null when port is free on
// proto ('tcp' or 'udp'), or a descriptive conflict reason otherwise.
export function check_port_conflict(proto, port, reserved) {
	let kind = lc(`${proto ?? ''}`);

	if (kind != 'tcp' && kind != 'udp')
		return `unsupported protocol '${proto}'`;

	if (!valid_port(port))
		return `invalid ${uc(kind)} port`;

	let num = int(port, 10);
	let table = reserved ?? reserved_ports();
	let owner = table?.[kind]?.[`${num}`];

	if (owner)
		return `${uc(kind)} port ${num} conflicts with ${owner}`;

	for (let range in table?.ranges ?? [])
		if (num >= range.low && num <= range.high)
			return `${uc(kind)} port ${num} overlaps ${range.owner} port range ${range.low}-${range.high}`;

	return null;
}

// valid_region_id(value): verify a custom DERP region ID in 900..65535.
function valid_region_id(value) {
	if (type(value) == 'int')
		return value >= 900 && value <= 65535;

	if (type(value) != 'string' || !match(value, /^[1-9][0-9]{0,4}$/))
		return false;

	let id = int(value, 10);

	return id >= 900 && id <= 65535;
}

// validate_derp(cfg, reserved): validate a DERP server configuration against
// syntax rules and reserved router ports.
export function validate_derp(cfg, reserved) {
	if (type(cfg) != 'object')
		return { ok: false, field: 'config', error: 'invalid DERP configuration' };

	let enabled = parse_bool(cfg.enabled, DEFAULTS.enabled);

	if (enabled == null)
		return { ok: false, field: 'enabled', error: 'invalid DERP enabled flag' };

	if (cfg.hostname != null && type(cfg.hostname) != 'string')
		return { ok: false, field: 'hostname', error: 'invalid DERP hostname' };

	let hostname = lc(trim(cfg.hostname ?? DEFAULTS.hostname));

	if (length(hostname) && !valid_hostname(hostname))
		return { ok: false, field: 'hostname', error: 'invalid DERP hostname' };

	let raw_port = cfg.port ?? DEFAULTS.port;

	if (!valid_port(raw_port))
		return { ok: false, field: 'port', error: 'DERP TCP port must be between 1 and 65535' };

	let port = int(raw_port, 10);
	let stun = parse_bool(cfg.stun, DEFAULTS.stun);

	if (stun == null)
		return { ok: false, field: 'stun', error: 'invalid DERP STUN flag' };

	let raw_stun_port = cfg.stun_port ?? DEFAULTS.stun_port;

	if (!valid_port(raw_stun_port))
		return { ok: false, field: 'stun_port', error: 'STUN UDP port must be between 1 and 65535' };

	let stun_port = int(raw_stun_port, 10);
	let verify_clients = parse_bool(cfg.verify_clients, DEFAULTS.verify_clients);

	if (verify_clients == null)
		return { ok: false, field: 'verify_clients', error: 'invalid client verification flag' };

	let raw_region_id = cfg.region_id ?? DEFAULTS.region_id;

	if (!valid_region_id(raw_region_id))
		return { ok: false, field: 'region_id', error: 'DERP region ID must be between 900 and 65535' };

	let region_id = int(raw_region_id, 10);
	let region_code = cfg.region_code ?? DEFAULTS.region_code;

	if (!valid_region_code(region_code))
		return { ok: false, field: 'region_code', error: 'invalid DERP region code' };

	let raw_region_name = cfg.region_name ?? DEFAULTS.region_name;

	if (!valid_region_name(raw_region_name))
		return { ok: false, field: 'region_name', error: 'invalid DERP region name' };

	let region_name = trim(raw_region_name);

	if (enabled) {
		let table = reserved ?? reserved_ports({ exclude_derper: true });
		let tcp_conflict = check_port_conflict('tcp', port, table);

		if (tcp_conflict)
			return { ok: false, field: 'port', error: tcp_conflict };

		if (stun) {
			let udp_conflict = check_port_conflict('udp', stun_port, table);

			if (udp_conflict)
				return { ok: false, field: 'stun_port', error: udp_conflict };
		}
	}

	return {
		ok: true,
		config: {
			enabled,
			hostname,
			port,
			stun,
			stun_port,
			verify_clients,
			region_id,
			region_code,
			region_name,
		},
	};
}

// validate_relay(relay_port, relay_endpoints, reserved): validate Tailscale UDP
// Peer Relay port and static IP:port endpoints.
export function validate_relay(relay_port, relay_endpoints, reserved) {
	let port_num = null;

	if (relay_port != null && relay_port !== '') {
		if (!valid_port(relay_port))
			return { ok: false, field: 'relay_port', error: 'peer relay UDP port must be between 1 and 65535' };

		port_num = int(relay_port, 10);

		let table = reserved ?? reserved_ports({ exclude_relay: true });
		let conflict = check_port_conflict('udp', port_num, table);

		if (conflict)
			return { ok: false, field: 'relay_port', error: conflict };
	}

	let endpoints = [];

	if (relay_endpoints != null && relay_endpoints !== '') {
		if (type(relay_endpoints) == 'string') {
			endpoints = filter(map(split(relay_endpoints, ','), trim), length);
		}
		else if (type(relay_endpoints) == 'array') {
			for (let item in relay_endpoints) {
				if (type(item) != 'string')
					return { ok: false, field: 'relay_endpoints', error: 'invalid static endpoint' };

				let trimmed = trim(item);

				if (!length(trimmed))
					return { ok: false, field: 'relay_endpoints', error: 'static endpoint cannot be empty' };

				push(endpoints, trimmed);
			}
		}
		else {
			return { ok: false, field: 'relay_endpoints', error: 'invalid static endpoints list' };
		}
	}

	if (length(endpoints) > 32)
		return { ok: false, field: 'relay_endpoints', error: 'too many static endpoints' };

	for (let ep in endpoints)
		if (!valid_endpoint(ep))
			return { ok: false, field: 'relay_endpoints', error: `invalid static endpoint '${ep}'` };

	return {
		ok: true,
		relay_port: port_num != null ? `${port_num}` : '',
		port: port_num,
		relay_endpoints: endpoints,
	};
}

// yaml_scalar(text): encode text as a YAML 1.2 double-quoted string scalar.
function yaml_scalar(text) {
	return sprintf('%J', `${text ?? ''}`);
}

// build_snippets(cfg, state, wan): build Tailscale ACL derpMap JSON and
// Headscale custom DERP regions YAML snippets, or null when DERP is inactive.
export function build_snippets(cfg, state, wan) {
	if (type(cfg) != 'object' || type(state) != 'object')
		return null;

	if ('enabled' in cfg && parse_bool(cfg.enabled, false) !== true)
		return null;

	let configured_hostname = lc(trim(`${cfg.hostname ?? state.configured_hostname ?? ''}`));
	let host = lc(trim(`${state.hostname ?? (length(configured_hostname) ? configured_hostname : '')}`));

	if (!length(host))
		return null;

	if (state.mode == 'self_signed' && !length(trim(`${state.sha256 ?? ''}`)))
		return null;

	let region_id = int(cfg.region_id ?? DEFAULTS.region_id, 10);
	let region_code = `${cfg.region_code ?? DEFAULTS.region_code}`;
	let region_name = `${cfg.region_name ?? DEFAULTS.region_name}`;
	let derp_port = int(cfg.port ?? state.port ?? DEFAULTS.port, 10);
	let stun = parse_bool(cfg.stun ?? state.stun, DEFAULTS.stun) === true;
	let stun_port = stun ? int(cfg.stun_port ?? state.stun_port ?? DEFAULTS.stun_port, 10) : -1;
	let node_name = `${region_id}a`;
	let has_v4 = configured_hostname == '' && type(wan?.ipv4) == 'string' && length(iptoarr(wan.ipv4)) == 4;
	let has_v6 = configured_hostname == '' && type(wan?.ipv6) == 'string' && length(iptoarr(wan.ipv6)) == 16;
	let ipv4 = has_v4 ? wan.ipv4 : (has_v6 ? 'none' : null);
	let ipv6 = has_v6 ? wan.ipv6 : (has_v4 ? 'none' : null);
	let cert_name = state.mode == 'self_signed' ? `sha256-raw:${lc(trim(state.sha256))}` : null;

	let node = {
		Name: node_name,
		RegionID: region_id,
		HostName: host,
	};

	if (ipv4 != null)
		node.IPv4 = ipv4;

	if (ipv6 != null)
		node.IPv6 = ipv6;

	node.STUNPort = stun_port;
	node.DERPPort = derp_port;

	if (cert_name != null)
		node.CertName = cert_name;

	let regions = {};

	regions[`${region_id}`] = {
		RegionID: region_id,
		RegionCode: region_code,
		RegionName: region_name,
		Nodes: [ node ],
	};

	let tailscale = sprintf('%.2J', {
		derpMap: {
			Regions: regions,
		},
	});

	let yaml_lines = [
		'regions:',
		`  ${region_id}:`,
		`    regionid: ${region_id}`,
		`    regioncode: ${yaml_scalar(region_code)}`,
		`    regionname: ${yaml_scalar(region_name)}`,
		'    nodes:',
		`      - name: ${yaml_scalar(node_name)}`,
		`        regionid: ${region_id}`,
		`        hostname: ${yaml_scalar(host)}`,
	];

	if (ipv4 != null)
		push(yaml_lines, `        ipv4: ${yaml_scalar(ipv4)}`);

	if (ipv6 != null)
		push(yaml_lines, `        ipv6: ${yaml_scalar(ipv6)}`);

	push(yaml_lines, `        stunport: ${stun_port}`);
	push(yaml_lines, `        derpport: ${derp_port}`);

	if (cert_name != null)
		push(yaml_lines, `        certname: ${yaml_scalar(cert_name)}`);

	return {
		tailscale,
		headscale: join('\n', yaml_lines),
	};
}
