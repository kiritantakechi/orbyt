#!/usr/bin/ucode
// sing-box-firmware: write the firmware layer of sing-box's configuration
// alongside a validated copy of the rendered proxy configuration.
// Usage: sing-box-firmware <configuration file> <directory> <bypass mark> <private networks>
//   <LAN device>...
// The private networks are one argument, separated by spaces.
// Writes <directory>/00-firmware.json and <directory>/50-config.json. sing-box
// merges files in lexicographic order, taking scalar settings from the first
// file that defines them and concatenating arrays so firmware rules run first.
// Rejects non-object configurations or configurations defining listeners owned
// by the firmware (inbounds, endpoints, or services other than api).
'use strict';

import { access, readfile, writefile } from 'fs';

const FIRMWARE = '00-firmware.json';
const CONFIG = '50-config.json';
// Every address that is not the internet's, as honk's own private set has them.
const PRIVATE = '/usr/share/sing-box/private.json';
// System accounts whose sockets always bypass sing-box: ntpd, dnsmasq, cloudflared, and derper.
const LIFELINE_USERS = [ 'ntp', 'dnsmasq', 'cloudflared', 'derper' ];
const LISTENERS = [ 'inbounds', 'endpoints' ];
// Prebuilt sing-box-dashboard static directory; without a .etag file, sing-box
// serves it directly without attempting network downloads or updates.
const DASHBOARD = '/usr/share/sing-box-dashboard';

// fail(message): print an error message to stderr and exit with status 1.
function fail(message) {
	warn(`sing-box-firmware: ${message}\n`);
	exit(1);
}

// uids(names): return numeric UIDs for the accounts in names present in /etc/passwd.
function uids(names) {
	let found = {};

	for (let line in split(readfile('/etc/passwd') ?? fail('cannot read /etc/passwd'), '\n')) {
		let fields = split(line, ':');

		if (length(fields) > 2 && fields[0] in names && match(fields[2], /^[0-9]+$/))
			found[fields[0]] = int(fields[2], 10);
	}

	return filter(map(names, (name) => found[name]), (uid) => uid != null);
}

// services(file, list): the configuration's services, the model's API alone,
// with the firmware's dashboard where it asks for one.
function services(file, list) {
	if (type(list) != 'array')
		fail(`${file}: services is no array`);

	return map(list, (service) => {
		if (type(service) != 'object' || service.type != 'api')
			fail(`${file}: services but the API are the firmware's; remove them`);

		let dashboard = service.dashboard;
		let enabled = type(dashboard) == 'object' ? !!dashboard.enabled : !!dashboard;

		if (enabled && !access(`${DASHBOARD}/index.html`, 'r'))
			fail(`the dashboard is missing from ${DASHBOARD}`);

		return { ...service, dashboard: enabled ? { enabled: true, path: DASHBOARD } : false };
	});
}

// firmware(bypass, networks, lan): the firmware's part: the TUN, the DNS
// listener, the lifelines and the private networks, before every rule of the
// model.
function firmware(bypass, networks, lan) {
	return {
		// logd keeps the time of each line.
		log: { timestamp: false },
		inbounds: [
			{
				type: 'tun',
				tag: 'tun',
				interface_name: 'sing-box0',
				// sing-box's own example prefixes, routed nowhere beyond the router.
				address: [ '172.19.0.1/30', 'fdfe:dcba:9876::1/126' ],
				auto_route: true,
				auto_redirect: true,
				// sing-box's sockets carry the bypass mark, and its chains let
				// go every packet that carries it: wg0's and orbyt-proxy's.
				// The input and reset marks are whole values, which sing-box
				// sets on the packets it takes or refuses alone.
				auto_redirect_output_mark: bypass,
				auto_redirect_input_mark: '0x2023',
				auto_redirect_reset_mark: '0x2025',
				auto_redirect_nfqueue: 100,
				// Its fallback, for what no table before it routes, behind
				// the wrapper's rule for the router's own traffic, at 32768
				// (sing-box.sh).
				auto_redirect_iproute2_fallback_rule_index: 32769,
				// lo stands for the router's own traffic.
				include_interface: [ 'lo', ...lan ],
				exclude_uid: uids(LIFELINE_USERS),
				// The LAN's DNS to the router stays dnsmasq's.
				dns_mode: 'disabled',
				stack: 'system',
			},
			// dnsmasq asks sing-box's DNS first, over UDP and over TCP alike.
			{ type: 'direct', tag: 'dns', listen: '127.0.0.1', listen_port: 5353 },
		],
		route: {
			// A rule that bypasses by address, port or process keeps its flow
			// in the kernel (pre-match).
			rules: [
				{ inbound: 'dns', action: 'hijack-dns' },
				// The router's DHCP clients.
				{ network: 'udp', source_port: 68, port: 67, action: 'bypass', outbound: 'direct' },
				{ network: 'udp', source_port: 546, port: 547, action: 'bypass', outbound: 'direct' },
				// DNS to a private address stays native: dnsmasq answers the
				// LAN and the VPNs' devices, and podman's resolver its
				// containers.
				{ rule_set: 'orbyt-private', port: 53, action: 'bypass', outbound: 'direct' },
				// Tailscale and DERP relay daemons keep the router and tailnet
				// reachable while the proxy is not.
				{ process_name: [ 'tailscaled', 'derper' ], action: 'bypass', outbound: 'direct' },
				// Every other DNS query sing-box's DNS answers, as honk's does.
				{ port: 53, action: 'hijack-dns' },
				// The kernel routes the private networks, and fw4 judges who
				// reaches them.
				{ ip_cidr: networks, action: 'bypass', outbound: 'direct' },
			],
			rule_set: [ { type: 'local', tag: 'orbyt-private', format: 'source', path: PRIVATE } ],
			auto_detect_interface: true,
		},
		// In sing-box's data directory: the remote rule-sets and the groups'
		// choices.
		experimental: { cache_file: { enabled: true } },
	};
}

// write(path, value): value written to path as JSON, readable by root and
// sing-box's group alone (the directory's mode).
function write(path, value) {
	writefile(path, sprintf('%.J\n', value)) ?? fail(`cannot write ${path}`);
}

if (length(ARGV) < 5)
	fail('usage: sing-box-firmware <configuration file> <directory> <bypass mark> <private networks> <LAN device>...');

let file = ARGV[0], directory = ARGV[1], bypass = ARGV[2];
let networks = split(ARGV[3], ' '), lan = slice(ARGV, 4);
let config;

try {
	config = json(readfile(file) ?? fail(`cannot read ${file}`));
}
catch (error) {
	fail(`${file} is no JSON`);
}

if (type(config) != 'object')
	fail(`${file} is no JSON object`);

for (let key in LISTENERS)
	if (key in config)
		fail(`${file}: ${key} are the firmware's; remove them`);

if ('services' in config)
	config.services = services(file, config.services);

write(`${directory}/${FIRMWARE}`, firmware(bypass, networks, lan));
write(`${directory}/${CONFIG}`, config);
