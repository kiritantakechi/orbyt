'use strict';
'require baseclass';
'require dom';
'require form';
'require poll';
'require rpc';
'require ui';

// page: what the pages of Orbyt's LuCI apps share (shared-parts D1, web-redesign
// D4). A page is a form map: panels, then the sections of its settings. Its first
// panel is a summary: its state in a sentence, with the operations on it beside;
// the panels after it show what the page drives, each thing with the operations
// on it. A page is drawn before its state is known, and follows it: a panel is
// drawn again with every state that differs from the one drawn.
// An operation that fails rejects, however it failed, and the button or the dialog
// that ran it says so. The parts are LuCI's own widgets, which the theme draws,
// laid out by page.css, which the page's menu entry links.

// Seconds between two readings of a page's state.
const INTERVAL = 5;

// Seconds a router may take to reboot once it was asked to.
const REBOOT_TIMEOUT = 180;

// The theme's labels, by what a state means; page.css has the same tones.
const TONES = {
	good: 'success',
	busy: 'notice',
	warn: 'warning',
	bad: 'important'
};

// The title of the log of the tools a page runs.
const RECENT = _('Recent messages');

// The titles of the logs that are open, which stay so as their panels are drawn
// again.
const opened = new Set();

// within(seconds): a test that holds for that long from now on.
function within(seconds) {
	const end = Date.now() + seconds * 1000;

	return () => Date.now() < end;
}

// none(text): what a panel says where it has nothing to show.
function none(text) {
	return E('p', { 'class': 'page-none' }, [ text ]);
}

// head(classes, tone, text, buttons): a title with what belongs to it, and the
// operations on it at its end.
function head(classes, tone, text, buttons) {
	return E('div', { 'class': classes, 'data-tone': tone }, [
		E('div', {}, text),
		buttons?.length ? E('div', { 'class': 'page-buttons' }, buttons) : ''
	]);
}

// summary(tone, title, text, buttons): a page's state in a sentence, in the tone
// of what it means, none for a state neither good nor bad; what follows from it;
// the operations on it.
function summary(tone, title, text, buttons) {
	return head('page-head page-summary', tone ?? '', [
		E('h3', {}, [ title ]),
		text ? E('p', {}, [ text ].flat()) : ''
	], buttons);
}

// A section of a form map that shows a state, and shows it again with each state
// that differs from the last: map.section(page.Panel, { draw, title, description,
// buttons }), where draw(state) is what it shows, under its title and its
// description, and buttons(state) the operations at the end of the title's line.
// Until the first state it shows that it waits, or why the state cannot be read.
const Panel = form.AbstractSection.extend({
	__init__(map, parts) {
		this.super('__init__', [ map, 'panel', parts.title, parts.description ]);
		this.parts = parts;
		this.state = null;
		this.drawn = null;
		this.waiting = E('p', { 'class': 'spinning' }, [ _('Reading the state…') ]);
		this.node = null;
	},

	cfgsections() {
		return [];
	},

	contents() {
		const { draw, title, description, buttons } = this.parts;

		return [
			title ? head('page-head', null, [
				E('h3', {}, [ title ]),
				description ? E('div', { 'class': 'cbi-section-descr' }, [ description ]) : ''
			], this.state && buttons?.(this.state)) : '',
			...[ this.state ? draw(this.state) : this.waiting ].flat(Infinity)
		];
	},

	// The panel as it is now, once it is on the page.
	redraw() {
		if (this.node)
			dom.content(this.node, this.contents());
	},

	update(state) {
		const read = JSON.stringify(state);

		// A state that reads as the one drawn leaves the panel as it is: what
		// is selected in it stays, and so does a button whose operation runs.
		if (read == this.drawn)
			return;

		this.drawn = read;
		this.state = state;
		this.redraw();
	},

	// A state read before stays: only a page that has none yet says that it
	// cannot be read.
	unread(error) {
		if (this.state)
			return;

		this.waiting = [
			summary('bad', _('The state cannot be read'), _('This page keeps trying.')),
			E('pre', {}, [ error.message ])
		];
		this.redraw();
	},

	render() {
		this.node = E('div', { 'class': 'cbi-section page-panel' }, this.contents());

		return this.node;
	}
});

// failure(answer, failures): the error of an operation that answered one: what
// the page says of it, as failures names it, and what the command said.
function failure(answer, failures) {
	return Object.assign(new Error(answer.output ?? ''), { said: failures?.[answer.error] });
}

