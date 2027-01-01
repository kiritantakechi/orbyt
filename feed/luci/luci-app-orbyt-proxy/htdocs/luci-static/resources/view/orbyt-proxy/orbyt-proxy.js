'use strict';
'require form';
'require page';
'require view';

// Services → Proxy: transparent proxy service status and controls, backend
// cards with omitted-node diagnostics and web UI links, subscription refresh
// status, boot startup setting, and engine/backend logs. The proxy model itself
// is managed declaratively via config-push and presented read-only here.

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

// selected(state): return the procd status entry for the selected backend.
function selected(state) {
	return (state.backends ?? []).find((found) => found.name == state.backend)
		?? { name: state.backend, installed: false, enabled: false, running: false };
}

// model(state): summarize model subscription and node counts, or any validation error.
function model(state) {
	if (!state.engine || !state.model)
		return [ [ _('Proxy model'), page.label('bad', _('orbyt-proxy did not answer')), true ] ];

	if (state.model.error)
		return [ [ _('Proxy model'), [
			page.line([ page.label('bad', _('Not usable')), state.model.error ]),
			E('small', {}, [ _('orbyt-proxy check, over SSH, says why.') ])
		], true ] ];

	return [
		[ _('Subscriptions'), (state.model.subscriptions ?? []).length ],
		[ _('Nodes'), state.model.nodes ],
		[ _('Own nodes'), state.model.own ]
	];
}

// leftOut(nodes): list nodes omitted by a backend along with each omission reason.
function leftOut(nodes) {
	return page.list(nodes.map((node) => E('span', {}, [ E('strong', {}, [ node.node ]), ': ', node.reason ])));
}

// address(listen): split a host:port or [ipv6]:port listener string.
function address(listen) {
	const found = /^\[?([^\]]*)\]?:(\d+)$/.exec(listen ?? '');

	return found ? { host: found[1], port: found[2] } : null;
}

// webUi(state): build a link (or SSH tunnel hint for loopback listeners) to
// the active backend's own dashboard when enabled in the model.
function webUi(state) {
	const api = state.api;

	if (!api?.web_ui)
		return null;

	if (api.hosts?.length)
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

// subscriptions(state): render the subscription status table.
function subscriptions(state) {
	const found = state.model?.subscriptions ?? [];

	return page.table([ _('Subscription'), _('Nodes'), _('Fetched'), _('Next fetch') ], found.map((subscription) => [
		E('strong', {}, [ subscription.name ]),
		String(subscription.nodes),
		page.time(subscription.fetched) ?? _('Not yet'),
		subscription.due || !(subscription.fetched > 0)
			? _('At the next update')
			: (subscription.interval > 0 ? page.time(subscription.fetched + subscription.interval) : null) ?? '-'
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

// Confirm before switching backends: active proxied connections terminate and
// the target backend may omit incompatible nodes.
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

// summary(state): render top-level datapath health and start/stop/restart buttons.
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

// backend(found, state): render a card for an installed or standby proxy backend.
function backend({ name, installed }, state) {
	const used = name == state.backend;
	const left = state.model?.left_out?.[name];

	return {
		title: name,
		label: used ? page.label('good', _('In use')) : page.label('', installed ? _('Standby') : _('Not installed')),
		tone: used ? 'good' : null,
		contents: page.facts([
			[ _('Nodes left out'), left ? (left.length ? page.fold(_('%s cannot dial %d nodes').format(name, left.length), leftOut(left)) : _('None')) : null, true ],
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
			draw: (state) => page.cards((state.backends ?? []).map((found) => backend(found, state)))
		});

		const listed = m.section(page.Panel, {
			title: _('Subscriptions'),
			description: _('The router fetches each when it is due, and keeps the last good copy of one that fails.'),
			buttons: (state) => [ page.button('action', _('Update now'), handleUpdate, state.busy || !state.model?.subscriptions?.length) ],
			draw: subscriptions
		});

		const settings = page.settings((state) => {
			const m = new form.JSONMap({ settings: { enabled: selected(state).enabled ? '1' : '0' } });
			const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'));

			s.option(form.Flag, 'enabled', _('Start at boot'), _('The backend starts with the router, and the proxy runs. Off, the router boots with the traffic direct.'));

			return m;
		}, (get) => get('enabled') == '1'
			? call.enable().then(() => page.done(_('The proxy starts at boot.')))
			: call.disable().then(() => page.done(_('The proxy no longer starts at boot.'))),
		(state) => `${state.backend}:${selected(state).enabled}`);

		page.follow(call.status, [ shown, backends, listed, settings ]);

		return Promise.all([ m.render(), settings.node ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
