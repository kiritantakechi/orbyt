'use strict';
'require baseclass';
'require form';
'require page';
'require validation';

// tailscale.settings: unified three-tab settings card (Node & routes, Peer
// relay, DERP server) driven by polled status. Remains usable for DERP server
// configuration even when tailscaled is stopped, and saves only modified
// sections while ordering mutual UDP port handoffs safely.

// Valid node hostname label in the tailnet, or empty for the system hostname.
const HOSTNAME = /^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)?$/;
// Default routes advertised via the exit node flag rather than subnet routes.
const EXIT_ROUTES = [ '0.0.0.0/0', '::/0' ];
const REGION_CODE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/;

// validPort(value): check that value is a decimal TCP/UDP port in 1..65535.
function validPort(value) {
	if (!/^[1-9]\d{0,4}$/.test(value ?? ''))
		return false;

	const port = +value;

	return port >= 1 && port <= 65535;
}

// validHostname(value): check that value is a valid RFC 1123 DNS hostname.
function validHostname(value) {
	if (typeof value != 'string' || !value.length || value.length > 253)
		return false;

	const labels = value.split('.');

	return !/^\d+$/.test(labels[labels.length - 1]) &&
		labels.every((label) => /^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/.test(label));
}

// validEndpoint(value): check that value is an IPv4:port or [IPv6]:port literal.
function validEndpoint(value) {
	const v6 = /^\[([^\]]+)\]:([1-9]\d{0,4})$/.exec(value ?? '');

	if (v6)
		return validation.parseIPv6(v6[1]) != null && validPort(v6[2]);

	const v4 = /^([^:]+):([1-9]\d{0,4})$/.exec(value ?? '');

	return v4 != null && validation.parseIPv4(v4[1]) != null && validPort(v4[2]);
}

// validRegionName(value): check that value is a non-empty single-line region title.
function validRegionName(value) {
	return typeof value == 'string' && value.trim().length > 0 && value.length <= 64 && !/[\r\n\0]/.test(value);
}

// portConflict(conflicts, proto, port): return the owner holding proto/port, or null.
function portConflict(conflicts, proto, port) {
	const direct = conflicts?.[proto]?.[String(port)];

	if (direct)
		return direct;

	const ranged = (conflicts?.ranges ?? []).find((range) => port >= range.low && port <= range.high);

	return ranged?.owner ?? null;
}

// liveFlag(option, sectionId): read the current checked state of a form.Flag option.
function liveFlag(option, sectionId) {
	return option ? (option.formvalue(sectionId) ?? option.cfgvalue(sectionId)) == '1' : false;
}

// liveValue(option, sectionId): read the current text value of a form.Value option.
function liveValue(option, sectionId) {
	return option ? String(option.formvalue(sectionId) ?? option.cfgvalue(sectionId) ?? '').trim() : '';
}

