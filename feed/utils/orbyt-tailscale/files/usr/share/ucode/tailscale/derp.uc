// tailscale.derp: settings of derper, the router's DERP and STUN server: how
// /etc/config/derper reads and what it may say.
'use strict';

import { flag } from 'tailscale.flag';
import { port_conflict } from 'tailscale.ports';

// What derper is set to serve, written by orbyt-derper-prepare and there only
// until the service stops.
export const DERPER_STATE = '/var/run/derper/state.json';

// The server's name while the settings give it none. No DNS server knows it:
// clients dial the WAN's addresses.
export const UNNAMED_HOSTNAME = 'orbyt.derp.internal';

const LABEL = /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/;

// text(value): read an option that may be any text; UCI has no empty options.
function text(value) {
	return value ?? '';
}

// number(value): read an option that is a decimal number, null when it is not.
function number(value) {
	return match(text(value), /^[0-9]+$/) ? +value : null;
}

// between(low, high): return a check that a value is an integer from low to high.
function between(low, high) {
	return (value) => type(value) == 'int' && value >= low && value <= high;
}

// valid_hostname(host): check that host is a DNS hostname (RFC 1123), neither an
// IP address nor a wildcard.
function valid_hostname(host) {
	let labels = split(host, '.');

	return length(host) <= 253 &&
		length(filter(labels, (label) => !match(label, LABEL))) == 0 &&
		!match(labels[-1], /^[0-9]+$/);
}

const FLAG = { read: flag, valid: (value) => type(value) == 'bool' };
const PORT = { read: number, valid: between(1, 65535) };

// The options of /etc/config/derper: how each reads and which values it takes.
const OPTIONS = {
	enabled: FLAG,
	hostname: { read: (value) => lc(text(value)), valid: (value) => !length(value) || valid_hostname(value) },
	port: PORT,
	stun: FLAG,
	stun_port: PORT,
	verify_clients: FLAG,
	// Region IDs from 900 on are a tailnet's own; Tailscale has the ones below.
	region_id: { read: number, valid: between(900, 65535) },
	region_code: { read: text, valid: (value) => match(value, /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/) != null },
	region_name: {
		read: text,
		valid: (value) => length(trim(value)) > 0 && length(value) <= 64 && !match(value, /[[:cntrl:]]/)
	}
};

// derp_config(uci): return the settings in /etc/config/derper, null for a number
// or flag that does not read as one.
export function derp_config(uci) {
	let options = uci.get_all('derper', 'config');
	let config = {};

	for (let name, option in OPTIONS)
		config[name] = option.read(options?.[name]);

	return config;
}

// derp_refused(config): say why derper cannot serve config, or return null when
// it can. The ports of a disabled server need not be free.
export function derp_refused(config) {
	for (let name, option in OPTIONS)
		if (!option.valid(config[name]))
			return `the setting ${name} is not valid`;

	if (!config.enabled)
		return null;

	return port_conflict('tcp', config.port, 'derper') ??
		(config.stun ? port_conflict('udp', config.stun_port, 'derper') : null);
}
