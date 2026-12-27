// push.services.tailscale: Tailscale's login.
'use strict';

import { readfile, unlink } from 'fs';
import { cursor } from 'uci';
import { NEW } from 'push.files';
import { fail, quoted, run, ubus_call } from 'push.shell';

// The login: the auth key, until it is used, and the control server's address,
// nothing for Tailscale's own.
const KEY = `${NEW}/tailscale/auth_key`;
const SERVER = `${NEW}/tailscale/login_server`;

// state_file(): where tailscaled keeps its node's state, its login among it.
function state_file() {
	return cursor().get('tailscale', 'settings', 'state_file') ?? '/etc/tailscale/tailscaled.state';
}

// lan_prefix(): the LAN's IPv4 prefix, as the router has it now: its address with
// the host's bits off.
function lan_prefix() {
	let lan = ubus_call('network.interface.lan', 'status')?.['ipv4-address']?.[0] ??
		fail('tailscale: the LAN has no IPv4 address to advertise');
	let network = map(iptoarr(lan.address), (byte, i) => byte & (0xff00 >> min(max(lan.mask - 8 * i, 0), 8)) & 0xff);

	return `${arrtoip(network)}/${lan.mask}`;
}

export default {
	paths: () => [ state_file() ],

	// The key from its file, never on the command line. tailscale up takes a key
	// only to log in anew, which a node logged in already does with
	// --force-reauth alone. A key control refuses fails it, while tailscaled
	// keeps its earlier login and reports itself running.
	reload: function() {
		let server = trim(readfile(SERVER) ?? '');

		return run(`tailscale up --reset --force-reauth --auth-key=file:${quoted(KEY)}` +
			(length(server) ? ` --login-server=${quoted(server)}` : '') +
			` --advertise-routes=${quoted(lan_prefix())} --accept-dns=false --timeout=60s`);
	},

	back: () => system('tailscale status >/dev/null 2>&1') == 0,

	// On its saved state rather than by logging in once more: the key of an
	// earlier login may be spent.
	restored: () => run('/etc/init.d/tailscale restart'),

	// Remove the one-time auth key file once tailscaled has persisted its state.
	finished: () => unlink(KEY)
};
