// push.services.tailscale: Tailscale's login.
'use strict';

import { readfile, unlink } from 'fs';
import { cursor } from 'uci';
import { NEW, STATE } from 'push.files';
import { failed, run } from 'push.shell';

// The login: the auth key, until it is used, and tailscale up's options.
const KEY = `${STATE}/tailscale.key`;
const OPTIONS = `${STATE}/tailscale.options`;

// state_file(): where tailscaled keeps its node's state, its login among it.
function state_file() {
	return cursor().get('tailscale', 'settings', 'state_file') ?? '/etc/tailscale/tailscaled.state';
}

export default {
	paths: () => [ KEY, OPTIONS, state_file() ],

	// The key readable by root alone.
	write: () => run(`mkdir -p ${STATE} && cp ${NEW}/tailscale/auth_key ${KEY}` +
		` && chmod 600 ${KEY} && cp ${NEW}/tailscale/options ${OPTIONS}`) ||
		failed('tailscale: cannot write its login'),

	// The key from its file, never on the command line; the options are separate
	// words. tailscale up takes a key only to log in anew, which a node logged
	// in already does with --force-reauth alone. A key control refuses fails
	// it, while tailscaled keeps its earlier login and reports itself running.
	reload: () => run(`tailscale up --reset --force-reauth --auth-key=file:${KEY}` +
		` ${trim(readfile(OPTIONS) ?? '')} --timeout=60s`),

	back: () => system('tailscale status >/dev/null 2>&1') == 0,

	// On its saved state rather than by logging in once more: the key of an
	// earlier login may be spent.
	restored: () => run('/etc/init.d/tailscale restart'),

	// The auth key served its login, which tailscaled keeps: no restart and no
	// later push needs it (release-chain-hardening D6).
	pushed: () => unlink(KEY)
};
