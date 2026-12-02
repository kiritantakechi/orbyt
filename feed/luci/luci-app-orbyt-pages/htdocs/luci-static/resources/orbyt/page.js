'use strict';
'require baseclass';
'require dom';
'require form';
'require poll';
'require rpc';
'require ui';

// orbyt.page: what Orbyt's own pages share (web-pages D3). A page is a form
// map: its title and description, then panels for its state and operations,
// then the sections of its settings. A panel draws rows, labels, tables and
// buttons in LuCI's own widgets, and is drawn again with every new state. No
// style of its own: the theme draws the pages, the stock theme too.

// Seconds between two readings of a page's state.
const INTERVAL = 5;

// The theme's tones of a label, by what a state means.
const TONES = {
	good: 'success',
	busy: 'notice',
	warn: 'warning',
	bad: 'important'
};

// A section of a form map that draws a state with a function of its own,
// draw(state), and draws it again with each new state.
const Panel = form.AbstractSection.extend({
	__init__(map, title, description, draw) {
		this.super('__init__', [ map, 'panel', title, description ]);
		this.draw = draw;
		this.state = null;
		this.node = null;
	},

	cfgsections() {
		return [];
	},

	contents() {
		return [
			this.title ? E('h3', {}, [ this.title ]) : '',
			this.description ? E('div', { 'class': 'cbi-section-descr' }, [ this.description ]) : '',
			...[ this.state != null ? this.draw(this.state) : E('p', { 'class': 'spinning' }, [ _('Loading…') ]) ].flat()
		];
	},

	update(state) {
		this.state = state;

		if (this.node)
			dom.content(this.node, this.contents());
	},

	render() {
		this.node = E('div', { 'class': 'cbi-section' }, this.contents());

		return this.node;
	}
});

return baseclass.extend({
	Panel,

	// operation(method, params): a function that calls one of the backend's
	// operations with the given parameters, in their order.
	operation(method, params) {
		return rpc.declare({
			object: 'luci.orbyt',
			method,
			params: params ?? []
		});
	},

	// follow(read, panels): read the state every few seconds, and draw it in
	// each of the panels.
	follow(read, panels) {
		poll.add(() => read().then((state) => panels.forEach((panel) => panel.update(state))), INTERVAL);
	},

	// label(tone, text): a state in the theme's tone for what it means: good,
	// busy, warn or bad.
	label(tone, text) {
		return E('span', { 'class': `label ${TONES[tone] ?? ''}` }, [ text ]);
	},

	// rows(rows): a table of names and their values, as Status → Overview
	// draws one; a row whose value is null is left out.
	rows(rows) {
		return E('table', { 'class': 'table' }, rows.filter((row) => row[1] != null).map((row) => E('tr', { 'class': 'tr' }, [
			E('td', { 'class': 'td left', 'width': '33%' }, [ row[0] ]),
			E('td', { 'class': 'td left' }, [ row[1] ])
		])));
	},

	// table(titles, rows, empty): a table of rows under their columns' titles,
	// stacked on a phone; empty is said where there is no row.
	table(titles, rows, empty) {
		return E('table', { 'class': 'table cbi-section-table' }, [
			E('tr', { 'class': 'tr table-titles' }, titles.map((title) => E('th', { 'class': 'th' }, [ title ]))),
			...(rows.length ? rows.map((row) => E('tr', { 'class': 'tr cbi-section-table-row' }, row.map((cell, i) =>
				E('td', { 'class': 'td', 'data-title': titles[i] }, [ cell ])))) : [
				E('tr', { 'class': 'tr placeholder' }, [ E('td', { 'class': 'td' }, [ E('em', {}, [ empty ]) ]) ])
			])
		]);
	},

	// list(items): items one under the other.
	list(items) {
		return items.length ? E('div', {}, items.flatMap((item, i) => i ? [ E('br'), item ] : [ item ])) : '-';
	},

	// log(lines): a tool's last lines in the system log.
	log(lines) {
		return lines?.length ? E('pre', { 'class': 'command-output' }, [ lines.join('\n') ]) : E('em', {}, [ _('No recent messages.') ]);
	},

	// action(title, buttons, description): an operation as LuCI's form draws a
	// button: its title, then its buttons and what they do.
	action(title, buttons, description) {
		return E('div', { 'class': 'cbi-value' }, [
			E('label', { 'class': 'cbi-value-title' }, [ title ]),
			E('div', { 'class': 'cbi-value-field' }, [
				...buttons.flatMap((button) => [ button, ' ' ]),
				description ? E('div', { 'class': 'cbi-value-description' }, [ description ]) : ''
			])
		]);
	},

	// button(role, text, handle, disabled): a button of LuCI's role (action,
	// apply, positive, negative, neutral) that shows its spinner while handle()
	// runs.
	button(role, text, handle, disabled) {
		return E('button', {
			'class': `cbi-button cbi-button-${role}`,
			'disabled': disabled ? '' : null,
			'click': ui.createHandlerFn(this, handle)
		}, [ text ]);
	},

	// bytes(n): a size in binary units.
	bytes(n) {
		return n != null ? '%1024.2mB'.format(n) : null;
	},

	// time(seconds): a moment as the browser writes it.
	time(seconds) {
		return seconds ? new Date(seconds * 1000).toLocaleString() : null;
	},

	// done(result, success): what an operation answered: its failure as a
	// notification, its success as a short one when it has a message.
	done(result, success, failures) {
		if (result?.error) {
			const said = failures?.[result.error] ?? _('The operation failed.');

			ui.addNotification(null, [
				E('p', {}, [ said ]),
				result.output ? E('pre', {}, [ result.output ]) : ''
			], 'danger');

			return false;
		}

		if (success)
			ui.addTimeLimitedNotification(null, E('p', {}, [ success ]), 5000, 'info');

		return true;
	},

	// ask(title, body, confirm, run, ready): ask before what cannot be undone
	// (web-pages D7). The modal says what will happen; run() runs only from its
	// confirming button, which closes it first, and which ready(), when given,
	// enables once it holds.
	ask(title, body, confirm, run, ready) {
		const go = E('button', {
			'class': 'cbi-button cbi-button-negative important',
			'disabled': ready ? '' : null,
			'click': () => {
				ui.hideModal();

				return run();
			}
		}, [ confirm ]);

		ui.showModal(title, [
			...body,
			E('div', { 'class': 'right' }, [
				E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Cancel') ]), ' ', go
			])
		]);

		if (ready) {
			const check = () => { go.disabled = !ready(); };

			document.querySelectorAll('.modal input').forEach((input) => input.addEventListener('input', check));
			document.querySelectorAll('.modal input').forEach((input) => input.addEventListener('change', check));
		}
	},

	// rebooting(text): wait for the router to come back, as LuCI's own reboot
	// does.
	rebooting(text) {
		ui.showModal(_('Rebooting…'), [ E('p', { 'class': 'spinning' }, [ text ]) ]);
		ui.awaitReconnect(window.location.host);
	}
});
