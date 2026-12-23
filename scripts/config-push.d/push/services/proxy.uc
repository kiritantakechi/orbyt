// push.services.proxy: the proxy's model, and the backend it selects.
'use strict';

import { cursor } from 'uci';
import { NEW, PUSH } from 'push.files';
import { fail, failed, quoted, run } from 'push.shell';

// The proxy's engine, its model and its copies of the subscriptions
// (proxy-engine D2, D4), and its backends, one of which runs it
// (sing-box-backend D2).
const ENGINE = '/usr/bin/orbyt-proxy';
const MODEL = '/etc/orbyt-proxy';
const SUBSCRIPTIONS = '/etc/orbyt-proxy-cache';
const BACKENDS = [ 'sing-box', 'honk' ];

// backend(): the proxy's backend, which /etc/config/orbyt-proxy selects: the
// default, the first, without one.
function backend() {
	return cursor().get('orbyt-proxy', 'proxy', 'backend') ?? BACKENDS[0];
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

	// The pushed model replaces the directory's, readable by root alone; a copy
	// that fails goes. Every subscription is fetched anew, one that fails
	// keeping its last good copy (proxy-engine D4); then the backend's
	// configuration is rendered, and the backend starts at boot from now on,
	// the other not.
	write: function() {
		if (!run(`rm -rf ${MODEL}.new && mkdir -m 700 ${MODEL}.new && cp ${NEW}/proxy/* ${MODEL}.new/` +
			` && chmod 600 ${MODEL}.new/* && rm -rf ${MODEL} && mv ${MODEL}.new ${MODEL}`)) {
			run(`rm -rf ${MODEL}.new`);

			return failed('proxy: cannot write its model');
		}

		if (!run(`${ENGINE} fetch --all`))
			failed('proxy: a subscription could not be fetched; its last good copy stays');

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
