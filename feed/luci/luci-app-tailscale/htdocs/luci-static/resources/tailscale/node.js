'use strict';
'require baseclass';
'require page';

// tailscale.node: local Tailscale node summary banner, login/logout/up/down
// handlers, node and peer-relay facts, tailnet peer directory, and tailscale
// syslog disclosure.

// Default Tailscale control plane URL shown as placeholder.
const CONTROL = 'https://controlplane.tailscale.com';
const SERVER = /^(https?:\/\/([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;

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

// peerRelay(state): summarize UDP peer-relay listener port and static endpoints.
function peerRelay(state) {
	const port = state.settings?.relay_port;
	const endpoints = state.settings?.relay_endpoints ?? [];

	if (!port)
		return _('Off');

	const portLine = _('UDP port %s').format(port);

	if (!endpoints.length)
		return portLine;

	return page.list([ portLine, ...endpoints.map((endpoint) => E('code', {}, [ endpoint ])) ]);
}

// seen(peer): render online badge or offline badge with last-seen timestamp.
function seen(peer) {
	return peer.online ? page.label('good', _('Online')) : page.line([ page.label('', _('Offline')), page.time(peer.seen) ]);
}

// reached(peer): describe direct UDP endpoint, peer relay, or DERP relay path to peer.
function reached(peer) {
	if (peer.address)
		return _('Directly, at %s').format(peer.address);

	if (peer.peer_relay)
		return _('Through peer relay %s').format(peer.peer_relay);

	return peer.relay ? _('Through the relay %s').format(peer.relay) : '-';
}

function handleLogin(call) {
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

function handleLogout(call) {
	page.ask(_('Log out of the tailnet?'), [
		E('p', {}, [ _('The node leaves the tailnet: its peers no longer reach the router or the routes it advertises, and its settings go back to Tailscale\'s defaults. Logging in again takes a link or an auth key.') ])
	], _('Log out of the tailnet'), () => call.logout().then(() => page.done(_('The node is logging out.'))));
}

function handleUp(call) {
	return call.up().then(() => page.done(_('The node is connecting.')));
}

function handleDown(call) {
	return call.down().then(() => page.done(_('The node is disconnected.')));
}

// summary(state, call): map Tailscale BackendState to a summary banner and actions.
function summary(state, call) {
	const login = page.button('action important', _('Log in…'), () => handleLogin(call));
	const logout = page.button('negative', _('Log out…'), () => handleLogout(call));

	if (!state.running)
		return page.summary('bad', _('tailscaled is not running'), state.unreachable);

	switch (state.state) {
	case 'Running':
		return page.summary('good', _('Connected to %s').format(state.tailnet || 'Tailscale'), _('The peers reach the router, and through it the routes it advertises.'),
			[ page.button('action', _('Disconnect'), () => handleDown(call)), logout ]);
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
			[ page.button('action important', _('Connect'), () => handleUp(call)), logout ]);
	default:
		return page.summary(null, state.state ?? '?', null, [ state.logged_in ? logout : login ]);
	}
}

return baseclass.extend({
	sections(map, call) {
		const shown = map.section(page.Panel, {
			draw: (state) => [
				summary(state, call),
				page.facts([
					[ _('Node'), state.self ? page.list([ state.self.name, state.self.dns ].filter((part) => part)) : null ],
					[ _('Addresses'), state.self?.addresses?.length ? page.list(state.self.addresses) : null ],
					[ _('Key expiry'), state.self ? (page.time(state.self.expiry) ?? _('Does not expire')) : null ],
					[ _('Advertised routes'), state.self ? routes(state) : null ],
					[ _('Exit node'), state.self ? exitNode(state) : null ],
					[ _('Peer relay'), state.settings ? peerRelay(state) : null ],
					[ _('Warnings'), state.health?.length ? page.list(state.health) : null, true ]
				]),
				page.log(state.log)
			]
		});

		const peers = map.section(page.Panel, {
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

		return [ shown, peers ];
	}
});
