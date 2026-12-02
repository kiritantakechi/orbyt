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

// The backend's object (web-pages D4).
const BACKEND = 'luci.orbyt';

// Seconds between two readings of a page's state.
const INTERVAL = 5;

// Seconds a router may take to go down for a reboot it was asked for: an
// upgrade checks its image and saves the settings first.
const DOWN_TIMEOUT = 180;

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

	// operations(declared): the backend's operations a page calls, by name,
	// each a function that takes its parameters in their declared order:
	// operations({ pod_logs: [ 'name' ] }).pod_logs('web').
	operations(declared) {
		return Object.fromEntries(Object.entries(declared).map(([ method, params ]) =>
			[ method, rpc.declare({ object: BACKEND, method, params }) ]));
	},

	// follow(read, panels, state): draw the state in each of the panels, then
	// read it again every few seconds and draw it anew.
	follow(read, panels, state) {
		panels.forEach((panel) => panel.update(state));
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

	// list(items): items one under the other; a dash for none.
	list(items) {
		return items?.length ? E('div', {}, items.flatMap((item, i) => i ? [ E('br'), item ] : [ item ])) : '-';
	},

	// messages(lines): a tool's last lines in the system log, the panel's whole
	// width under its state; nothing when there are none.
	messages(lines) {
		return lines?.length ? E('div', {}, [
			E('h4', {}, [ _('Recent messages') ]),
			E('pre', { 'class': 'command-output' }, [ lines.join('\n') ])
		]) : '';
	},

	// field(title, contents, description): a title and what it names, as
	// LuCI's form draws an option: a field of a dialog, or an operation's
	// buttons.
	field(title, contents, description) {
		return E('div', { 'class': 'cbi-value' }, [
			E('label', { 'class': 'cbi-value-title' }, [ title ]),
			E('div', { 'class': 'cbi-value-field' }, [
				...[ contents ].flat(),
				description ? E('div', { 'class': 'cbi-value-description' }, [ description ]) : ''
			])
		]);
	},

	// action(title, buttons, description): an operation: its title, then its
	// buttons and what they do.
	action(title, buttons, description) {
		return this.field(title, this.buttons(buttons), description);
	},

	// buttons(buttons): buttons side by side, in a table's cell as in a form.
	buttons(buttons) {
		return buttons.flatMap((button, i) => i ? [ ' ', button ] : [ button ]);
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

	// footer(text, handle): a page's one button below its settings, where
	// LuCI's footer puts Save & Apply, for a page whose settings are not UCI's.
	footer(text, handle) {
		return E('div', { 'class': 'cbi-page-actions' }, [
			E('button', { 'class': 'btn cbi-button cbi-button-apply important', 'click': ui.createHandlerFn(this, handle) }, [ text ])
		]);
	},

	// input(type, placeholder): a text field of a dialog, which the browser
	// neither fills nor corrects.
	input(type, placeholder) {
		return E('input', {
			'type': type,
			'class': 'cbi-input-text',
			'placeholder': placeholder ?? '',
			'autocomplete': 'off',
			'spellcheck': 'false'
		});
	},

	// bytes(n): a size in binary units.
	bytes(n) {
		return n != null ? '%1024.2mB'.format(n) : null;
	},

	// time(at): a moment, in seconds since the epoch or as an ISO time, as the
	// browser writes it; null for none or Go's zero time.
	time(at) {
		const ms = typeof at == 'number' ? at * 1000 : Date.parse(at ?? '');

		return ms > 0 ? new Date(ms).toLocaleString() : null;
	},

	// done(result, success, failures): what an operation answered: its failure
	// as a notification, said as failures names it, with what the command
	// said; its success as a short one when there is a message for it.
	done(result, success, failures) {
		if (result?.error) {
			ui.addNotification(null, [
				E('p', {}, [ failures?.[result.error] ?? _('The operation failed.') ]),
				result.output ? E('pre', {}, [ result.output ]) : ''
			], 'danger');

			return false;
		}

		if (success)
			ui.addTimeLimitedNotification(null, E('p', {}, [ success ]), 5000, 'info');

		return true;
	},

	// dialog(role, title, body, confirm, run, ready): a modal whose confirming
	// button, of LuCI's role, closes it and runs run(); ready(), when given,
	// enables the button while it holds, as the fields change.
	dialog(role, title, body, confirm, run, ready) {
		const go = E('button', {
			'class': `cbi-button cbi-button-${role} important`,
			'disabled': ready && !ready() ? '' : null,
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

		if (ready)
			document.querySelectorAll('.modal input').forEach((input) => [ 'input', 'change' ].forEach((event) =>
				input.addEventListener(event, () => { go.disabled = !ready(); })));
	},

	// ask(title, body, confirm, run, ready): ask before what cannot be undone
	// (web-pages D7): a dialog that says what will happen, its confirming
	// button in the danger role.
	ask(title, body, confirm, run, ready) {
		this.dialog('negative', title, body, confirm, run, ready);
	},

	// show(title, body): a modal that only shows, closed by its button.
	show(title, body) {
		ui.showModal(title, [
			...body,
			E('div', { 'class': 'right' }, [ E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Close') ]) ])
		]);
	},

	// rebooting(text, hosts): wait for the router to go down, then for it to
	// come back at its address or one of the hosts, as LuCI's own reboot does.
	// A router still up after DOWN_TIMEOUT did not reboot: the page shows again,
	// with its tool's messages.
	rebooting(text, hosts) {
		const deadline = Date.now() + DOWN_TIMEOUT * 1000;
		const protocol = window.location.protocol.replace(/:$/, '');
		const wait = () => ui.pingDevice(protocol, window.location.host).then(() => {
			if (Date.now() < deadline)
				return new Promise((resolve) => window.setTimeout(resolve, 1000)).then(wait);

			ui.hideModal();
			ui.addNotification(null, E('p', {}, [ _('The router did not reboot. Its recent messages say why.') ]), 'danger');
		}, () => ui.awaitReconnect(window.location.host, ...(hosts ?? [])));

		ui.showModal(_('Rebooting…'), [ E('p', { 'class': 'spinning' }, [ text ]) ]);

		return wait();
	}
});
