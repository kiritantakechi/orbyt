'use strict';
'require form';
'require page';
'require view';

// Network → Full-cone NAT (web-pages D5, web-redesign D5, luci-apps D1): einat's
// state on the WAN device, kept current, and its interface and public port range;
// the mark is shown and not changed.

const call = page.operations('luci.einat', { status: [] });

// The kernel's ephemeral ports, which the router's own connections take: the
// public port range must stay clear of them (network/nat).
const EPHEMERAL = [ 32768, 60999 ];

// portRange(value): the range's first and last port, or null for a value
// that is none.
function portRange(value) {
	const range = /^(\d+)-(\d+)$/.exec(value ?? '');
	const first = range ? +range[1] : NaN, last = range ? +range[2] : NaN;

	return range && first >= 1024 && last <= 65535 && first <= last ? [ first, last ] : null;
}

// summary(state): whether einat translates on the WAN device, or what it waits
// for.
function summary(state) {
	if (!state.running)
		return state.enabled
			? page.summary('bad', _('einat is not running'), _('The firewall\'s masquerade translates instead, and hosts are not reached at a public port of their own.'))
			: page.summary(null, _('einat is off'), _('The firewall\'s masquerade translates instead.'));

	if (!state.device)
		return page.summary('warn', _('Waiting for %s').format(state.ifname ?? '?'), _('einat attaches once the device is there.'));

	if (!state.addresses.length)
		return page.summary('busy', _('Waiting for the WAN to connect'), _('einat takes the address the WAN gets.'));

	return state.ingress && state.egress
		? page.summary('good', _('Translating on %s').format(state.ifname), _('A host that has sent from a port is reached at the public port einat gave it, by anyone.'))
		: page.summary('bad', _('Not attached to %s').format(state.ifname), _('The LAN\'s IPv4 leaves untranslated until einat attaches, seconds after a start or a redial. If this stays, restart einat.'));
}

return view.extend({
	load() {
		return call.status();
	},

	render(state) {
		const m = new form.Map('einat', _('Full-cone NAT'),
			_('einat translates the LAN\'s IPv4 TCP, UDP and ICMP on the WAN; other protocols go through the firewall\'s masquerade.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				page.facts([
					[ _('WAN device'), state.ifname ],
					[ _('Public address'), state.addresses.length ? page.list(state.addresses) : null ],
					[ _('Public ports'), state.ports ],
					[ _('Inbound mark'), state.mark ? E('code', {}, [ state.mark ]) : null ]
				])
			]
		});

		page.follow(call.status, [ shown ], state);

		const s = m.section(form.NamedSection, 'config', 'einat', _('Settings'));

		let o = s.option(form.Flag, 'enabled', _('Enable'));
		o.rmempty = false;

		o = s.option(form.Value, 'ifname', _('WAN device'), _('The device einat translates on: the PPPoE session\'s, pppoe-wan.'));
		o.datatype = 'netdevname';
		o.placeholder = 'pppoe-wan';
		o.rmempty = false;

		o = s.option(form.Value, 'ports', _('Public ports'),
			_('The range einat hands out, first-last. It must stay clear of the router\'s own ports, %d-%d. Port mapping\'s limits were written from this range at the first boot: after a change, set them anew under Services → UPnP IGD & PCP.').format(EPHEMERAL[0], EPHEMERAL[1]));
		o.placeholder = '20000-29999';
		o.rmempty = false;
		o.validate = (section_id, value) => {
			const range = portRange(value);

			if (!range)
				return _('Two ports from 1024 to 65535, first-last');

			if (range[0] <= EPHEMERAL[1] && range[1] >= EPHEMERAL[0])
				return _('The range overlaps the router\'s own ports, %d-%d').format(EPHEMERAL[0], EPHEMERAL[1]);

			return true;
		};

		s.option(form.DummyValue, 'inbound_mark', _('Inbound mark'),
			_('The mark einat sets on what it translates back inward. The firewall accepts exactly those packets, and the mark allocation table reserves it: it is not changed here.'));

		return m.render();
	}
});
