'use strict';
'require dom';
'require form';
'require poll';
'require rpc';
'require ui';
'require view';

// Services → Proxy (proxy-page D1, D5): the proxy, whichever backend runs it:
// its state, the model's subscriptions as the router holds them, the nodes
// the backend cannot dial and the last lines of the engine's log and, apart, of
// the backend's; a start, a stop and a restart, an update of every
// subscription, and the switch to the other backend, honk marked experimental;
// the start at boot. The model comes from the configuration push alone
// (ops/config-push): the page shows it and changes nothing of it. Each
// backend's own web UI is linked. The page draws in LuCI's own widgets alone,
// in the order of the image's other pages: its state, kept current, then its
// operations, then its settings.

// The backend's operations the page calls, each a function that takes its
// parameters in their order: call.use(backend). A call that rpcd refuses or
// that gets no answer in time fails; it answers nothing.
const call = Object.fromEntries(Object.entries({
	status: [],
	start: [],
	stop: [],
	restart: [],
	enable: [],
	disable: [],
	update: [],
	use: [ 'backend' ]
}).map(([ method, params ]) => [ method, rpc.declare({ object: 'luci.orbyt-proxy', method, params, reject: true }) ]));

const FAILURES = {
	busy: _('The proxy is busy with another operation; try again once it is done.'),
	backend: _('There is no such backend.'),
	not_installed: _('This router does not have that backend.'),
	enable: _('The backend could not be set to start at boot.'),
	disable: _('The backend could not be kept from starting at boot.')
};

// Seconds between two readings of the state.
const INTERVAL = 5;
// A section of the form map that draws the state with a function of its own,
// draw(state), and draws it again with each state that differs from the last.
const Panel = form.AbstractSection.extend({
	__init__(map, title, draw) {
		this.super('__init__', [ map, 'panel', title ]);
		this.draw = draw;
		this.state = null;
		this.drawn = null;
		this.node = null;
	},

	cfgsections() {
		return [];
	},

	contents() {
		return [ E('h3', {}, [ this.title ]), ...[ this.draw(this.state) ].flat() ];
	},

	update(state) {
		const read = JSON.stringify(state);

		// A state that reads as the one drawn leaves the panel as it is: what
		// is selected in it stays, and so does a button whose operation runs.
		if (read == this.drawn)
			return;

		this.drawn = read;
		this.state = state;

		if (this.node)
			dom.content(this.node, this.contents());
	},

	render() {
		this.node = E('div', { 'class': 'cbi-section' }, this.contents());

		return this.node;
	}
});

// label(tone, text): a state in the theme's tone for what it means: success,
// notice, warning or important; none for a neutral one.
function label(tone, text) {
	return E('span', { 'class': `label ${tone}` }, [ text ]);
}

// rows(rows): a table of names and their values, as Status → Overview draws
// one; a row whose value is null is left out.
function rows(rows) {
	return E('table', { 'class': 'table' }, rows.filter((row) => row[1] != null).map((row) => E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'width': '33%' }, [ row[0] ]),
		E('td', { 'class': 'td left' }, [ row[1] ])
	])));
}

// table(titles, rows, empty): a table of rows under their columns' titles,
// stacked on a phone; empty is said where there is no row.
function table(titles, rows, empty) {
	return E('table', { 'class': 'table cbi-section-table' }, [
		E('tr', { 'class': 'tr table-titles' }, titles.map((title) => E('th', { 'class': 'th' }, [ title ]))),
		...(rows.length ? rows.map((row) => E('tr', { 'class': 'tr cbi-section-table-row' }, row.map((cell, i) =>
			E('td', { 'class': 'td', 'data-title': titles[i] }, [ cell ])))) : [
			E('tr', { 'class': 'tr placeholder' }, [ E('td', { 'class': 'td' }, [ E('em', {}, [ empty ]) ]) ])
		])
	]);
}

// list(items): items one under the other; a dash for none.
function list(items) {
	return items?.length ? E('div', {}, items.flatMap((item, i) => i ? [ E('br'), item ] : [ item ])) : '-';
}

// messages(title, lines): the last lines of a part of the proxy in the system
// log, the panel's whole width under its state; nothing when there are none.
function messages(title, lines) {
	return lines?.length ? E('div', {}, [
		E('h4', {}, [ title ]),
		E('pre', { 'class': 'command-output' }, [ lines.join('\n') ])
	]) : '';
}

// field(title, contents, description): a title and what it names, as LuCI's
// form draws an option: an operation's buttons.
function field(title, contents, description) {
	return E('div', { 'class': 'cbi-value' }, [
		E('label', { 'class': 'cbi-value-title' }, [ title ]),
		E('div', { 'class': 'cbi-value-field' }, [
			contents,
			description ? E('div', { 'class': 'cbi-value-description' }, [ description ]) : ''
		])
	]);
}

