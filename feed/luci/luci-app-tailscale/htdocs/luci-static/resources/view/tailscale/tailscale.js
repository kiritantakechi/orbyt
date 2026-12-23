'use strict';
'require form';
'require page';
'require view';

// VPN → Tailscale (web-pages D5, D9; web-redesign D5; luci-apps D1): the node, with
// a login through a link or with an auth key, a logout, a connect and a
// disconnect; its peers; its settings: its name, the routes it advertises, whether
// it offers itself as an exit node and whether it takes the routes other nodes
// advertise. A login keeps the settings; the configuration push's own login sets
// them anew (web-pages D6).

const call = page.operations('luci.tailscale', {
	status: [],
	login: [ 'server', 'key' ],
	logout: [],
	up: [],
	down: [],
	set: [ 'hostname', 'routes', 'exit_node', 'accept_routes' ]
}, {
	stopped: _('tailscaled is not running.'),
	logged_in: _('The node is logged in already.'),
	logged_out: _('The node is not logged in.'),
	running: _('The node is logging out.'),
	login: _('The control server or the auth key is not valid.'),
	settings: _('The settings are not valid.'),
	set: _('Tailscale refused the settings.'),
	up: _('The node did not connect.'),
	down: _('The node did not disconnect.')
});

// The control server a login names by default: Tailscale's.
const CONTROL = 'https://controlplane.tailscale.com';
// A node's name in the tailnet: a DNS label, or nothing for the hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
const SERVER = /^(https?:\/\/[A-Za-z0-9.-]+(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// The default routes, which the exit node's setting advertises.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];

// approval(approved): whether the tailnet's administrator approved what the
// node offers.
function approval(approved) {
	return approved ? page.label('good', _('Approved')) : page.label('warn', _('Waiting for approval'));
}

// routes(state): the routes the node advertises, each with its approval.
function routes(state) {
	if (!state.settings.routes.length)
		return _('None');

	return page.list(state.settings.routes.map((route) => page.line([ route, approval(state.self?.routes.includes(route)) ])));
}

// exitNode(state): whether the node offers itself as an exit node, with its
// approval.
function exitNode(state) {
	return state.settings.exit_node ? page.line([ _('Offered'), approval(state.self?.exit_node) ]) : _('Not offered');
}

// seen(peer): online, or when the peer was last seen.
function seen(peer) {
	return peer.online ? page.label('good', _('Online')) : page.line([ page.label('', _('Offline')), page.time(peer.seen) ]);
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
	], _('Log in'), () => call.login(server.value.trim(), key.value.trim()).then(() =>
		page.done(key.value.trim() ? _('The node is logging in.') : _('The login link appears on this page in a moment.'))),
	() => SERVER.test(server.value.trim()));
}

// The logout asks first, as an operation that cannot be undone does (web-pages
// D7).
function handleLogout() {
	page.ask(_('Log out of the tailnet?'), [
		E('p', {}, [ _('The node leaves the tailnet: its peers no longer reach the router or the routes it advertises, and its settings go back to Tailscale\'s defaults. Logging in again takes a link or an auth key.') ])
	], _('Log out of the tailnet'), () => call.logout().then(() => page.done(_('The node is logging out.'))));
}

function handleUp() {
	return call.up().then(() => page.done(_('The node is connecting.')));
}

function handleDown() {
	return call.down().then(() => page.done(_('The node is disconnected.')));
}

// summary(state): Tailscale's backend state, as the page says it, with what the
// node can do next.
function summary(state) {
	const login = page.button('action important', _('Log in…'), handleLogin);
	const logout = page.button('negative', _('Log out…'), handleLogout);

	if (!state.running)
		return page.summary('bad', _('tailscaled is not running'), state.unreachable);

	switch (state.state) {
	case 'Running':
		return page.summary('good', _('Connected to %s').format(state.tailnet), _('The peers reach the router, and through it the routes it advertises.'),
			[ page.button('action', _('Disconnect'), handleDown), logout ]);
	case 'Starting':
	case 'NoState':
		return page.summary('busy', _('Connecting'), null, state.logged_in ? [ logout ] : []);
	case 'NeedsLogin':
		return state.login_url
			? page.summary('busy', _('Waiting for the login'), [ _('An administrator of the tailnet opens this page:'), ' ', page.link(state.login_url) ], [ login ])
			: page.summary('warn', _('Not logged in'), _('Without a tailnet, the peers do not reach the router.'), [ login ]);
	case 'NeedsMachineAuth':
		return page.summary('warn', _('Waiting for approval'), _('The tailnet\'s administrator approves the node.'), [ logout ]);
	case 'Stopped':
		return page.summary('warn', _('Disconnected'), _('The node stays logged in, and out of the tailnet until it connects again, after a reboot too.'),
			[ page.button('action important', _('Connect'), handleUp), logout ]);
	default:
		return page.summary(null, state.state ?? '?', null, [ state.logged_in ? logout : login ]);
	}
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
			_('Tailscale connects the router to a tailnet, a private network of your devices; the router can be their way into the LAN and out to the internet.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				page.facts([
					[ _('Node'), state.self ? page.list([ state.self.name, state.self.dns ].filter((part) => part)) : null ],
					[ _('Addresses'), state.self?.addresses.length ? page.list(state.self.addresses) : null ],
					[ _('Key expiry'), state.self ? (page.time(state.self.expiry) ?? _('Does not expire')) : null ],
					[ _('Advertised routes'), state.self ? routes(state) : null ],
					[ _('Exit node'), state.self ? exitNode(state) : null ],
					[ _('Warnings'), state.health?.length ? page.list(state.health) : null, true ]
				]),
				page.log(state.log)
			]
		});

		const peers = m.section(page.Panel, {
			title: _('Peers'),
			draw: (state) => page.table([ _('Peer'), _('Addresses'), _('System'), _('Seen'), _('Reached') ], (state.peers ?? []).map((peer) => [
				[
					page.line([ E('strong', {}, [ peer.name ?? '?' ]), peer.exit_node ? page.label('', _('Exit node')) : null ]),
					E('small', {}, [ peer.dns ?? '' ])
				],
				page.list(peer.addresses),
				peer.os ?? '-',
				seen(peer),
				reached(peer)
			]), state.logged_in ? _('No peer.') : _('The node is not in a tailnet.'))
		});

		// A login or a logout changes the settings the form shows: the page
		// loads again to show them.
		const reload = {
			update(now) {
				if (now.running != state.running || now.logged_in != state.logged_in)
					window.location.reload();
			}
		};

		page.follow(call.status, [ shown, peers, reload ], state);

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

	// Save & Apply while tailscaled runs and the page shows the settings.
	addFooter() {
		return this.map ? page.footer(this) : E([]);
	},

	// The settings through tailscale set.
	handleSaveApply() {
		return page.save(this.map, (get) =>
			call.set(get('hostname') ?? '', L.toArray(get('routes')), get('exit_node') == '1', get('accept_routes') == '1')
				.then(() => page.done(_('The settings are applied.'))));
	}
});