return baseclass.extend({
	Panel,

	// operations(object, declared, failures): a backend's operations a page
	// calls, by name, each a function that takes its parameters in their
	// declared order: operations('luci.orbyt', { pod_logs: [ 'name' ] })
	// .pod_logs('web'). It rejects when rpcd refuses the call, when no answer
	// comes in time, and when the answer is a failure, which failures names.
	operations(object, declared, failures) {
		return Object.fromEntries(Object.entries(declared).map(([ method, params ]) => {
			const call = rpc.declare({ object, method, params, reject: true });

			return [ method, (...args) => call(...args).then((answer) => {
				if (answer?.error)
					throw failure(answer, failures);

				return answer;
			}) ];
		}));
	},

	// follow(read, panels): read the state, now and every few seconds, and draw
	// it in each of the panels. A reading that fails leaves what is drawn; the
	// first panel says so while nothing is.
	follow(read, panels) {
		poll.add(() => read().then(
			(state) => panels.forEach((panel) => panel.update(state)),
			(error) => panels[0].unread(error)), INTERVAL);
	},

	// label(tone, text): a state in the theme's tone for what it means: good,
	// busy, warn or bad.
	label(tone, text) {
		return E('span', { 'class': `label ${TONES[tone] ?? ''}` }, [ text ]);
	},

	summary,

	// facts(facts): names and their values, [ name, value, wide ], side by side;
	// a wide one takes the line, and one whose value is null is left out.
	facts(facts) {
		const known = facts.filter(([ , value ]) => value != null);

		return known.length ? E('dl', { 'class': 'page-facts' }, known.map(([ name, value, wide ]) =>
			E('div', { 'class': wide ? 'wide' : null }, [ E('dt', {}, [ name ]), E('dd', {}, [ value ].flat()) ]))) : '';
	},

	// cards(cards, empty): the things a page drives, side by side, each { title,
	// label, tone, contents, buttons }: its name and its state, what there is to
	// say of it, the operations on it; a tone, for the one that stands out, on
	// its edge. empty is said where there is none.
	cards(cards, empty) {
		return cards.length ? E('div', { 'class': 'page-cards' }, cards.map(({ title, label, tone, contents, buttons }) =>
			E('div', { 'class': 'page-card', 'data-tone': tone }, [
				E('div', { 'class': 'page-title' }, [ E('strong', {}, [ title ]), label ?? '' ]),
				...[ contents ?? [] ].flat(),
				buttons?.length ? this.buttons(buttons) : ''
			]))) : none(empty);
	},

	// meter(used, total): how much of a size is used, as LuCI's status pages
	// show it.
	meter(used, total) {
		const percent = Math.round(100 * used / total);

		return E('div', {
			'class': 'cbi-progressbar',
			'title': _('%s of %s used (%d%%)').format(this.bytes(used), this.bytes(total), percent)
		}, [ E('div', { 'style': `width:${percent}%` }) ]);
	},

	// table(titles, rows, empty): a table of rows under their columns' titles,
	// stacked on a phone; empty is said where there is no row.
	table(titles, rows, empty) {
		return rows.length ? E('div', {}, [ E('table', { 'class': 'table cbi-section-table' }, [
			E('tr', { 'class': 'tr table-titles' }, titles.map((title) => E('th', { 'class': 'th' }, [ title ]))),
			...rows.map((row) => E('tr', { 'class': 'tr cbi-section-table-row' }, row.map((cell, i) =>
				E('td', { 'class': 'td', 'data-title': titles[i] }, [ cell ].flat()))))
		]) ]) : none(empty);
	},

	// line(parts): what a value says in several parts, such as a state and since
	// when, side by side; the line breaks between them. One that is null is left
	// out.
	line(parts) {
		return E('div', { 'class': 'page-line' }, parts);
	},

	// list(items): items one under the other; a dash for none.
	list(items) {
		return items?.length ? E('ul', { 'class': 'page-list' }, items.map((item) => E('li', {}, [ item ].flat()))) : '-';
	},

	// link(url, text): a link to a page outside LuCI, opened in a tab of its
	// own; its address is its text unless one is given.
	link(url, text) {
		return E('a', { 'href': url, 'target': '_blank', 'rel': 'noreferrer' }, [ text ?? url ]);
	},

	// log(lines, title): a tool's last lines in the system log, folded until the
	// reader opens them; nothing when there are none.
	log(lines, title = RECENT) {
		if (!lines?.length)
			return '';

		return E('details', {
			'class': 'page-log',
			'open': opened.has(title) ? '' : null,
			'toggle': (ev) => opened[ev.currentTarget.open ? 'add' : 'delete'](title)
		}, [
			E('summary', {}, [ title ]),
			E('pre', { 'class': 'command-output' }, [ lines.join('\n') ])
		]);
	},

	// field(title, contents, description): a title and what it names, as
	// LuCI's form draws an option: a field of a dialog.
	field(title, contents, description) {
		return E('div', { 'class': 'cbi-value' }, [
			E('label', { 'class': 'cbi-value-title' }, [ title ]),
			E('div', { 'class': 'cbi-value-field' }, [
				...[ contents ].flat(),
				description ? E('div', { 'class': 'cbi-value-description' }, [ description ]) : ''
			])
		]);
	},

	// buttons(buttons): buttons side by side.
	buttons(buttons) {
		return E('div', { 'class': 'page-buttons' }, buttons);
	},

	// done(message): say, for a moment, what an operation did.
	done(message) {
		ui.addTimeLimitedNotification(null, E('p', {}, [ message ]), 5000, 'info');
	},

	// failed(error): say that an operation failed, as its backend's failure is
	// named, with what the command or the call said.
	failed(error) {
		ui.addNotification(null, [
			E('p', {}, [ error.said ?? _('The operation failed.') ]),
			error.message ? E('pre', {}, [ error.message ]) : ''
		], 'danger');
	},

	// button(role, text, handle, disabled): a button of LuCI's role (action,
	// positive, negative, neutral; 'action important' for the page's main one)
	// that shows its spinner while handle() runs, and says so when it fails.
	button(role, text, handle, disabled) {
		return E('button', {
			'class': `cbi-button cbi-button-${role}`,
			'disabled': disabled ? '' : null,
			'click': ui.createHandlerFn(this, () => Promise.resolve(handle()).catch(this.failed))
		}, [ text ]);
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
	// browser writes it; null for none.
	time(at) {
		const ms = typeof at == 'number' ? at * 1000 : Date.parse(at ?? '');

		return ms > 0 ? new Date(ms).toLocaleString() : null;
	},

	// dialog(role, title, body, confirm, run, ready): a modal whose confirming
	// button, of LuCI's role, closes it and runs run(), and says so when it
	// fails; ready(), when given, enables the button while it holds, as the
	// fields change.
	dialog(role, title, body, confirm, run, ready) {
		const go = E('button', {
			'class': `cbi-button cbi-button-${role} important`,
			'disabled': ready && !ready() ? '' : null,
			'click': () => {
				ui.hideModal();

				return Promise.resolve(run()).catch(this.failed);
			}
		}, [ confirm ]);

		ui.showModal([ title ], [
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
		ui.showModal([ title ], [
			...body,
			E('div', { 'class': 'right' }, [ E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Close') ]) ])
		]);
	},

	// settings(build, set): the settings of a page whose state holds them, not
	// UCI, a panel for follow() with its node for the page. The first state
	// that has any makes their form: build(state) is a JSON map whose section
	// settings holds them, or null. Under it stands Save & Apply alone, as
	// nothing is saved apart, reset or applied unchecked: it runs set(get),
	// where get(option) is an option's value. An invalid field is said by the
	// form's own dialog, a failure of set() as a button's.
	settings(build, set) {
		const node = E('div');
		let map = null;

		const save = () => map.save().then(
			() => set((option) => map.data.get('json', 'settings', option)).catch(this.failed), () => {});

		return {
			node,
			update: (state) => {
				if (map)
					return;

				map = build(state);
				map?.render().then((form) => dom.content(node, [
					form,
					E('div', { 'class': 'cbi-page-actions' }, [
						E('button', {
							'class': 'btn cbi-button cbi-button-apply important',
							'click': ui.createHandlerFn(this, save)
						}, [ _('Save & Apply') ])
					])
				]));
			}
		};
	},

	// rebooting(text, read, { running, hosts }): wait for the router to reboot,
	// as an operation has asked it to, and load the page again. The router that
	// answers has rebooted once it no longer knows this page's session, which
	// lives in its memory; an answer that fails or is late says nothing. One of
	// the hosts that answers while this address does not is where the router
	// came back. running(state), of the state read() reads, is whether the
	// operation still goes on, REBOOT_TIMEOUT long unless given: one that ended
	// without a reboot failed, and the page shows again, its log open, which
	// holds what its tool said.
	rebooting(text, read, { running = within(REBOOT_TIMEOUT), hosts = [] } = {}) {
		const { protocol, host: here, pathname } = window.location;
		const ping = (host) => ui.pingDevice(protocol.slice(0, -1), host);
		const again = () => new Promise((resolve) => window.setTimeout(resolve, 1000)).then(ask);

		const moved = () => Promise.any(hosts.filter((host) => host != here).map((host) => ping(host).then(() => host)))
			.then((host) => { window.location = `${protocol}//${host}${pathname}`; }, again);

		const stayed = () => {
			opened.add(RECENT);
			document.querySelectorAll('.page-log').forEach((log) => { log.open = true; });
			ui.hideModal();
			ui.addNotification(null, E('p', {}, [ _('The router did not reboot. Its recent messages say why.') ]), 'danger');
			poll.start();
		};

		const ask = () => read().then(
			(state) => running(state) ? again() : stayed(),
			(error) => error.name == 'SessionError' ? window.location.reload() : ping(here).then(again, moved));

		poll.stop();
		ui.showModal([ _('Rebooting…') ], [ E('p', { 'class': 'spinning' }, [ text ]) ]);

		return again();
	}
});