return baseclass.extend({
	build(call) {
		let savedNode = null;
		let savedDerp = null;

		return page.settings((state) => {
			const derp = state.derp ?? {};
			const nodeSettings = state.running && state.settings ? state.settings : null;

			savedNode = nodeSettings ? {
				hostname: nodeSettings.hostname ?? '',
				routes: [ ...(nodeSettings.routes ?? []) ],
				exit_node: Boolean(nodeSettings.exit_node),
				accept_routes: Boolean(nodeSettings.accept_routes),
				relay_port: nodeSettings.relay_port ?? '',
				relay_endpoints: [ ...(nodeSettings.relay_endpoints ?? []) ]
			} : null;

			savedDerp = {
				enabled: Boolean(derp.enabled),
				hostname: (derp.configured_hostname ?? '').trim().toLowerCase(),
				port: derp.port ?? 8443,
				stun: derp.stun !== false,
				stun_port: derp.stun_port ?? 3478,
				verify_clients: derp.verify_clients !== false,
				region_id: derp.region_id ?? 900,
				region_code: derp.region_code ?? 'orbyt',
				region_name: derp.region_name ?? 'Orbyt'
			};

			const data = {
				derp_enabled: savedDerp.enabled ? '1' : '0',
				derp_hostname: savedDerp.hostname,
				derp_port: String(savedDerp.port),
				derp_stun: savedDerp.stun ? '1' : '0',
				derp_stun_port: String(savedDerp.stun_port),
				derp_verify_clients: savedDerp.verify_clients ? '1' : '0',
				derp_region_id: String(savedDerp.region_id),
				derp_region_code: savedDerp.region_code,
				derp_region_name: savedDerp.region_name
			};

			if (savedNode) {
				Object.assign(data, {
					hostname: savedNode.hostname,
					routes: savedNode.routes,
					exit_node: savedNode.exit_node ? '1' : '0',
					accept_routes: savedNode.accept_routes ? '1' : '0',
					relay_port: savedNode.relay_port,
					relay_endpoints: savedNode.relay_endpoints
				});
			}

			const m = new form.JSONMap({ settings: data });
			const s = m.section(form.NamedSection, 'settings', 'settings', _('Settings'),
				_('The node\'s settings in Tailscale, applied at once. A login keeps them; the configuration push\'s login sets them anew.'));

			s.tab('node', _('Node & routes'));
			s.tab('peer_relay', _('Peer relay'));
			s.tab('derp', _('DERP server'));

			let optRelayPort = null;
			let optDerpEnabled = null;
			let optDerpStun = null;
			let optDerpStunPort = null;
			let o;

			if (savedNode) {
				o = s.taboption('node', form.Value, 'hostname', _('Name'), _('The router\'s name in the tailnet; empty for its hostname.'));
				o.placeholder = state.self?.name ?? '';
				o.validate = (sectionId, value) => HOSTNAME.test(value) || _('Letters, digits and hyphens, at most 63');

				o = s.taboption('node', form.DynamicList, 'routes', _('Advertised routes'),
					_('The networks the tailnet reaches through the router, such as the LAN. The tailnet\'s administrator approves each.'));
				o.datatype = 'cidr';
				if (state.lan)
					o.value(state.lan, _('LAN (%s)').format(state.lan));
				o.validate = (sectionId, value) => !EXIT_ROUTES.includes(value) || _('The exit node\'s setting advertises the default routes');

				s.taboption('node', form.Flag, 'exit_node', _('Exit node'),
					_('Offers the router to the tailnet as an exit node, for its peers\' internet traffic. The tailnet\'s administrator approves it.'));

				s.taboption('node', form.Flag, 'accept_routes', _('Accept routes'),
					_('The router takes the routes other nodes advertise, and reaches their networks through the tailnet.'));

				optRelayPort = s.taboption('peer_relay', form.Value, 'relay_port', _('UDP port'),
					_('Opens a UDP peer-relay port on the WAN while the node is connected; leave empty to turn peer relay off.'));
				optRelayPort.placeholder = '40000';
				optRelayPort.optional = true;
				optRelayPort.validate = (sectionId, value) => {
					const trimmed = (value ?? '').trim();

					if (!trimmed.length)
						return true;

					if (!validPort(trimmed))
						return _('A port from 1 to 65535');

					const port = +trimmed;
					const owner = portConflict(state.conflicts, 'udp', port);

					if (owner)
						return _('Port %d is already used by %s').format(port, owner);

					if (liveFlag(optDerpEnabled, sectionId) && liveFlag(optDerpStun, sectionId) && +liveValue(optDerpStunPort, sectionId) === port)
						return _('Port %d is already used by DERP STUN').format(port);

					return true;
				};

				o = s.taboption('peer_relay', form.DynamicList, 'relay_endpoints', _('Static endpoints'),
					_('Optional public IP:port or [IPv6]:port addresses advertised for this peer relay, for example behind port forwarding.'));
				o.placeholder = '203.0.113.1:40000';
				o.validate = (sectionId, value) => !value || validEndpoint(value.trim()) || _('An IP:port or [IPv6]:port address');
			}
			else {
				o = s.taboption('node', form.DummyValue, '_node_stopped', _('Node'));
				o.cfgvalue = () => _('tailscaled is not running.');

				o = s.taboption('peer_relay', form.DummyValue, '_relay_stopped', _('Peer relay'));
				o.cfgvalue = () => _('tailscaled is not running.');
			}

			optDerpEnabled = s.taboption('derp', form.Flag, 'derp_enabled', _('Enable DERP server'),
				_('Runs derper on the router and opens the configured relay ports on the WAN.'));

			o = s.taboption('derp', form.Value, 'derp_hostname', _('Hostname'),
				_('Public DNS name for TLS; leave empty to use a persistent self-signed certificate pinned by SHA-256 fingerprint.'));
			o.placeholder = (!derp.configured_hostname && derp.hostname) ? derp.hostname : 'orbyt.derp.internal';
			o.optional = true;
			o.validate = (sectionId, value) => !value || validHostname(value.trim().toLowerCase()) || _('A valid DNS hostname');

			o = s.taboption('derp', form.Value, 'derp_port', _('HTTPS port'),
				_('TCP port on which derper serves TLS relay traffic.'));
			o.placeholder = '8443';
			o.rmempty = false;
			o.validate = (sectionId, value) => {
				const trimmed = (value ?? '').trim();

				if (!validPort(trimmed))
					return _('A port from 1 to 65535');

				if (!liveFlag(optDerpEnabled, sectionId))
					return true;

				const port = +trimmed;
				const owner = portConflict(state.conflicts, 'tcp', port);

				return owner ? _('Port %d is already used by %s').format(port, owner) : true;
			};

			optDerpStun = s.taboption('derp', form.Flag, 'derp_stun', _('Enable STUN'),
				_('Answers UDP STUN probes so peers can discover their public NAT mapping.'));

			optDerpStunPort = s.taboption('derp', form.Value, 'derp_stun_port', _('STUN UDP port'),
				_('UDP port on which derper answers STUN binding requests.'));
			optDerpStunPort.depends('derp_stun', '1');
			optDerpStunPort.retain = true;
			optDerpStunPort.placeholder = '3478';
			optDerpStunPort.rmempty = false;
			optDerpStunPort.validate = (sectionId, value) => {
				const trimmed = (value ?? '').trim();

				if (!validPort(trimmed))
					return _('A port from 1 to 65535');

				if (!liveFlag(optDerpEnabled, sectionId) || !liveFlag(optDerpStun, sectionId))
					return true;

				const port = +trimmed;
				const owner = portConflict(state.conflicts, 'udp', port);

				if (owner)
					return _('Port %d is already used by %s').format(port, owner);

				if (optRelayPort && +liveValue(optRelayPort, sectionId) === port)
					return _('Port %d is already used by Peer relay').format(port);

				return true;
			};

			s.taboption('derp', form.Flag, 'derp_verify_clients', _('Verify clients'),
				_('Admits only peers known to the local tailscaled node. Turning this off exposes the relay to anyone who learns its address and certificate.'));

			o = s.taboption('derp', form.Value, 'derp_region_id', _('Region ID'),
				_('Custom DERP region number (900–65535, reserved for private relays).'));
			o.datatype = 'range(900,65535)';
			o.placeholder = '900';
			o.rmempty = false;

			o = s.taboption('derp', form.Value, 'derp_region_code', _('Region code'),
				_('Short region tag shown in netcheck and peer status.'));
			o.placeholder = 'orbyt';
			o.rmempty = false;
			o.validate = (sectionId, value) => REGION_CODE.test((value ?? '').trim()) || _('Letters, digits, hyphens and underscores, at most 32');

			o = s.taboption('derp', form.Value, 'derp_region_name', _('Region name'),
				_('Human-readable region label in the tailnet\'s DERP map.'));
			o.placeholder = 'Orbyt';
			o.rmempty = false;
			o.validate = (sectionId, value) => validRegionName(value ?? '') || _('A name of at most 64 characters');

			return m;
		}, (get) => {
			const nextNode = savedNode ? {
				hostname: (get('hostname') ?? '').trim(),
				routes: L.toArray(get('routes')).map((route) => String(route).trim()).filter(Boolean),
				exit_node: get('exit_node') == '1',
				accept_routes: get('accept_routes') == '1',
				relay_port: (get('relay_port') ?? '').trim(),
				relay_endpoints: L.toArray(get('relay_endpoints')).map((endpoint) => String(endpoint).trim()).filter(Boolean)
			} : null;

			const nextDerp = {
				enabled: get('derp_enabled') == '1',
				hostname: (get('derp_hostname') ?? '').trim().toLowerCase(),
				port: +(get('derp_port') || savedDerp.port),
				stun: get('derp_stun') == '1',
				stun_port: +(get('derp_stun_port') || savedDerp.stun_port),
				verify_clients: get('derp_verify_clients') == '1',
				region_id: +(get('derp_region_id') || savedDerp.region_id),
				region_code: (get('derp_region_code') ?? '').trim(),
				region_name: (get('derp_region_name') ?? '').trim()
			};

			const nodeChanged = nextNode != null && JSON.stringify(nextNode) !== JSON.stringify(savedNode);
			const derpChanged = JSON.stringify(nextDerp) !== JSON.stringify(savedDerp);

			const applyNode = () => call.set(
				nextNode.hostname,
				nextNode.routes,
				nextNode.exit_node,
				nextNode.accept_routes,
				nextNode.relay_port,
				nextNode.relay_endpoints
			).then(() => { savedNode = nextNode; });

			const applyDerp = () => call.derp_set(
				nextDerp.enabled,
				nextDerp.hostname,
				nextDerp.port,
				nextDerp.stun,
				nextDerp.stun_port,
				nextDerp.verify_clients,
				nextDerp.region_id,
				nextDerp.region_code,
				nextDerp.region_name
			).then(() => { savedDerp = nextDerp; });

			let steps = Promise.resolve();

			if (nodeChanged && derpChanged && savedDerp.enabled && savedDerp.stun && +nextNode.relay_port === savedDerp.stun_port)
				steps = steps.then(applyDerp).then(applyNode);
			else {
				if (nodeChanged)
					steps = steps.then(applyNode);
				if (derpChanged)
					steps = steps.then(applyDerp);
			}

			return steps.then(() => page.done(_('The settings are applied.')));
		}, (state) => `${state.running}:${state.logged_in}:${state.derp?.enabled}`);
	}
});
