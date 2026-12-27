'use strict';
'require form';
'require page';
'require view';

// VPN → Tailscale: local node status, interactive link or auth-key login,
// logout, connect/disconnect actions, tailnet peer directory, and live node
// settings (hostname, advertised subnets, exit node offer, route acceptance).
// Interactive logins preserve current settings; config-push logins apply the
// pushed configuration anew.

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

// Default Tailscale control plane URL shown as placeholder.
const CONTROL = 'https://controlplane.tailscale.com';
// Valid node hostname label in the tailnet, or empty for the system hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
const SERVER = /^(https?:\/\/([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;
// Default routes advertised via the exit node flag rather than subnet routes.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];

// approval(approved): render tailnet administrator approval badge.
function approval(approved) {
	return approved ? page.label('good', _('Approved')) : page.label('warn', _('Waiting for approval'));
}

// routes(state): list advertised subnet routes with approval state.
function routes(state) {
	const configured = state.settings?.routes ?? [];

	if (!configured.length)
		return _('None');

	return page.list(configured.map((route) => page.line([ route, approval(state.self?.routes?.includes(route)) ])));
}

// exitNode(state): render exit-node offer and approval status.
function exitNode(state) {
	return state.settings?.exit_node ? page.line([ _('Offered'), approval(state.self?.exit_node) ]) : _('Not offered');
}

// seen(peer): render online badge or offline badge with last-seen timestamp.
function seen(peer) {
	return peer.online ? page.label('good', _('Online')) : page.line([ page.label('', _('Offline')), page.time(peer.seen) ]);
}

// reached(peer): describe direct endpoint or DERP relay path to peer.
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
	], _('Log in'), () => {
		const controlServer = server.value.trim();
		const authKey = key.value.trim();

		return call.login(controlServer, authKey).then(() =>
			page.done(authKey ? _('The node is logging in.') : _('The login link appears on this page in a moment.')));
	},
	() => SERVER.test(server.value.trim()));
}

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

// summary(state): map Tailscale BackendState to a summary banner and actions.
function summary(state) {
	const login = page.button('action important', _('Log in…'), handleLogin);
	const logout = page.button('negative', _('Log out…'), handleLogout);

	if (!state.running)
		return page.summary('bad', _('tailscaled is not running'), state.unreachable);

	switch (state.state) {
	case 'Running':
		return page.summary('good', _('Connected to %s').format(state.tailnet || 'Tailscale'), _('The peers reach the router, and through it the routes it advertises.'),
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
	render() {
		const m = new form.JSONMap({}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet, a private network of your devices; the router can be their way into the LAN and out to the internet.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				page.facts([
					[ _('Node'), state.self ? page.list([ state.self.name, state.self.dns ].filter((part) => part)) : null ],
					[ _('Addresses'), state.self?.addresses?.length ? page.list(state.self.addresses) : null ],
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
					peer.dns ? E('small', {}, [ peer.dns ]) : ''
				],
				page.list(peer.addresses),
				peer.os ?? '-',
				seen(peer),
				reached(peer)
			]), state.logged_in ? _('No peer.') : _('The node is not in a tailnet.'))
		});

		// Reload when daemon availability or authentication state transitions so
		// the settings form reflects the post-transition preferences.
		const reload = {
			update(state) {
				this.first ??= state;

				if (state.running != this.first.running || state.logged_in != this.first.logged_in)
					window.location.reload();
			}
		};

		const settings = page.settings((state) => {
			if (!state.running)
				return null;

			const { hostname, routes, exit_node, accept_routes } = state.settings;
			const m = new form.JSONMap({
				settings: { hostname, routes, exit_node: exit_node ? '1' : '0', accept_routes: accept_routes ? '1' : '0' }
			});
			const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'),
				_('The node\'s settings in Tailscale, applied at once. A login keeps them; the configuration push\'s login sets them anew.'));

			let o = s.option(form.Value, 'hostname', _('Name'), _('The router\'s name in the tailnet; empty for its hostname.'));
			o.placeholder = state.self?.name ?? '';
			o.validate = (section_id, value) => HOSTNAME.test(value) || _('Letters, digits and hyphens, at most 63');

			o = s.option(form.DynamicList, 'routes', _('Advertised routes'),
				_('The networks the tailnet reaches through the router, such as the LAN. The tailnet\'s administrator approves each.'));
			o.datatype = 'cidr';
			if (state.lan)
				o.value(state.lan, _('LAN (%s)').format(state.lan));
			o.validate = (section_id, value) => !EXIT_ROUTES.includes(value) || _('The exit node\'s setting advertises the default routes');

			s.option(form.Flag, 'exit_node', _('Exit node'), _('Offers the router to the tailnet as an exit node, for its peers\' internet traffic. The tailnet\'s administrator approves it.'));

			s.option(form.Flag, 'accept_routes', _('Accept routes'), _('The router takes the routes other nodes advertise, and reaches their networks through the tailnet.'));

			return m;
		}, (get) => call.set(get('hostname') ?? '', L.toArray(get('routes')), get('exit_node') == '1', get('accept_routes') == '1')
			.then(() => page.done(_('The settings are applied.'))));

		page.follow(call.status, [ shown, peers, reload, settings ]);

		return Promise.all([ m.render(), settings.node ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
