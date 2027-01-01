// luci.tailscale.derp: status, settings and restart of derper, the router's DERP
// and STUN server.
'use strict';

import { readfile } from 'fs';
import { LOG_LINES, called, logged, parsed, run, running } from 'luci.page';
import { derp_map } from 'luci.tailscale.snippets';
import { DERPER_STATE, derp_config, derp_refused } from 'tailscale.derp';
import { cursor } from 'uci';

const SERVICE = 'derper';
const INIT = '/etc/init.d/derper';

// public_ipv4(address): check that address is one that the internet can reach,
// not a private, carrier-grade NAT, loopback or link-local one.
function public_ipv4(address) {
	let bytes = iptoarr(address);

	return length(bytes) == 4 && !(bytes[0] in [ 0, 10, 127 ]) &&
		!(bytes[0] == 100 && (bytes[1] & 0xc0) == 64) &&
		!(bytes[0] == 169 && bytes[1] == 254) &&
		!(bytes[0] == 172 && (bytes[1] & 0xf0) == 16) &&
		!(bytes[0] == 192 && bytes[1] == 168);
}

// public_ipv6(address): check that address is a global unicast one, 2000::/3.
function public_ipv6(address) {
	let bytes = iptoarr(address);

	return length(bytes) == 16 && (bytes[0] & 0xe0) == 0x20;
}

// wan_address(option, reached): return the first address among option of the
// WAN's interfaces that reached accepts, or null.
function wan_address(option, reached) {
	for (let name in [ 'wan', 'wan6' ])
		for (let entry in called(`network.interface.${name}`, 'status')?.[option] ?? [])
			if (reached(entry.address))
				return entry.address;

	return null;
}

// serving(): return what derper is set to serve, or null while it is disabled or
// its configuration is refused.
function serving() {
	return parsed(readfile(DERPER_STATE));
}

// shown(config): spell config as the page has its settings: flags as they are,
// everything else as text, empty for what does not read.
function shown(config) {
	let settings = {};

	for (let name, value in config)
		settings[name] = type(value) == 'bool' ? value : `${value ?? ''}`;

	return settings;
}

// derp_status(): report the server's settings, whether it runs, what it serves,
// the public addresses of the WAN, its entry in a DERP map, and its recent log.
export function derp_status() {
	let config = derp_config(cursor());
	let served = serving();
	let wan = {
		ipv4: wan_address('ipv4-address', public_ipv4),
		ipv6: wan_address('ipv6-address', public_ipv6)
	};

	return {
		settings: shown(config),
		running: running(SERVICE),
		served,
		wan,
		map: derp_map(config, served, wan),
		log: logged(LOG_LINES, SERVICE)
	};
}

export const methods = {
	// Apply the given settings, the others staying as they are.
	derp_set: {
		args: { settings: {} },
		call: function(request) {
			let uci = cursor();

			for (let name in derp_config(uci)) {
				let value = request.args?.settings?.[name];

				if (value != null)
					uci.set('derper', 'config', name, type(value) == 'bool' ? (value ? '1' : '0') : `${value}`);
			}

			let config = derp_config(uci);
			let refused = derp_refused(config);

			if (refused)
				return { error: 'derp_settings', output: refused };

			if (!uci.commit('derper'))
				return { error: 'derp_set', output: uci.error() };

			let output = run(`${INIT} reload`).output;

			return config.enabled && !serving() ? { error: 'derp_set', output } : { ok: true };
		}
	},

	derp_restart: {
		call: function() {
			let output = run(`${INIT} restart`).output;

			return serving() ? { ok: true } : { error: 'derp_restart', output };
		}
	}
};
