'use strict';
'require baseclass';
'require page';
'require tailscale.backend as backend';

// tailscale.node: panels of the router's own node, with its login, logout and
// connection, and of the tailnet's peers.

// Default Tailscale control plane URL shown as placeholder.
const CONTROL = 'https://controlplane.tailscale.com';
const SERVER = /^(https?:\/\/([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\])(:[0-9]+)?(\/[A-Za-z0-9._~\/-]*)?)?$/;

// approval(approved): render tailnet administrator approval badge.
function approval(approved) {
	return approved ? page.label('good', _('Approved')) : page.label('warn', _('Waiting for approval'));
}

// routes(node): list advertised subnet routes with approval state.
function routes({ settings, self }) {
	return settings.routes.length
		? page.list(settings.routes.map((route) => page.line([ route, approval(self.routes.includes(route)) ])))
		: _('None');
}

// exitNode(node): render exit-node offer and approval status.
function exitNode({ settings, self }) {
	return settings.exit_node ? page.line([ _('Offered'), approval(self.exit_node) ]) : _('Not offered');
}

// seen(peer): render online badge or offline badge with last-seen timestamp.
function seen(peer) {
	return peer.online ? page.label('good', _('Online')) : page.line([ page.label('', _('Offline')), page.time(peer.seen) ]);
}

// reached(peer): describe the direct, Peer Relay or DERP path to an online peer.
function reached(peer) {
	if (!peer.online)
		return '-';

	if (peer.address)
		return _('Directly, at %s').format(peer.address);

	if (peer.peer_relay)
		return _('Through Peer Relay at %s').format(peer.peer_relay);

	return peer.relay ? _('Through the DERP server %s').format(peer.relay) : '-';
}

function handleLogin() {
	const server = page.input('url', CONTROL);
	const key = page.input('password', 'tskey-auth-…');

	page.dialog('action', _('Log in to a tailnet'), [
		E('p', {}, [ _('Without an auth key, this page shows a link to log in through, for an administrator of the tailnet to open. With a key, the node logs in at once. The node keeps its settings below.') ]),
		page.field(_('Control server'), server, _('Empty for Tailscale\'s; another, such as Headscale, by its address.')),
		page.field(_('Auth key'), key, _('Optional. It goes to tailscaled alone and is not kept.'))
	], _('Log in'), () => {
		const authKey = key.value.trim();

		return backend.login(server.value.trim(), authKey).then(() =>
			page.done(authKey ? _('The node is logging in.') : _('The login link appears on this page in a moment.')));
	},
	() => SERVER.test(server.value.trim()));
}

function handleLogout() {
	page.ask(_('Log out of the tailnet?'), [
		E('p', {}, [ _('The node leaves the tailnet: its peers no longer reach the router or the routes it advertises, and its settings go back to Tailscale\'s defaults. Logging in again takes a link or an auth key.') ])
	], _('Log out of the tailnet'), () => backend.logout().then(() => page.done(_('The node is logging out.'))));
}

function handleUp() {
	return backend.up().then(() => page.done(_('The node is connecting.')));
}

function handleDown() {
	return backend.down().then(() => page.done(_('The node is disconnected.')));
}

// summary(node): map Tailscale BackendState to a summary banner and actions.
function summary(node) {
	const login = page.button('action important', _('Log in…'), handleLogin);
	const logout = page.button('negative', _('Log out…'), handleLogout);

	if (!node.running)
		return page.summary('bad', _('tailscaled is not running'), _('Its recent messages below may say why.'));

	switch (node.state) {
	case 'Running':
		return page.summary('good', _('Connected to %s').format(node.tailnet || 'Tailscale'), _('The peers reach the router, and through it the routes it advertises.'),
			[ page.button('action', _('Disconnect'), handleDown), logout ]);
	case 'Starting':
	case 'NoState':
		return page.summary('busy', _('Connecting'), null, node.logged_in ? [ logout ] : []);
	case 'NeedsLogin':
		return node.login_url
			? page.summary('busy', _('Waiting for the login'), [ _('An administrator of the tailnet opens this page:'), ' ', page.link(node.login_url) ], [ login ])
			: page.summary('warn', _('Not logged in'), _('Without a tailnet, the peers do not reach the router.'), [ login ]);
	case 'NeedsMachineAuth':
		return page.summary('warn', _('Waiting for approval'), _('The tailnet\'s administrator approves the node.'), [ logout ]);
	case 'Stopped':
		return page.summary('warn', _('Disconnected'), _('The node stays logged in, and out of the tailnet until it connects again, after a reboot too.'),
			[ page.button('action important', _('Connect'), handleUp), logout ]);
	default:
		return page.summary(null, node.state ?? '?', null, [ node.logged_in ? logout : login ]);
	}
}

// facts(node): show what the tailnet knows of the node, once it is in one.
function facts(node) {
	const { self, settings, health } = node;

	return page.facts([
		...self && settings ? [
			[ _('Node'), page.list([ self.name, self.dns ].filter(Boolean)) ],
			[ _('Addresses'), page.list(self.addresses) ],
			[ _('Key expiry'), page.time(self.expiry) ?? _('Does not expire') ],
			[ _('Advertised routes'), routes(node) ],
			[ _('Exit node'), exitNode(node) ],
			[ _('Accept routes'), settings.accept_routes ? _('On') : _('Off') ]
		] : [],
		[ _('Warnings'), health?.length ? page.list(health) : null, true ]
	]);
}

// peers(node): list the tailnet's other nodes, or say why there are none.
function peers(node) {
	const none = !node.running ? _('tailscaled is not running.') : node.logged_in ? _('No peer.') : _('The node is not in a tailnet.');

	return page.table([ _('Peer'), _('Addresses'), _('System'), _('Seen'), _('Reached') ], (node.peers ?? []).map((peer) => [
		[
			page.line([ E('strong', {}, [ peer.name ?? '?' ]), peer.exit_node ? page.label('', _('Exit node')) : null ]),
			peer.dns ? E('small', {}, [ peer.dns ]) : ''
		],
		page.list(peer.addresses),
		peer.os ?? '-',
		seen(peer),
		reached(peer)
	]), none);
}

return baseclass.extend({
	sections(map) {
		return [
			map.section(page.Panel, { draw: ({ node }) => [ summary(node), facts(node), page.log(node.log) ] }),
			map.section(page.Panel, { title: _('Peers'), draw: ({ node }) => peers(node) })
		];
	}
});