// failed(error): say that an operation's call failed, as done() says the
// failure an operation answered, with what the call said.
function failed(error) {
	ui.addNotification(null, [
		E('p', {}, [ _('The operation failed.') ]),
		E('pre', {}, [ error.message ])
	], 'danger');
}

// button(role, text, handle, disabled): a button of LuCI's role (action,
// positive, negative) that shows its spinner while handle() runs, and says a
// call of it that failed.
function button(role, text, handle, disabled) {
	return E('button', {
		'class': `cbi-button cbi-button-${role}`,
		'disabled': disabled ? '' : null,
		'click': ui.createHandlerFn(null, () => Promise.resolve(handle()).catch(failed))
	}, [ text ]);
}

// done(result, success): what an operation answered: its failure as a
// notification, said as FAILURES names it, with what the command said; its
// success as a short one.
function done(result, success) {
	if (result?.error) {
		ui.addNotification(null, [
			E('p', {}, [ FAILURES[result.error] ?? _('The operation failed.') ]),
			result.output ? E('pre', {}, [ result.output ]) : ''
		], 'danger');

		return false;
	}

	ui.addTimeLimitedNotification(null, E('p', {}, [ success ]), 5000, 'info');

	return true;
}

// time(seconds): a time in seconds since the epoch as the browser writes it;
// null for none.
function time(seconds) {
	return seconds > 0 ? new Date(seconds * 1000).toLocaleString() : null;
}

// backendName(backend): a backend as the page names it, marked if it is
// experimental, as the backend's status says.
function backendName(backend) {
	return backend.experimental ? E('span', {}, [ backend.name, ' ', label('notice', _('Experimental')) ]) : backend.name;
}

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
		return label('notice', _('Working…'));

	if (!service.installed)
		return label('important', _('%s is not installed').format(state.backend));

	if (service.running)
		return state.holds ? label('success', _('Proxying')) : label('notice', _('Starting'));

	return service.enabled ? label('important', _('Not running')) : label('', _('Off: the traffic goes direct'));
}

// model(state): the model, as its subscriptions and nodes count it, or why
// there is none to count.
function model(state) {
	if (!state.engine)
		return label('important', _('orbyt-proxy did not answer'));

	if (!state.model)
		return _('None yet: the configuration push brings it.');

	if (state.model.error)
		return E('span', {}, [
			label('important', _('Not usable')), ' ', state.model.error, E('br'),
			E('small', {}, [ _('orbyt-proxy check, over SSH, says why.') ])
		]);

	return _('%d subscriptions, %d nodes, %d of them the router\'s own').format(
		state.model.subscriptions.length, state.model.nodes, state.model.own);
}

// leftOut(nodes): the nodes a backend cannot dial, each with why.
function leftOut(nodes) {
	return list(nodes.map((node) => E('span', {}, [ E('strong', {}, [ node.node ]), ': ', node.reason ])));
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

	const link = (url) => E('a', { 'href': url, 'target': '_blank', 'rel': 'noreferrer' }, [ url ]);

	if (api.hosts.length)
		return link(`https://${api.hosts[0]}${api.web_ui}`);

	const listen = address(api.listen);

	if (!listen)
		return null;

	const browser = window.location.hostname.replace(/^\[|\]$/g, '');
	const bracketed = (host) => host.includes(':') ? `[${host}]` : host;

	if (listen.host.startsWith('127.') || listen.host == '::1')
		return E('span', {}, [
			_('The API listens on the router\'s loopback alone; open it through an SSH tunnel:'), ' ',
			E('code', {}, [ `ssh -L ${listen.port}:${bracketed(listen.host)}:${listen.port} root@${bracketed(browser)}` ]),
			', ', link(`http://localhost:${listen.port}${api.web_ui}`)
		]);

	const host = listen.host == '0.0.0.0' || listen.host == '::' ? browser : listen.host;

	return link(`http://${bracketed(host)}:${listen.port}${api.web_ui}`);
}

// subscriptions(state): each subscription as the router holds it.
function subscriptions(state) {
	const found = state.model?.subscriptions ?? [];

	return table([ _('Subscription'), _('Nodes'), _('Fetched'), _('Next fetch') ], found.map((subscription) => [
		E('strong', {}, [ subscription.name ]),
		String(subscription.nodes),
		time(subscription.fetched) ?? _('Not yet'),
		subscription.due ? _('At the next update') : time(subscription.fetched + subscription.interval)
	]), state.model?.error ? _('The model is not usable.') : _('The model has no subscription.'));
}

function handleStart() {
	return call.start().then((result) => done(result, _('The backend is starting.')));
}

function handleStop() {
	return call.stop().then((result) => done(result, _('The backend is stopping; the traffic goes direct.')));
}

function handleRestart() {
	return call.restart().then((result) => done(result, _('The backend is restarting.')));
}

function handleUpdate() {
	return call.update().then((result) => done(result, _('Every subscription is being fetched; this page shows when.')));
}

