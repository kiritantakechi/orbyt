'use strict';
'require baseclass';
'require page';

// tailscale.derp: Relay server (DERP) panel presenting derper service health,
// quick enable/disable/restart controls, Dual-Mode TLS certificate details,
// client-verification posture, copyable Tailscale JSON and Headscale YAML
// control-plane snippets, and recent derper syslog messages.

function handleToggle(derp, enabled, call) {
	return call.derp_set(
		enabled,
		derp.configured_hostname ?? '',
		derp.port ?? 8443,
		derp.stun !== false,
		derp.stun_port ?? 3478,
		derp.verify_clients !== false,
		derp.region_id ?? 900,
		derp.region_code ?? 'orbyt',
		derp.region_name ?? 'Orbyt'
	).then(() => page.done(enabled ? _('The DERP server is enabled.') : _('The DERP server is disabled.')));
}

function handleRestart(call) {
	return call.derp_restart().then(() => page.done(_('The DERP server is restarting.')));
}

// endpoint(derp): format the TLS hostname and any advertised WAN IP endpoints.
function endpoint(derp) {
	const primary = E('code', {}, [ `${derp.hostname}:${derp.port}` ]);

	if (derp.configured_hostname)
		return primary;

	const addresses = [ derp.wan?.ipv4, derp.wan?.ipv6 ].filter(Boolean).map((ip) =>
		E('code', {}, [ ip.includes(':') ? `[${ip}]:${derp.port}` : `${ip}:${derp.port}` ]));

	return addresses.length ? page.list([ primary, ...addresses ]) : primary;
}

// certificate(derp): render ACME or self-signed certificate badge, expiry, and CertName.
function certificate(derp) {
	if (!derp.mode)
		return _('Prepared when enabled');

	const badge = derp.mode == 'acme'
		? page.label('good', _('ACME'))
		: page.label('', _('Self-signed'));
	const expiry = derp.not_after
		? _('Expires %s').format(page.time(derp.not_after) ?? derp.not_after)
		: null;
	const head = page.line([ badge, expiry ]);

	if (!derp.cert_name)
		return head;

	return [
		head,
		page.line([ E('code', {}, [ derp.cert_name ]), page.copy(() => derp.cert_name) ])
	];
}

// verification(state, derp): render client-verification status badge.
function verification(state, derp) {
	if (!derp.verify_clients)
		return page.label('warn', _('Off'));

	if (derp.enabled && !state.running)
		return page.line([ page.label('warn', _('Enabled')), _('tailscaled is not running') ]);

	return page.label('good', _('Enabled'));
}

// summary(derp, call): render DERP server health banner and quick actions.
function summary(derp, call) {
	if (!derp.enabled)
		return page.summary(null, _('The DERP server is off'), _('No port is open on the WAN for DERP or STUN.'),
			[ page.button('action important', _('Enable'), () => handleToggle(derp, true, call)) ]);

	const disable = page.button('negative', _('Disable'), () => handleToggle(derp, false, call));

	if (!derp.running)
		return page.summary('bad', _('derper is not running'), _('The DERP server is enabled, but derper is stopped.'), [ disable ]);

	const note = derp.verify_clients
		? _('Only peers known to the local tailscaled node are admitted.')
		: _('Client verification is off: anyone who learns this server\'s address and certificate can relay traffic through it.');

	return page.summary('good', _('Relaying on TCP port %d').format(derp.port), note,
		[ page.button('action', _('Restart'), () => handleRestart(call)), disable ]);
}

// snippetTabs(derp): build copyable Tailscale JSON and Headscale YAML tabs when available.
function snippetTabs(derp) {
	const items = [
		derp.snippets?.tailscale ? { id: 'tailscale', title: _('Tailscale (JSON)'), code: derp.snippets.tailscale } : null,
		derp.snippets?.headscale ? { id: 'headscale', title: _('Headscale (YAML)'), code: derp.snippets.headscale } : null
	].filter(Boolean);

	return items.length ? page.snippets('tailscale-derp', items) : '';
}

return baseclass.extend({
	section(map, call) {
		return map.section(page.Panel, {
			title: _('Relay server (DERP)'),
			draw: (state) => {
				const derp = state.derp;

				if (!derp)
					return '';

				return [
					summary(derp, call),
					page.facts([
						[ _('Endpoint'), endpoint(derp) ],
						[ _('STUN'), derp.stun ? _('UDP port %d').format(derp.stun_port) : _('Off') ],
						[ _('Client verification'), verification(state, derp) ],
						[ _('Region'), `${derp.region_id} · ${derp.region_code} (${derp.region_name})` ],
						[ _('Certificate'), certificate(derp), Boolean(derp.cert_name) ]
					]),
					snippetTabs(derp),
					page.log(derp.log, _('Recent messages of derper'))
				];
			}
		});
	}
});
