'use strict';
'require form';
'require page';
'require view';

// Services → Proxy (proxy-page D1, D5; web-redesign D5): the proxy, whichever
// backend runs it, with its start, stop and restart; the two backends alike, with
// the switch on the one that does not run, the nodes each cannot dial and its own
// web UI; the model's subscriptions as the router holds them, with an update of
// every one; the start at boot; the last lines of the engine's log and, apart, of
// the backend's. The model comes from the configuration push alone
// (ops/config-push): the page shows it and changes nothing of it.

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

// selected(state): the selected backend's service, as procd has it.
function selected(state) {
	return state.backends.find((found) => found.name == state.backend);
}

// model(state): the facts of the model: how many subscriptions and nodes it has,
// or why it has none.
function model(state) {
	if (!state.engine)
		return [ [ _('Proxy model'), page.label('bad', _('orbyt-proxy did not answer')), true ] ];

	if (state.model.error)
		return [ [ _('Proxy model'), [
			page.line([ page.label('bad', _('Not usable')), state.model.error ]),
			E('small', {}, [ _('orbyt-proxy check, over SSH, says why.') ])
		], true ] ];

	return [
		[ _('Subscriptions'), state.model.subscriptions.length ],
		[ _('Nodes'), state.model.nodes ],
		[ _('Own nodes'), state.model.own ]
	];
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
function handleSwitch(state, to) {
	const left = state.model?.left_out?.[to] ?? [];

	page.dialog('action', _('Switch the proxy to %s?').format(to), [
		E('p', {}, [ selected(state).enabled
			? _('The model is rendered for %s and checked first. Then %s stops and %s starts: the connections through the proxy end, and direct traffic goes on.').format(to, state.backend, to)
			: _('The model is rendered for %s and checked first. The proxy is off, and stays off until it starts.').format(to) ]),
		left.length ? E('div', {}, [
			E('p', {}, [ _('%s cannot dial %d of the nodes, which it leaves out:').format(to, left.length) ]),
			leftOut(left)
		]) : ''
	], _('Switch now'), () => call.use(to).then(() => page.done(_('The proxy is switching to %s.').format(to))));
}

// summary(state): the proxy's state: proxying once the backend's datapath is in
// place; with what starts it, or stops it.
function summary(state) {
	const service = selected(state);
	const direct = _('The traffic goes direct.');
	const buttons = service.running ? [
		page.button('action', _('Restart'), handleRestart, state.busy),
		page.button('negative', _('Stop'), handleStop, state.busy)
	] : [
		page.button('action important', _('Start'), handleStart, state.busy || !service.installed)
	];

	if (state.busy)
		return page.summary('busy', _('Working…'), _('The proxy is busy with an operation.'), buttons);

	if (!service.installed)
		return page.summary('bad', _('%s is not installed').format(state.backend), direct, buttons);

	if (service.running)
		return state.holds
			? page.summary('good', _('Proxying through %s').format(state.backend), _('The LAN, the containers, the tailnet and the router itself go by the model\'s rules.'), buttons)
			: page.summary('busy', _('%s is starting').format(state.backend), direct, buttons);

	return service.enabled
		? page.summary('bad', _('%s is not running').format(state.backend), direct, buttons)
		: page.summary(null, _('The proxy is off'), direct, buttons);
}

// backend(found, state): a backend's card: whether the proxy runs on it, what it
// leaves out of the model, and its web UI or the switch to it.
function backend({ name, installed }, state) {
	const used = name == state.backend;
	const left = state.model?.left_out?.[name];

	return {
		title: name,
		label: used ? page.label('good', _('In use')) : page.label('', installed ? _('Standby') : _('Not installed')),
		tone: used ? 'good' : null,
		contents: page.facts([
			[ _('Nodes left out'), left ? (left.length ? leftOut(left) : _('None')) : null, true ],
			[ _('Web UI'), used ? webUi(state) : null, true ]
		]),
		buttons: used ? [] : [ page.button('action', _('Switch to %s…').format(name), () => handleSwitch(state, name), state.busy || !installed) ]
	};
}

return view.extend({
	render() {
		const m = new form.JSONMap({}, _('Proxy'),
			_('The proxy sends the router\'s traffic by the rules of its model, which the configuration push writes; the router\'s lifelines go direct.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				page.facts(model(state)),
				page.log(state.log),
				page.log(state.backend_log, _('Recent messages of %s').format(state.backend))
			]
		});

		const backends = m.section(page.Panel, {
			title: _('Backends'),
			description: _('Either runs the same model. The proxy runs on the one in use, after a reboot too.'),
			draw: (state) => page.cards(state.backends.map((found) => backend(found, state)))
		});

		const listed = m.section(page.Panel, {
			title: _('Subscriptions'),
			description: _('The router fetches each when it is due, and keeps the last good copy of one that fails.'),
			buttons: (state) => [ page.button('action', _('Update now'), handleUpdate, state.busy || !state.model?.subscriptions?.length) ],
			draw: subscriptions
		});

		// The start at boot, through the backend's service.
		const settings = page.settings((state) => {
			const m = new form.JSONMap({ settings: { enabled: selected(state).enabled ? '1' : '0' } });
			const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'));

			s.option(form.Flag, 'enabled', _('Start at boot'), _('The backend starts with the router, and the proxy runs. Off, the router boots with the traffic direct.'));

			return m;
		}, (get) => get('enabled') == '1'
			? call.enable().then(() => page.done(_('The proxy starts at boot.')))
			: call.disable().then(() => page.done(_('The proxy no longer starts at boot.'))));

		page.follow(call.status, [ shown, backends, listed, settings ]);

		return Promise.all([ m.render(), settings.node ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
