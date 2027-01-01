'use strict';
'require baseclass';
'require page';
'require tailscale.backend as backend';

// tailscale.relays: panel of what the router relays for its tailnet, a card each
// for tailscaled's Peer Relay and the DERP server, and below them what the
// tailnet's control server has to be given before the peers use them.

// peerRelay(node): return Peer Relay's card.
function peerRelay({ running, state, settings, relaying }) {
	const port = settings?.relay_port;
	const [ tone, label, text ] =
		!running ? [ 'bad', _('Not running'), _('Peer Relay is part of tailscaled, which is not running.') ]
		: !port ? [ '', _('Off'), _('tailscaled relays over UDP for the peers that the tailnet\'s policy allows. A port in the settings below turns it on.') ]
		: !relaying ? [ 'bad', _('Not running'), _('Another program holds the port, or the tailnet\'s administrator has turned relays off.') ]
		: state != 'Running' ? [ 'warn', _('Waiting for the node'), _('The node is not connected to a tailnet, so no peer can use the relay.') ]
		: [ 'good', _('On'), _('Peers use it once the tailnet\'s policy has the grant below.') ];

	return {
		title: _('Peer Relay'),
		label: page.label(tone, label),
		contents: [
			E('p', {}, [ text ]),
			port ? page.facts([
				[ _('UDP port'), port == '0' ? _('Random, closed on the WAN') : port ],
				[ _('Static endpoints'), settings.relay_endpoints.length ? page.list(settings.relay_endpoints) : null, true ]
			]) : ''
		]
	};
}

// endpoints(derp): list where peers dial the DERP server: its hostname, or the
// WAN's addresses for one without.
function endpoints({ settings, served, wan }) {
	const hosts = settings.hostname ? [ served.hostname ] : [ wan.ipv4, wan.ipv6 && `[${wan.ipv6}]` ].filter(Boolean);

	return page.list(hosts.map((host) => `${host}:${served.port}`));
}

function handleRestart() {
	return backend.derp_restart().then(() => page.done(_('The DERP server is restarting.')));
}

function handleToggle(enabled) {
	return backend.derp_set({ enabled }).then(() =>
		page.done(enabled ? _('The DERP server is enabled.') : _('The DERP server is disabled.')));
}

// derpServer(state): return the DERP server's card.
function derpServer({ node, derp }) {
	const { settings, running, served, map } = derp;
	const [ tone, label, text ] =
		!settings.enabled ? [ '', _('Off'), _('derper relays over TLS for the peers that no other way connects.') ]
		: !running ? [ 'bad', _('Not running'), _('The recent messages of derper below may say why.') ]
		: settings.verify_clients && node.state != 'Running' ? [ 'warn', _('Waiting for the node'), _('Only the node\'s peers are admitted, and the node is not connected to a tailnet.') ]
		: !map ? [ 'warn', _('No public address'), _('The WAN has no address that peers could dial. Set a hostname that leads to the router, or wait for the WAN.') ]
		: [ 'good', _('On'), settings.verify_clients ? _('Only the node\'s peers are admitted.') : _('Anyone who learns its address can relay through it.') ];

	return {
		title: _('DERP server'),
		label: page.label(tone, label),
		contents: [
			E('p', {}, [ text ]),
			served ? page.facts([
				[ _('TCP endpoint'), endpoints(derp), true ],
				[ _('STUN'), served.stun_port ? _('UDP port %d').format(served.stun_port) : _('Off') ],
				[ _('Certificate'), served.pinned ? _('Self-signed') : _('ACME, until %s').format(page.time(served.not_after)), true ]
			]) : ''
		],
		buttons: settings.enabled
			? [ page.button('action', _('Restart'), handleRestart), page.button('negative', _('Disable'), () => handleToggle(false)) ]
			: [ page.button('action important', _('Enable'), () => handleToggle(true)) ]
	};
}

return baseclass.extend({
	section(map) {
		return map.section(page.Panel, {
			title: _('Relays'),
			description: _('Ways through the router for peers that cannot connect to each other directly.'),
			draw: (state) => {
				const { node, derp } = state;

				return [
					page.cards([ peerRelay(node), derpServer(state) ]),
					node.settings?.relay_port && node.grant ? page.snippet(_('Grant for Peer Relay in the tailnet\'s policy file'), node.grant) : '',
					derp.map ? [
						page.snippet(_('DERP map entry for Tailscale\'s policy file'), derp.map.tailscale),
						page.snippet(_('DERP map entry for Headscale'), derp.map.headscale)
					] : '',
					page.log(derp.log, _('Recent messages of derper'))
				];
			}
		});
	}
});