// The switch asks first: the proxy's connections end, and the other backend
// may leave out nodes this one dials.
function handleSwitch(state) {
	const to = other(state);
	const left = state.model?.left_out?.[to.name] ?? [];
	const on = selected(state).enabled;
	const go = E('button', {
		'class': 'cbi-button cbi-button-action important',
		'click': () => {
			ui.hideModal();

			return call.use(to.name).then((result) => done(result, _('The proxy is switching to %s.').format(to.name)), failed);
		}
	}, [ _('Switch now') ]);

	ui.showModal(_('Switch the proxy to %s?').format(to.name), [
		E('p', {}, [ on
			? _('The model is rendered for %s and checked first. Then %s stops and %s starts: the connections through the proxy end, and direct traffic goes on.').format(to.name, state.backend, to.name)
			: _('The model is rendered for %s and checked first. The proxy is off, and stays off until it starts.').format(to.name) ]),
		to.experimental ? E('p', {}, [ _('%s is the experimental backend.').format(to.name) ]) : '',
		left.length ? E('div', {}, [
			E('p', {}, [ _('%s cannot dial %d of the nodes, which it leaves out:').format(to.name, left.length) ]),
			leftOut(left)
		]) : '',
		E('div', { 'class': 'right' }, [
			E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Cancel') ]), ' ', go
		])
	]);
}

return view.extend({
	load() {
		return call.status();
	},

	render(state) {
		const m = new form.JSONMap({
			settings: { enabled: selected(state).enabled ? '1' : '0' }
		}, _('Proxy'),
			_('The proxy sends the traffic of the LAN, the containers, the tailnet and the router itself by its rules, through honk or sing-box, and the router\'s lifelines direct. Its model, the subscriptions, nodes, groups and rules, comes from the configuration push; this page shows it, runs the proxy and switches it between the backends.'));

		const shown = m.section(Panel, _('State'), (state) => [
			rows([
				[ _('Proxy'), proxy(state) ],
				[ _('Backend'), backendName(selected(state)) ],
				[ _('Proxy model'), model(state) ],
				[ _('Nodes left out'), state.model?.left_out ? leftOut(state.model.left_out[state.backend] ?? []) : null ],
				[ _('Web UI'), webUi(state) ]
			]),
			messages(_('Recent messages'), state.log),
			messages(_('Recent messages of %s').format(state.backend), state.backend_log)
		]);

		const listed = m.section(Panel, _('Subscriptions'), (state) => [ subscriptions(state) ]);

		const operations = m.section(Panel, _('Operations'), (state) => {
			const service = selected(state), to = other(state);

			return [
				field(_('Service'), E('span', {}, [
					button('positive', _('Start'), handleStart, state.busy || !service.installed || service.running), ' ',
					button('negative', _('Stop'), handleStop, state.busy || !service.running), ' ',
					button('action', _('Restart'), handleRestart, state.busy || !service.running)
				]), _('Stopped, the backend takes nothing and the traffic goes direct, until it starts again or the router boots.')),
				field(_('Subscriptions'), button('action', _('Update now'), handleUpdate, state.busy || !state.model?.subscriptions?.length),
					_('Fetches every subscription anew, keeping the last good copy of one that fails, and applies what changed. The router does so every hour for the subscriptions that are due.')),
				field(_('Backend'), button('action', to.experimental ? _('Switch to %s (experimental)…').format(to.name) : _('Switch to %s…').format(to.name),
					() => handleSwitch(state), state.busy || !to.installed),
				to.installed ? _('Runs the proxy on the other backend from now on, after a reboot too.') : _('This router does not have %s.').format(to.name))
			];
		});

		const panels = [ shown, listed, operations ];

		panels.forEach((panel) => panel.update(state));
		poll.add(() => call.status().then((now) => panels.forEach((panel) => panel.update(now))), INTERVAL);

		const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'));

		s.option(form.Flag, 'enabled', _('Start at boot'), _('The backend starts with the router, and the proxy runs. Off, the router boots with the traffic direct.'));

		this.map = m;

		return m.render();
	},

	// Save & Apply alone: the setting goes to the backend's service at once,
	// not to UCI, so nothing is saved apart, reset or applied unchecked. It
	// stands where LuCI's footer puts it.
	addFooter() {
		return E('div', { 'class': 'cbi-page-actions' }, [
			E('button', {
				'class': 'btn cbi-button cbi-button-apply important',
				'click': ui.createHandlerFn(this, 'handleSaveApply')
			}, [ _('Save & Apply') ])
		]);
	},

	// The start at boot through the backend's service, once the form holds it.
	handleSaveApply() {
		return this.map.save().then(() => {
			const enabled = this.map.data.get('json', 'settings', 'enabled') == '1';

			return (enabled ? call.enable() : call.disable())
				.then((result) => done(result, enabled ? _('The proxy starts at boot.') : _('The proxy no longer starts at boot.')), failed);
		}, () => false);
	}
});
