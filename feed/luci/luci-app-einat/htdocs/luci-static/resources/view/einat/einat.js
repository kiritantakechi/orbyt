'use strict';
'require dom';
'require form';
'require poll';
'require rpc';
'require view';

// Network → Full-cone NAT (web-pages D5, luci-apps D1): einat's state on the
// WAN device, kept current, and its interface and public port range; the mark
// is shown and not changed. The page draws in LuCI's own widgets alone, in the
// order of the image's other pages: its state, then its settings.

const callStatus = rpc.declare({ object: 'luci.einat', method: 'status' });

// Seconds between two readings of the state.
const INTERVAL = 5;
// The kernel's ephemeral ports, which the router's own connections take: the
// public port range must stay clear of them (network/nat).
const EPHEMERAL = [ 32768, 60999 ];

// A section of the form map that draws the state with a function of its own,
// draw(state), and draws it again with each state that differs from the last.
const Panel = form.AbstractSection.extend({
	__init__(map, title, draw) {
		this.super('__init__', [ map, 'panel', title ]);
		this.draw = draw;
		this.state = null;
		this.drawn = null;
		this.node = null;
	},

	cfgsections() {
		return [];
	},

	contents() {
		return [ E('h3', {}, [ this.title ]), ...[ this.draw(this.state) ].flat() ];
	},

	update(state) {
		const read = JSON.stringify(state);

		// A state that reads as the one drawn leaves the panel as it is: what
		// is selected in it stays, and so does a button whose operation runs.
		if (read == this.drawn)
			return;

		this.drawn = read;
		this.state = state;

		if (this.node)
			dom.content(this.node, this.contents());
	},

	render() {
		this.node = E('div', { 'class': 'cbi-section' }, this.contents());

		return this.node;
	}
});

// label(tone, text): a state in the theme's tone for what it means: success,
// notice, warning or important; none for a neutral one.
function label(tone, text) {
	return E('span', { 'class': `label ${tone}` }, [ text ]);
}

// rows(rows): a table of names and their values, as Status → Overview draws
// one; a row whose value is null is left out.
function rows(rows) {
	return E('table', { 'class': 'table' }, rows.filter((row) => row[1] != null).map((row) => E('tr', { 'class': 'tr' }, [
		E('td', { 'class': 'td left', 'width': '33%' }, [ row[0] ]),
		E('td', { 'class': 'td left' }, [ row[1] ])
	])));
}

// list(items): items one under the other; a dash for none.
function list(items) {
	return items?.length ? E('div', {}, items.flatMap((item, i) => i ? [ E('br'), item ] : [ item ])) : '-';
}

// portRange(value): the range's first and last port, or null for a value
// that is none.
function portRange(value) {
	const range = /^(\d+)-(\d+)$/.exec(value ?? '');
	const first = range ? +range[1] : NaN, last = range ? +range[2] : NaN;

	return range && first >= 1024 && last <= 65535 && first <= last ? [ first, last ] : null;
}

function attachment(state) {
	if (!state.running)
		return label(state.enabled ? 'important' : '', state.enabled ? _('Not running') : _('Disabled'));

	if (!state.device)
		return label('warning', _('Waiting for %s').format(state.ifname ?? '?'));

	if (!state.addresses.length)
		return label('notice', _('Waiting for the WAN to connect'));

	return state.ingress && state.egress
		? label('success', _('Translating on %s').format(state.ifname))
		: label('important', _('Not attached to %s').format(state.ifname));
}

return view.extend({
	load() {
		return callStatus();
	},

	render(state) {
		const m = new form.Map('einat', _('Full-cone NAT'),
			_('einat translates the LAN\'s IPv4 TCP, UDP and ICMP on the WAN as full-cone NAT: a host that has sent from a port is reached at the public port einat gave it, by anyone. Other protocols, and everything while einat is stopped, go through the firewall\'s masquerade.'));

		const shown = m.section(Panel, _('State'), (state) => rows([
			[ _('NAT'), attachment(state) ],
			[ _('WAN device'), state.ifname ],
			[ _('Public address'), list(state.addresses) ],
			[ _('Public ports'), state.ports ],
			[ _('Inbound mark'), state.mark ? E('code', {}, [ state.mark ]) : null ]
		]));

		shown.update(state);
		poll.add(() => callStatus().then((now) => shown.update(now)), INTERVAL);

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
