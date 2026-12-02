'use strict';
'require form';
'require view';
'require orbyt.page as page';

// VPN → Tailscale (web-pages D5, D9): the node and its peers; a login through
// a link or with an auth key, a logout, a connect and a disconnect; the node's
// settings: its name, the routes it advertises, whether it offers itself as an
// exit node and whether it takes the routes other nodes advertise. A login
// keeps the settings; the configuration push's own login sets them anew
// (web-pages D6).

const call = page.operations({
	tailscale: [],
	tailscale_login: [ 'server', 'key' ],
	tailscale_logout: [],
	tailscale_up: [],
	tailscale_down: [],
	tailscale_set: [ 'hostname', 'routes', 'exit_node', 'accept_routes' ]
});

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

// The control server a login names by default: Tailscale's.
const CONTROL = 'https://controlplane.tailscale.com';
// A node's name in the tailnet: a DNS label, or nothing for the hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
const SERVER = /^(https?:\/\/[A-Za-z0-9.-]+(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// The default routes, which the exit node's setting advertises.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];

// connection(state): Tailscale's backend state, as the page says it.
function connection(state) {
	if (!state.running)
		return page.label('bad', _('tailscaled is not running'));

	switch (state.state) {
	case 'Running':
		return page.label('good', _('Connected'));
	case 'Starting':
	case 'NoState':
		return page.label('busy', _('Connecting'));
	case 'NeedsLogin':
		return state.login_url ? page.label('busy', _('Waiting for the login')) : page.label('warn', _('Not logged in'));
	case 'NeedsMachineAuth':
		return page.label('warn', _('Waiting for the tailnet\'s administrator to approve the node'));
	case 'Stopped':
		return page.label('warn', _('Disconnected'));
	default:
		return page.label('', state.state ?? '?');
	}
}

// approval(approved): whether the tailnet's administrator approved what the
// node offers.
function approval(approved) {
	return approved ? page.label('good', _('Approved')) : page.label('warn', _('Waiting for approval'));
}

// routes(state): the routes the node advertises, each with its approval.
function routes(state) {
	if (!state.settings.routes.length)
		return _('None');

	return page.list(state.settings.routes.map((route) => E('span', {}, [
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
	return peer.online ? page.label('good', _('Online')) : E('span', {}, [ page.label('', _('Offline')), ' ', page.time(peer.seen) ?? '' ]);
}

// reached(peer): how the node reaches the peer.
function reached(peer) {
	if (peer.address)
		return _('Directly, at %s').format(peer.address);

	return peer.relay ? _('Through the relay %s').format(peer.relay) : '-';
}

function handleLogin() {
	const server = page.input('url', CONTROL);
	const key = page.input('password', 'tskey-auth-…');

	page.dialog('action', _('Log in to a tailnet'), [
		E('p', {}, [ _('Without an auth key, this page shows a link to log in through, for an administrator of the tailnet to open. With a key, the node logs in at once. The node keeps its settings below.') ]),
		page.field(_('Control server'), server, _('Empty for Tailscale\'s; another, such as Headscale, by its address.')),
		page.field(_('Auth key'), key, _('Optional. Written to a file only root reads while the login runs, then removed.'))
	], _('Log in'), () => call.tailscale_login(server.value.trim(), key.value.trim()).then((result) =>
		page.done(result, key.value.trim() ? _('The node is logging in.') : _('The login link appears on this page in a moment.'), FAILURES)),
	() => SERVER.test(server.value.trim()));
}

function handleLogout() {
	page.ask(_('Log out of the tailnet?'), [
		E('p', {}, [ _('The node leaves the tailnet: its peers no longer reach the router or the routes it advertises, and its settings go back to Tailscale\'s defaults. Logging in again takes a link or an auth key.') ])
	], _('Log out of the tailnet'), () => call.tailscale_logout().then((result) => page.done(result, _('The node is logging out.'), FAILURES)));
}

function handleUp() {
	return call.tailscale_up().then((result) => page.done(result, _('The node is connecting.'), FAILURES));
}

function handleDown() {
	return call.tailscale_down().then((result) => page.done(result, _('The node is disconnected.'), FAILURES));
}

return view.extend({
	load() {
		return call.tailscale();
	},

	render(state) {
		const settings = state.settings ?? { hostname: '', routes: [], exit_node: false, accept_routes: false };
		const m = new form.JSONMap({
			settings: {
				hostname: settings.hostname,
				routes: settings.routes,
				exit_node: settings.exit_node ? '1' : '0',
				accept_routes: settings.accept_routes ? '1' : '0'
			}
		}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet: its peers reach the router, and through it the routes it advertises, such as the LAN; the router can be their exit node to the internet.'));

		const shown = m.section(page.Panel, _('State'), null, (state) => [
			page.rows([
				[ _('State'), connection(state) ],
				[ _('Login'), state.login_url ? loginLink(state.login_url) : null ],
				[ _('Tailnet'), state.logged_in ? state.tailnet : null ],
				[ _('Node'), state.self ? [ ...new Set([ state.self.name, state.self.dns ].filter((part) => part)) ].join(' / ') : null ],
				[ _('Addresses'), state.self?.addresses.length ? page.list(state.self.addresses) : null ],
				[ _('Advertised routes'), state.self ? routes(state) : null ],
				[ _('Exit node'), state.self ? exitNode(state) : null ],
				[ _('Key expiry'), state.self ? (page.time(state.self.expiry) ?? _('Does not expire')) : null ],
				[ _('Warnings'), state.health?.length ? page.list(state.health) : null ],
				[ _('Error'), state.error ? E('pre', {}, [ state.error ]) : null ]
			]),
			page.messages(state.log)
		]);

		const peers = m.section(page.Panel, _('Peers'), null, (state) => [
			page.table([ _('Peer'), _('Addresses'), _('System'), _('Seen'), _('Reached') ], (state.peers ?? []).map((peer) => [
				E('span', {}, [
					E('strong', {}, [ peer.name ?? '?' ]), peer.exit_node ? [ ' ', page.label('', _('Exit node')) ] : '',
					E('br'), E('small', {}, [ peer.dns ?? '' ])
				]),
				page.list(peer.addresses),
				peer.os ?? '-',
				seen(peer),
				reached(peer)
			]), state.logged_in ? _('No peer.') : _('The node is not in a tailnet.'))
		]);

		const operations = m.section(page.Panel, _('Operations'), null, (state) => [
			page.action(_('Login'), [
				state.logged_in
					? page.button('negative', _('Log out…'), handleLogout, !state.running)
					: page.button('action', _('Log in…'), handleLogin, !state.running)
			], _('Logs the node in to a tailnet, or out of it.')),
			state.logged_in ? page.action(_('Connection'), [
				state.state == 'Stopped'
					? page.button('positive', _('Connect'), handleUp)
					: page.button('negative', _('Disconnect'), handleDown)
			], _('Disconnected, the node stays logged in and leaves the tailnet until it connects again, after a reboot too.')) : ''
		]);

		// A login or a logout changes the settings the form shows: the page
		// loads again to show them.
		const reload = {
			update(now) {
				if (now.running != state.running || now.logged_in != state.logged_in)
					window.location.reload();
			}
		};

		page.follow(call.tailscale, [ shown, peers, operations, reload ], state);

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

		o = s.option(form.Flag, 'exit_node', _('Exit node'), _('Offers the router to the tailnet as an exit node, for its peers\' internet traffic. The tailnet\'s administrator approves it.'));

		o = s.option(form.Flag, 'accept_routes', _('Accept routes'), _('The router takes the routes other nodes advertise, and reaches their networks through the tailnet.'));

		this.map = m;

		return m.render();
	},

	// Save & Apply alone, while tailscaled runs and the page shows the
	// settings: they go to Tailscale at once, not to UCI, so nothing is saved
	// apart, reset or applied unchecked.
	addFooter() {
		return this.map ? page.footer(_('Save & Apply'), () => this.handleSaveApply()) : E([]);
	},

	// The settings through tailscale set, once the form holds them; an invalid
	// field is said by the form's own dialog.
	handleSaveApply() {
		return this.map.save().then(() => {
			const get = (option) => this.map.data.get('json', 'settings', option);

			return call.tailscale_set(get('hostname') ?? '', L.toArray(get('routes')), get('exit_node') == '1', get('accept_routes') == '1')
				.then((result) => page.done(result, _('The settings are applied.'), FAILURES));
		}, () => false);
	}
});
