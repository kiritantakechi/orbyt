'use strict';
'require form';
'require view';
'require orbyt.page as page';

// VPN → Tailscale (web-pages D5, D9): the node and its peers, read-only. The
// configuration push logs the node in and owns its settings (web-pages D6).

const tailscale = page.operation('tailscale');

// Tailscale's backend states, as the page says them.
function backend(state) {
	if (!state.running)
		return page.label('bad', _('tailscaled is not running'));

	switch (state.state) {
	case 'Running':
		return page.label('good', _('Connected'));
	case 'Starting':
		return page.label('busy', _('Connecting'));
	case 'NeedsLogin':
		return page.label('warn', _('Not logged in'));
	case 'NeedsMachineAuth':
		return page.label('warn', _('Waiting for the tailnet\'s administrator to approve the node'));
	case 'Stopped':
		return page.label('warn', _('Stopped'));
	default:
		return page.label('', state.state ?? '?');
	}
}

// seen(peer): online, or when the peer was last seen.
function seen(peer) {
	if (peer.online)
		return page.label('good', _('Online'));

	const at = peer.seen ? Date.parse(peer.seen) : NaN;

	return E('span', {}, [ page.label('', _('Offline')), ' ', isNaN(at) || at <= 0 ? '' : new Date(at).toLocaleString() ]);
}

// reached(peer): how the node reaches the peer.
function reached(peer) {
	if (peer.address)
		return _('Directly, at %s').format(peer.address);

	return peer.relay ? _('Through the relay %s').format(peer.relay) : '-';
}

return view.extend({
	load() {
		return tailscale();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet: the LAN is a subnet route of it, and the router can be an exit node. The configuration push logs the node in and sets its options; this page shows its state.'));

		const shown = m.section(page.Panel, _('State'), null, (state) => [
			page.rows([
				[ _('State'), backend(state) ],
				[ _('Login'), state.running && state.state == 'NeedsLogin'
					? _('The configuration push logs the node in, with the auth key of the private configuration repository (tailscale.auth_key).') : null ],
				[ _('Tailnet'), state.tailnet ],
				[ _('Node'), state.self ? [ state.self.name, state.self.dns ].filter((part) => part).join(' / ') : null ],
				[ _('Addresses'), state.self?.addresses.length ? page.list(state.self.addresses) : null ],
				[ _('Advertised routes'), state.running ? (state.routes?.length ? page.list(state.routes) : _('None')) : null ],
				[ _('Exit node'), state.running ? (state.exit_node ? _('Offered') : _('Not offered')) : null ],
				[ _('Warnings'), state.health?.length ? page.list(state.health) : null ],
				[ _('Error'), state.error ? E('pre', {}, [ state.error ]) : null ]
			])
		]);

		const peers = m.section(page.Panel, _('Peers'), null, (state) => [
			page.table([ _('Peer'), _('Addresses'), _('System'), _('Seen'), _('Reached') ], (state.peers ?? []).map((peer) => [
				E('span', {}, [ E('strong', {}, [ peer.name ?? '?' ]), peer.exit ? [ ' ', page.label('busy', _('Exit node in use')) ] : '', E('br'), E('small', {}, [ peer.dns ?? '' ]) ]),
				page.list(peer.addresses),
				peer.os ?? '-',
				seen(peer),
				reached(peer)
			]), state.running ? _('No peer.') : _('tailscaled is not running.'))
		]);

		shown.update(state);
		peers.update(state);
		page.follow(tailscale, [ shown, peers ]);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
