'use strict';
'require form';
'require page';
'require view';

// Services → Proxy (proxy-page D1, D5): the proxy, whichever backend runs it:
// its state, the model's subscriptions as the router holds them, the nodes
// the backend cannot dial and the last lines of the engine's log and, apart, of
// the backend's; a start, a stop and a restart, an update of every
// subscription, and the switch to the other backend; the start at boot. The
// model comes from the configuration push alone (ops/config-push): the page
// shows it and changes nothing of it. Each backend's own web UI is linked.

const call = page.operations('luci.orbyt-proxy', {
	status: [],
	start: [],
	stop: [],
	restart: [],
	enable: [],
	disable: [],
	update: [],
	use: [ 'backend' ]
}, {
	busy: _('The proxy is busy with another operation; try again once it is done.'),
	backend: _('There is no such backend.'),
	not_installed: _('This router does not have that backend.'),
	enable: _('The backend could not be set to start at boot.'),
	disable: _('The backend could not be kept from starting at boot.')
});

// other(state): the backend the switch would move the proxy to.
function other(state) {
	return state.backends.find((found) => found.name != state.backend);
}

// selected(state): the selected backend's service, as procd has it.
function selected(state) {
	return state.backends.find((found) => found.name == state.backend);
}

// proxy(state): the proxy's state, as the page says it: proxying once the
// backend's datapath is in place.
function proxy(state) {
	const service = selected(state);

	if (state.busy)
		return page.label('busy', _('Working…'));

	if (!service.installed)
		return page.label('bad', _('%s is not installed').format(state.backend));

	if (service.running)
		return state.holds ? page.label('good', _('Proxying')) : page.label('busy', _('Starting'));

	return service.enabled ? page.label('bad', _('Not running')) : page.label('', _('Off: the traffic goes direct'));
}

// model(state): the model, as its subscriptions and nodes count it, or why it
// counts none.
function model(state) {
	if (!state.engine)
		return page.label('bad', _('orbyt-proxy did not answer'));

	if (state.model.error)
		return E('span', {}, [
			page.label('bad', _('Not usable')), ' ', state.model.error, E('br'),
			E('small', {}, [ _('orbyt-proxy check, over SSH, says why.') ])
		]);

	return _('%d subscriptions, %d nodes, %d of them the router\'s own').format(
		state.model.subscriptions.length, state.model.nodes, state.model.own);
}

// leftOut(nodes): the nodes a backend cannot dial, each with why.
function leftOut(nodes) {
	return page.list(nodes.map((node) => E('span', {}, [ E('strong', {}, [ node.node ]), ': ', node.reason ])));
}

// address(listen): the host and the port of the API's listener.
function address(listen) {
	const found = /^\[?([^\]]*)\]?:(\d+)$/.exec(listen ?? '');

	return found ? { host: found[1], port: found[2] } : null;
}

// webUi(state): where the backend's own web UI is: through the first name a
// TLS proxy serves the API under, or at the router's address on the LAN; a
// listener on the loopback is reached through an SSH tunnel. Null while the
// model's API or its web UI is off.
function webUi(state) {
	const api = state.api;

	if (!api?.web_ui)
		return null;

	if (api.hosts.length)
		return page.link(`https://${api.hosts[0]}${api.web_ui}`);

	const listen = address(api.listen);

	if (!listen)
		return null;

	const browser = window.location.hostname.replace(/^\[|\]$/g, '');
	const bracketed = (host) => host.includes(':') ? `[${host}]` : host;

	if (listen.host.startsWith('127.') || listen.host == '::1')
		return E('span', {}, [
			_('The API listens on the router\'s loopback alone; open it through an SSH tunnel:'), ' ',
			E('code', {}, [ `ssh -L ${listen.port}:${bracketed(listen.host)}:${listen.port} root@${bracketed(browser)}` ]),
			', ', page.link(`http://localhost:${listen.port}${api.web_ui}`)
		]);

	const host = listen.host == '0.0.0.0' || listen.host == '::' ? browser : listen.host;

	return page.link(`http://${bracketed(host)}:${listen.port}${api.web_ui}`);
}

// subscriptions(state): each subscription as the router holds it.
function subscriptions(state) {
	const found = state.model?.subscriptions ?? [];

	return page.table([ _('Subscription'), _('Nodes'), _('Fetched'), _('Next fetch') ], found.map((subscription) => [
		E('strong', {}, [ subscription.name ]),
		String(subscription.nodes),
		page.time(subscription.fetched) ?? _('Not yet'),
		subscription.due ? _('At the next update') : page.time(subscription.fetched + subscription.interval)
	]), state.model?.error ? _('The model is not usable.') : _('The model has no subscription.'));
}

