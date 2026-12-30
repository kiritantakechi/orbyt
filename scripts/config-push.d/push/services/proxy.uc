// push.services.proxy: the proxy's model, and the backend it selects.
'use strict';

import { cursor } from 'uci';
import { NEW, PUSH, files, put } from 'push.files';
import { fail, failed, quoted, run } from 'push.shell';

// Proxy engine binary, model directory, subscription cache, and supported
// datapath backends.
const ENGINE = '/usr/bin/orbyt-proxy';
const MODEL = '/etc/orbyt-proxy';
const SUBSCRIPTIONS = '/etc/orbyt-proxy-cache';
const BACKENDS = [ 'sing-box', 'honk' ];

// backend(): the active backend configured in /etc/config/orbyt-proxy, falling
// back to BACKENDS[0] when unset or unrecognized.
function backend() {
	let found = cursor().get('orbyt-proxy', 'proxy', 'backend');

	return found in BACKENDS ? found : BACKENDS[0];
}

// init(backends, action): have each backend's init script take the action; true
// if every one succeeded.
function init(backends, action) {
	return !length(filter(backends, (each) => !run(`/etc/init.d/${each} ${action}`)));
}

export default {
	// The model rendered with the subscriptions as last fetched, beside the
	// push's copy: the engine writes it once the backend's check passes.
	check: function() {
		if (!run(`${ENGINE} --model ${quoted(`${NEW}/proxy`)}` +
			` --output ${quoted(`${PUSH}/proxy-check/rendered`)} render`))
			fail(`proxy: the model does not render for ${backend()}`);
	},

	// The model, the subscriptions as fetched, and each backend's configuration
	// as rendered and start-at-boot switch: its init script's rc.d links.
	paths: function() {
		let paths = [ MODEL, SUBSCRIPTIONS ];

		for (let each in BACKENDS)
			push(paths, `/etc/${each}`, `/etc/rc.d/S99${each}`, `/etc/rc.d/K01${each}`);

		return paths;
	},

	// Atomically replace the root-only model directory, refresh subscriptions
	// (retaining cached copies on fetch failure), render the selected backend's
	// configuration, and enable only the selected backend at boot.
	write: function() {
		let placed = put(MODEL, (made) => {
			if (!run(`mkdir -m 700 ${quoted(made)}`))
				return false;

			for (let file in files('proxy'))
				if (!run(`cp ${quoted(`${NEW}/proxy/${file}`)} ${quoted(`${made}/${file}`)}` +
					` && chmod 600 ${quoted(`${made}/${file}`)}`))
					return false;

			return true;
		});

		if (!placed)
			return failed('proxy: cannot write its model');

		if (!run(`${ENGINE} fetch --all`))
			failed('proxy: a subscription could not be fetched; its last good copy stays, if it has one,' +
				' and the router tries again once the WAN comes up, and every hour');

		let selected = backend();
		let others = filter(BACKENDS, (each) => each != selected);

		return (run(`${ENGINE} render`) && init([ selected ], 'enable') && init(others, 'disable')) ||
			failed(`proxy: cannot render ${selected}'s configuration and switch the proxy to it`);
	},

	// A backend runs while it starts at boot: a push turns the selected one on
	// and the other off, and putting back a router where the proxy was off
	// stops it again. The backends that stay off stop first, so that two never
	// run at once.
	reload: function() {
		let enabled = filter(BACKENDS, (each) => init([ each ], 'enabled'));
		let stopped = init(filter(BACKENDS, (each) => !(each in enabled)), 'stop');

		return init(enabled, 'restart') && stopped;
	},

	back: () => !length(filter(BACKENDS,
		(each) => system(`/etc/healthcheck.d/50-${each} >/dev/null 2>&1`) != 0))
};
