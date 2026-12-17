'use strict';
'require dom';
'require form';
'require poll';
'require rpc';
'require ui';
'require view';

// VPN → Tailscale (web-pages D5, D9; luci-apps D1): the node and its peers; a
// login through a link or with an auth key, a logout, a connect and a
// disconnect; the node's settings: its name, the routes it advertises, whether
// it offers itself as an exit node and whether it takes the routes other nodes
// advertise. A login keeps the settings; the configuration push's own login
// sets them anew (web-pages D6). The page draws in LuCI's own widgets alone, in
// the order of the image's other pages: its state, kept current, then its
// operations, then its settings.

// The backend's operations the page calls, each a function that takes its
// parameters in their order: call.login(server, key). A call that rpcd refuses
// or that gets no answer in time fails; it answers nothing.
const call = Object.fromEntries(Object.entries({
	status: [],
	login: [ 'server', 'key' ],
	logout: [],
	up: [],
	down: [],
	set: [ 'hostname', 'routes', 'exit_node', 'accept_routes' ]
}).map(([ method, params ]) => [ method, rpc.declare({ object: 'luci.tailscale', method, params, reject: true }) ]));

const FAILURES = {
	stopped: _('tailscaled is not running.'),
	logged_in: _('The node is logged in already.'),
	logged_out: _('The node is not logged in.'),
	running: _('The node is logging out.'),
	login: _('The control server or the auth key is not valid.'),
	settings: _('The settings are not valid.'),
	set: _('Tailscale refused the settings.'),
	up: _('The node did not connect.'),
	down: _('The node did not disconnect.')
};