function handleStart() {
	return call.start().then(() => page.done(_('The backend is starting.')));
}

function handleStop() {
	return call.stop().then(() => page.done(_('The backend is stopping; the traffic goes direct.')));
}

function handleRestart() {
	return call.restart().then(() => page.done(_('The backend is restarting.')));
}

function handleUpdate() {
	return call.update().then(() => page.done(_('Every subscription is being fetched; this page shows when.')));
}

// The switch asks first: the proxy's connections end, and the other backend
// may leave out nodes this one dials.
function handleSwitch(state) {
	const to = other(state);
	const left = state.model?.left_out?.[to.name] ?? [];

	page.dialog('action', _('Switch the proxy to %s?').format(to.name), [
		E('p', {}, [ selected(state).enabled
			? _('The model is rendered for %s and checked first. Then %s stops and %s starts: the connections through the proxy end, and direct traffic goes on.').format(to.name, state.backend, to.name)
			: _('The model is rendered for %s and checked first. The proxy is off, and stays off until it starts.').format(to.name) ]),
		left.length ? E('div', {}, [
			E('p', {}, [ _('%s cannot dial %d of the nodes, which it leaves out:').format(to.name, left.length) ]),
			leftOut(left)
		]) : ''
	], _('Switch now'), () => call.use(to.name).then(() => page.done(_('The proxy is switching to %s.').format(to.name))));
}

return view.extend({
	load() {
		return call.status();
	},

	render(state) {
		const m = new form.JSONMap({
			settings: { enabled: selected(state).enabled ? '1' : '0' }
		}, _('Proxy'),
			_('The proxy sends the traffic of the LAN, the containers, the tailnet and the router itself by its rules, through sing-box or honk, and the router\'s lifelines direct. Its model, the subscriptions, nodes, groups and rules, comes from the configuration push; this page shows it, runs the proxy and switches it between the backends.'));

		const shown = m.section(page.Panel, _('State'), (state) => [
			page.rows([
				[ _('Proxy'), proxy(state) ],
				[ _('Backend'), state.backend ],
				[ _('Proxy model'), model(state) ],
				[ _('Nodes left out'), state.model?.left_out ? leftOut(state.model.left_out[state.backend] ?? []) : null ],
				[ _('Web UI'), webUi(state) ]
			]),
			page.messages(state.log),
			page.messages(state.backend_log, _('Recent messages of %s').format(state.backend))
		]);

		const listed = m.section(page.Panel, _('Subscriptions'), (state) => [ subscriptions(state) ]);

		const operations = m.section(page.Panel, _('Operations'), (state) => {
			const service = selected(state), to = other(state);

			return [
				page.action(_('Service'), [
					page.button('positive', _('Start'), handleStart, state.busy || !service.installed || service.running),
					page.button('negative', _('Stop'), handleStop, state.busy || !service.running),
					page.button('action', _('Restart'), handleRestart, state.busy || !service.running)
				], _('Stopped, the backend takes nothing and the traffic goes direct, until it starts again or the router boots.')),
				page.action(_('Subscriptions'), [
					page.button('action', _('Update now'), handleUpdate, state.busy || !state.model?.subscriptions?.length)
				], _('Fetches every subscription anew, keeping the last good copy of one that fails, and applies what changed. The router does so every hour for the subscriptions that are due.')),
				page.action(_('Backend'), [
					page.button('action', _('Switch to %s…').format(to.name), () => handleSwitch(state), state.busy || !to.installed)
				], to.installed ? _('Runs the proxy on the other backend from now on, after a reboot too.') : _('This router does not have %s.').format(to.name))
			];
		});

		page.follow(call.status, [ shown, listed, operations ], state);

		const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'));

		s.option(form.Flag, 'enabled', _('Start at boot'), _('The backend starts with the router, and the proxy runs. Off, the router boots with the traffic direct.'));

		this.map = m;

		return m.render();
	},

	addFooter() {
		return page.footer(this);
	},

	// The start at boot through the backend's service.
	handleSaveApply() {
		return page.save(this.map, (get) => get('enabled') == '1'
			? call.enable().then(() => page.done(_('The proxy starts at boot.')))
			: call.disable().then(() => page.done(_('The proxy no longer starts at boot.'))));
	}
});
