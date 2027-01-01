'use strict';
'require baseclass';
'require form';
'require page';
'require tailscale.backend as backend';

// tailscale.settings: one form in tabs over the node, its Peer Relay and the
// DERP server. The node's and Peer Relay's settings are tailscaled's, so they are
// there while it runs; the DERP server's are the router's own.

// Valid node hostname label in the tailnet, or empty for the system hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
// Default routes advertised via the exit node flag rather than subnet routes.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];
const REGION_CODE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/;
const PORT = 'and(port,min(1))';
// Prefix of the DERP server's options in the form.
const DERP = 'derp_';

// entered(settings, prefix): spell settings as the form's options.
function entered(settings, prefix = '') {
	return Object.fromEntries(Object.entries(settings).map(([ name, value ]) =>
		[ prefix + name, typeof value == 'boolean' ? (value ? '1' : '0') : value ]));
}

// changed(get, settings, prefix): return those of settings that the form's
// options differ from, as the form has them.
function changed(get, settings, prefix = '') {
	return Object.fromEntries(Object.entries(settings).map(([ name, value ]) => {
		const option = get(prefix + name);

		return [ name, typeof value == 'boolean' ? option == '1' : Array.isArray(value) ? L.toArray(option) : option ?? '' ];
	}).filter(([ name, value ]) => JSON.stringify(value) != JSON.stringify(settings[name])));
}

// apply(operation, settings, changes): have the backend take changes, if any,
// and keep them as settings.
function apply(operation, settings, changes) {
	return Object.keys(changes).length ? operation(changes).then(() => Object.assign(settings, changes)) : Promise.resolve();
}

// addNode(s, node): add the options of the node and of its Peer Relay.
function addNode(s, node) {
	s.tab('node', _('Node & routes'));
	s.tab('peer_relay', _('Peer Relay'));

	let o = s.taboption('node', form.Value, 'hostname', _('Name'), _('The router\'s name in the tailnet; empty for its hostname.'));
	o.placeholder = node.self?.name ?? '';
	o.validate = (section_id, value) => HOSTNAME.test(value) || _('Letters, digits and hyphens, at most 63');

	o = s.taboption('node', form.DynamicList, 'routes', _('Advertised routes'),
		_('The networks the tailnet reaches through the router, such as the LAN. The tailnet\'s administrator approves each.'));
	o.datatype = 'cidr';
	if (node.lan)
		o.value(node.lan, _('LAN (%s)').format(node.lan));
	o.validate = (section_id, value) => !EXIT_ROUTES.includes(value) || _('The exit node\'s setting advertises the default routes');

	s.taboption('node', form.Flag, 'exit_node', _('Exit node'),
		_('Offers the router to the tailnet as an exit node, for its peers\' internet traffic. The tailnet\'s administrator approves it.'));

	s.taboption('node', form.Flag, 'accept_routes', _('Accept routes'),
		_('The router takes the routes other nodes advertise, and reaches their networks through the tailnet.'));

	o = s.taboption('peer_relay', form.Value, 'relay_port', _('UDP port'),
		_('Peers that cannot connect directly relay through this port, which the WAN then accepts. Empty turns Peer Relay off; with 0 tailscaled picks a random port, which the WAN keeps closed.'));
	o.datatype = 'port';
	o.placeholder = _('Off');
	o.validate = (section_id, value) => s.formvalue(section_id, 'derp_stun') != '1' || value != s.formvalue(section_id, 'derp_stun_port') ||
		_('The DERP server\'s STUN has this port');

	o = s.taboption('peer_relay', form.DynamicList, 'relay_endpoints', _('Static endpoints'),
		_('More addresses that lead to the port, such as those of a router in front that forwards it: 198.51.100.1:41642 or [2001:db8::1]:41642.'));
	o.datatype = 'ipaddrport(1)';
}

// addDerp(s): add the options of the DERP server.
function addDerp(s) {
	s.tab('derp', _('DERP server'));

	let o = s.taboption('derp', form.Value, 'derp_hostname', _('Hostname'),
		_('A DNS name that leads to the router. The server takes the certificate that the router has from ACME for it. Without a hostname or such a certificate it signs its own, which peers check by its fingerprint.'));
	o.datatype = 'hostname(1)';
	o.placeholder = 'derp.example.com';

	o = s.taboption('derp', form.Value, 'derp_port', _('TCP port'), _('The port of the relay\'s TLS connections.'));
	o.datatype = PORT;
	o.rmempty = false;

	s.taboption('derp', form.Flag, 'derp_stun', _('STUN'), _('Tells peers their public address and port, which they need to connect directly.'));

	o = s.taboption('derp', form.Value, 'derp_stun_port', _('STUN UDP port'));
	o.datatype = PORT;
	o.depends('derp_stun', '1');
	o.retain = true;
	o.rmempty = false;

	s.taboption('derp', form.Flag, 'derp_verify_clients', _('Verify clients'),
		_('Admits only the peers that the router\'s own node knows, so the node must be connected. Without it, anyone who learns the server\'s address can relay through it.'));

	o = s.taboption('derp', form.Value, 'derp_region_id', _('Region ID'), _('The server\'s number in the DERP map, from 900 on: the lower ones are Tailscale\'s.'));
	o.datatype = 'and(uinteger,range(900,65535))';
	o.rmempty = false;

	o = s.taboption('derp', form.Value, 'derp_region_code', _('Region code'), _('Short name of the server in the peers\' status.'));
	o.rmempty = false;
	o.validate = (section_id, value) => REGION_CODE.test(value) || _('Letters, digits, hyphens and underscores, at most 32');

	o = s.taboption('derp', form.Value, 'derp_region_name', _('Region name'));
	o.datatype = 'maxlength(64)';
	o.rmempty = false;
}

return baseclass.extend({
	form() {
		// The settings as the router has them.
		let node = null;
		let derp = null;

		return page.settings((state) => {
			node = state.node.settings ?? {};
			// Its own button enables the server.
			derp = { ...state.derp.settings };
			delete derp.enabled;

			const m = new form.JSONMap({ settings: { ...entered(node), ...entered(derp, DERP) } });
			const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'),
				_('Applied at once. A login on this page keeps them; a configuration push that logs the node in replaces the node\'s with its own.'));

			if (state.node.settings)
				addNode(s, state.node);

			addDerp(s);

			return m;
		},
		(get) => apply(backend.set, node, changed(get, node))
			.then(() => apply(backend.derp_set, derp, changed(get, derp, DERP)))
			.then(() => page.done(_('The settings are applied.'))),
		({ node: { running, logged_in } }) => String([ running, logged_in ]));
	}
});