// Seconds between two readings of the state.
const INTERVAL = 5;
// The control server a login names by default: Tailscale's.
const CONTROL = 'https://controlplane.tailscale.com';
// A node's name in the tailnet: a DNS label, or nothing for the hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
const SERVER = /^(https?:\/\/[A-Za-z0-9.-]+(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// The default routes, which the exit node's setting advertises.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];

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

// messages(lines): the last lines of logins and logouts in the system log, the
// panel's whole width under its state; nothing when there are none.
function messages(lines) {
	return lines?.length ? E('div', {}, [
		E('h4', {}, [ _('Recent messages') ]),
		E('pre', { 'class': 'command-output' }, [ lines.join('\n') ])
	]) : '';
}

// field(title, contents, description): a title and what it names, as LuCI's
// form draws an option: a field of a dialog, or an operation's button.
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

// input(type, placeholder): a text field of a dialog, which the browser
// neither fills nor corrects.
function input(type, placeholder) {
	return E('input', {
		'type': type,
		'class': 'cbi-input-text',
		'placeholder': placeholder,
		'autocomplete': 'off',
		'spellcheck': 'false'
	});
}

// time(at): an ISO time as the browser writes it; null for none or Go's zero
// time.
function time(at) {
	const ms = Date.parse(at ?? '');

	return ms > 0 ? new Date(ms).toLocaleString() : null;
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

// dialog(role, title, body, confirm, run, ready): a modal whose confirming
// button, of LuCI's role, closes it and runs run(), and says a call of it that
// failed; ready(), when given, enables the button while it holds, as the
// fields change.
function dialog(role, title, body, confirm, run, ready) {
	const go = E('button', {
		'class': `cbi-button cbi-button-${role} important`,
		'disabled': ready && !ready() ? '' : null,
		'click': () => {
			ui.hideModal();

			return Promise.resolve(run()).catch(failed);
		}
	}, [ confirm ]);

	ui.showModal(title, [
		...body,
		E('div', { 'class': 'right' }, [
			E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Cancel') ]), ' ', go
		])
	]);

	if (ready)
		document.querySelectorAll('.modal input').forEach((input) => [ 'input', 'change' ].forEach((event) =>
			input.addEventListener(event, () => { go.disabled = !ready(); })));
}

// connection(state): Tailscale's backend state, as the page says it.
function connection(state) {
	if (!state.running)
		return label('important', _('tailscaled is not running'));

	switch (state.state) {
	case 'Running':
		return label('success', _('Connected'));
	case 'Starting':
	case 'NoState':
		return label('notice', _('Connecting'));
	case 'NeedsLogin':
		return state.login_url ? label('notice', _('Waiting for the login')) : label('warning', _('Not logged in'));
	case 'NeedsMachineAuth':
		return label('warning', _('Waiting for the tailnet\'s administrator to approve the node'));
	case 'Stopped':
		return label('warning', _('Disconnected'));
	default:
		return label('', state.state ?? '?');
	}
}

// approval(approved): whether the tailnet's administrator approved what the
// node offers.
function approval(approved) {
	return approved ? label('success', _('Approved')) : label('warning', _('Waiting for approval'));
}

// routes(state): the routes the node advertises, each with its approval.
function routes(state) {
	if (!state.settings.routes.length)
		return _('None');

	return list(state.settings.routes.map((route) => E('span', {}, [
		route, ' ', approval(state.self?.routes.includes(route))
	])));
}

// exitNode(state): whether the node offers itself as an exit node, with its
// approval.
function exitNode(state) {
	return state.settings.exit_node ? E('span', {}, [ _('Offered'), ' ', approval(state.self?.exit_node) ]) : _('Not offered');
}

// loginLink(url): the link a login waits on, to open in a tab of its own.
function loginLink(url) {
	return E('span', {}, [
		E('a', { 'href': url, 'target': '_blank', 'rel': 'noopener noreferrer' }, [ _('Open the login page') ]),
		E('br'), E('small', {}, [ url ])
	]);
}

// seen(peer): online, or when the peer was last seen.
function seen(peer) {
	return peer.online ? label('success', _('Online')) : E('span', {}, [ label('', _('Offline')), ' ', time(peer.seen) ?? '' ]);
}

// reached(peer): how the node reaches the peer.
function reached(peer) {
	if (peer.address)
		return _('Directly, at %s').format(peer.address);

	return peer.relay ? _('Through the relay %s').format(peer.relay) : '-';
}

function handleLogin() {
	const server = input('url', CONTROL);
	const key = input('password', 'tskey-auth-…');

	dialog('action', _('Log in to a tailnet'), [
		E('p', {}, [ _('Without an auth key, this page shows a link to log in through, for an administrator of the tailnet to open. With a key, the node logs in at once. The node keeps its settings below.') ]),
		field(_('Control server'), server, _('Empty for Tailscale\'s; another, such as Headscale, by its address.')),
		field(_('Auth key'), key, _('Optional. Written to a file only root reads while the login runs, then removed.'))
	], _('Log in'), () => call.login(server.value.trim(), key.value.trim()).then((result) =>
		done(result, key.value.trim() ? _('The node is logging in.') : _('The login link appears on this page in a moment.'))),
	() => SERVER.test(server.value.trim()));
}

// The logout asks first, as an operation that cannot be undone does
// (web-pages D7): its confirming button in the danger role.
function handleLogout() {
	dialog('negative', _('Log out of the tailnet?'), [
		E('p', {}, [ _('The node leaves the tailnet: its peers no longer reach the router or the routes it advertises, and its settings go back to Tailscale\'s defaults. Logging in again takes a link or an auth key.') ])
	], _('Log out of the tailnet'), () => call.logout().then((result) => done(result, _('The node is logging out.'))));
}

function handleUp() {
	return call.up().then((result) => done(result, _('The node is connecting.')));
}

function handleDown() {
	return call.down().then((result) => done(result, _('The node is disconnected.')));
}

return view.extend({
	load() {
		return call.status();
	},

	render(state) {
		const settings = state.settings ?? {};
		const m = new form.JSONMap({
			settings: {
				hostname: settings.hostname,
				routes: settings.routes,
				exit_node: settings.exit_node ? '1' : '0',
				accept_routes: settings.accept_routes ? '1' : '0'
			}
		}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet: its peers reach the router, and through it the routes it advertises, such as the LAN; the router can be their exit node to the internet.'));

		const shown = m.section(Panel, _('State'), (state) => [
			rows([
				[ _('State'), connection(state) ],
				[ _('Login'), state.login_url ? loginLink(state.login_url) : null ],
				[ _('Tailnet'), state.logged_in ? state.tailnet : null ],
				[ _('Node'), state.self ? [ ...new Set([ state.self.name, state.self.dns ].filter((part) => part)) ].join(' / ') : null ],
				[ _('Addresses'), state.self?.addresses.length ? list(state.self.addresses) : null ],
				[ _('Advertised routes'), state.self ? routes(state) : null ],
				[ _('Exit node'), state.self ? exitNode(state) : null ],
				[ _('Key expiry'), state.self ? (time(state.self.expiry) ?? _('Does not expire')) : null ],
				[ _('Warnings'), state.health?.length ? list(state.health) : null ],
				[ _('Error'), state.error ? E('pre', {}, [ state.error ]) : null ]
			]),
			messages(state.log)
		]);

		const peers = m.section(Panel, _('Peers'), (state) => [
			table([ _('Peer'), _('Addresses'), _('System'), _('Seen'), _('Reached') ], (state.peers ?? []).map((peer) => [
				E('span', {}, [
					E('strong', {}, [ peer.name ?? '?' ]), peer.exit_node ? [ ' ', label('', _('Exit node')) ] : '',
					E('br'), E('small', {}, [ peer.dns ?? '' ])
				]),
				list(peer.addresses),
				peer.os ?? '-',
				seen(peer),
				reached(peer)
			]), state.logged_in ? _('No peer.') : _('The node is not in a tailnet.'))
		]);

		const operations = m.section(Panel, _('Operations'), (state) => [
			field(_('Login'), state.logged_in
				? button('negative', _('Log out…'), handleLogout, !state.running)
				: button('action', _('Log in…'), handleLogin, !state.running),
			_('Logs the node in to a tailnet, or out of it.')),
			state.logged_in ? field(_('Connection'), state.state == 'Stopped'
				? button('positive', _('Connect'), handleUp)
				: button('negative', _('Disconnect'), handleDown),
			_('Disconnected, the node stays logged in and leaves the tailnet until it connects again, after a reboot too.')) : ''
		]);

		// A login or a logout changes the settings the form shows: the page
		// loads again to show them.
		const reload = {
			update(now) {
				if (now.running != state.running || now.logged_in != state.logged_in)
					window.location.reload();
			}
		};

		const panels = [ shown, peers, operations, reload ];

		panels.forEach((panel) => panel.update(state));
		poll.add(() => call.status().then((now) => panels.forEach((panel) => panel.update(now))), INTERVAL);

		if (!state.running)
			return m.render();

		const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'),
			_('The node\'s settings in Tailscale, applied at once. A login keeps them; the configuration push\'s login sets them anew.'));

		let o = s.option(form.Value, 'hostname', _('Name'), _('The router\'s name in the tailnet; empty for its hostname.'));
		o.placeholder = state.self?.name ?? '';
		o.validate = (section_id, value) => HOSTNAME.test(value) || _('Letters, digits and hyphens, at most 63');

		o = s.option(form.DynamicList, 'routes', _('Advertised routes'),
			state.lan ? _('The networks the tailnet reaches through the router, such as the LAN, %s. The tailnet\'s administrator approves each.').format(state.lan)
				: _('The networks the tailnet reaches through the router. The tailnet\'s administrator approves each.'));
		o.datatype = 'cidr';
		if (state.lan)
			o.value(state.lan, _('LAN (%s)').format(state.lan));
		o.validate = (section_id, value) => !EXIT_ROUTES.includes(value) || _('The exit node\'s setting advertises the default routes');

		s.option(form.Flag, 'exit_node', _('Exit node'), _('Offers the router to the tailnet as an exit node, for its peers\' internet traffic. The tailnet\'s administrator approves it.'));

		s.option(form.Flag, 'accept_routes', _('Accept routes'), _('The router takes the routes other nodes advertise, and reaches their networks through the tailnet.'));

		this.map = m;

		return m.render();
	},

	// Save & Apply alone, while tailscaled runs and the page shows the
	// settings: they go to Tailscale at once, not to UCI, so nothing is saved
	// apart, reset or applied unchecked. It stands where LuCI's footer puts it.
	addFooter() {
		return this.map ? E('div', { 'class': 'cbi-page-actions' }, [
			E('button', {
				'class': 'btn cbi-button cbi-button-apply important',
				'click': ui.createHandlerFn(this, 'handleSaveApply')
			}, [ _('Save & Apply') ])
		]) : E([]);
	},

	// The settings through tailscale set, once the form holds them; an invalid
	// field is said by the form's own dialog, a call that failed as a button's.
	handleSaveApply() {
		return this.map.save().then(() => {
			const get = (option) => this.map.data.get('json', 'settings', option);

			return call.set(get('hostname') ?? '', L.toArray(get('routes')), get('exit_node') == '1', get('accept_routes') == '1')
				.then((result) => done(result, _('The settings are applied.')), failed);
		}, () => false);
	}
});
