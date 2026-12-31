'use strict';
'require baseclass';
'require dom';
'require form';
'require poll';
'require rpc';
'require ui';

// page: shared view primitives for Orbyt's LuCI apps. A view builds a form map
// of live status panels followed by configuration sections. The leading panel
// summarizes current state with top-level actions; subsequent panels present
// managed resources alongside their item actions. Panels render immediately and
// poll in the background, redrawing only when serialized state changes so text
// selections and active controls remain undisturbed. Failed operations reject
// uniformly and surface actionable notifications. Layout comes from page.css.

// Poll interval in seconds between status refreshes.
const INTERVAL = 5;

// Maximum seconds to wait for the router to reboot after a rebooting action.
const REBOOT_TIMEOUT = 180;

// Theme label class names corresponding to semantic status tones.
const TONES = {
	good: 'success',
	busy: 'notice',
	warn: 'warning',
	bad: 'important'
};

// Default disclosure heading for recent tool syslog lines.
const RECENT = _('Recent messages');

// Duration in milliseconds before transient copy feedback resets.
const COPY_FEEDBACK_MS = 2000;

// Titles of log disclosures currently expanded by the user, preserved across redraws.
const opened = new Set();

// Active snippet tab id per group key, preserved across redraws.
const selectedTab = new Map();

// Pending feedback reset timer per copy button.
const copyTimers = new WeakMap();

// Monotonic counters for associating dialog fields and snippet tabs with targets.
let nextFieldId = 0;
let nextTabId = 0;

// Previous copy status text so consecutive identical outcomes still trigger announcements.
let lastCopyMessage = '';

// within(seconds): return a predicate that holds until seconds have elapsed.
function within(seconds) {
	const end = Date.now() + seconds * 1000;

	return () => Date.now() < end;
}

// errorText(error): extract diagnostic text from an Error or rejection value.
function errorText(error) {
	if (error == null)
		return '';

	return typeof error == 'string' ? error : (error.message ?? String(error));
}

// none(text): render an empty-state placeholder paragraph.
function none(text) {
	return E('p', { 'class': 'page-none' }, [ text ]);
}

// head(classes, tone, text, buttons): render a panel or summary header row with
// trailing action buttons.
function head(classes, tone, text, buttons) {
	return E('div', { 'class': classes, 'data-tone': tone }, [
		E('div', {}, text),
		buttons?.length ? E('div', { 'class': 'page-buttons' }, buttons) : ''
	]);
}

// summary(tone, title, text, buttons): render a status summary banner with an
// indicator tone, headline, supporting sentence, and top-level buttons.
function summary(tone, title, text, buttons) {
	return head('page-head page-summary', tone ?? '', [
		E('h3', {}, [ title ]),
		text ? E('p', {}, [ text ].flat()) : ''
	], buttons);
}

// Live status section inside a form map: map.section(page.Panel, { draw, title,
// description, buttons }). Displays a loading indicator (or unread diagnostic)
// until the first reading arrives, then redraws whenever state changes.
const Panel = form.AbstractSection.extend({
	__init__(map, parts) {
		this.super('__init__', [ map, 'panel', parts.title, parts.description ]);
		this.parts = parts;
		this.state = null;
		this.drawn = null;
		this.unreadDetail = null;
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

	redraw() {
		if (this.node)
			dom.content(this.node, this.contents());
	},

	update(state) {
		const read = JSON.stringify(state);

		if (read == this.drawn)
			return;

		this.drawn = read;
		this.unreadDetail = null;
		this.state = state;
		this.redraw();
	},

	// Preserve previously rendered state across transient poll failures; only
	// report an unreadable state before the first successful reading.
	unread(error) {
		if (this.state)
			return;

		const detail = errorText(error);

		if (detail === this.unreadDetail)
			return;

		this.unreadDetail = detail;
		this.waiting = [
			summary('bad', _('The state cannot be read'), _('This page keeps trying.')),
			detail ? E('pre', {}, [ detail ]) : ''
		];
		this.redraw();
	},

	render() {
		this.node = E('div', { 'class': 'cbi-section page-panel' }, this.contents());

		return this.node;
	}
});

// failure(answer, failures): build an Error carrying both the localized failure
// summary and any command output returned by the backend.
function failure(answer, failures) {
	return Object.assign(new Error(answer.output ?? ''), { said: failures?.[answer.error] });
}

// legacyCopy(text): copy text via an offscreen read-only textarea when the
// Async Clipboard API is unavailable over plain HTTP or rejected.
function legacyCopy(text) {
	const previousFocus = document.activeElement;
	const scratch = E('textarea', {
		'class': 'page-copy-scratch',
		'readonly': ''
	});

	scratch.value = text;
	document.body.append(scratch);
	scratch.select();
	try {
		return Boolean(document.execCommand('copy'));
	}
	catch {
		return false;
	}
	finally {
		scratch.remove();
		previousFocus?.focus?.({ preventScroll: true });
	}
}

// writeClipboard(text): write text to the clipboard, falling back to legacyCopy.
function writeClipboard(text) {
	if (!window.navigator.clipboard?.writeText)
		return Promise.resolve(legacyCopy(text));

	return window.navigator.clipboard.writeText(text).then(
		() => true,
		() => legacyCopy(text));
}

// reportCopy(button, tip, ok): display and announce transient copy feedback on
// button and its sibling status region without disabling the control.
function reportCopy(button, tip, ok) {
	window.clearTimeout(copyTimers.get(button));
	button.removeAttribute('data-copied');
	button.removeAttribute('data-failed');
	void button.offsetWidth;

	let message = ok ? _('Copied') : _('Copy failed');

	if (message === lastCopyMessage)
		message += '\u00A0';

	lastCopyMessage = message;
	button.setAttribute(ok ? 'data-copied' : 'data-failed', '');
	tip.textContent = message;

	copyTimers.set(button, window.setTimeout(() => {
		button.removeAttribute('data-copied');
		button.removeAttribute('data-failed');
		tip.textContent = '';
		copyTimers.delete(button);
	}, COPY_FEEDBACK_MS));
}

// copy(getText, label): render a copy action button paired with an external
// polite live-region tip.
function copy(getText, label) {
	const tip = E('span', { 'class': 'page-copy-tip', 'role': 'status' });
	const button = E('button', {
		'type': 'button',
		'class': 'cbi-button cbi-button-action page-copy-button',
		'click': () => {
			const raw = getText?.();
			const text = raw == null ? '' : String(raw);

			if (!text)
				return;

			return writeClipboard(text).then((ok) => reportCopy(button, tip, ok));
		}
	}, [ label ?? _('Copy') ]);

	return E('span', { 'class': 'page-copy' }, [ button, tip ]);
}

// snippets(key, items): render a tabbed code-snippet switcher with roving
// focus, find-in-page panel reveal, and a trailing copy button, preserving the
// active item id per key across status redraws.
function snippets(key, items) {
	if (!items?.length)
		return '';

	const saved = key != null ? selectedTab.get(key) : undefined;
	let active = items.findIndex((item) => item.id === saved);

	if (active < 0) {
		active = 0;
		if (key != null)
			selectedTab.set(key, items[0].id);
	}

	const tabs = [];
	const panels = [];

	const select = (nextIndex, moveFocus) => {
		active = nextIndex;
		if (key != null)
			selectedTab.set(key, items[active].id);

		tabs.forEach((tab, i) => {
			const isSelected = i === active;

			tab.setAttribute('aria-selected', isSelected ? 'true' : 'false');
			tab.setAttribute('tabindex', isSelected ? '0' : '-1');
		});
		panels.forEach((panel, i) => {
			if (i === active) {
				panel.removeAttribute('hidden');
				panel.setAttribute('tabindex', '0');
			}
			else {
				panel.setAttribute('hidden', 'until-found');
				panel.removeAttribute('tabindex');
			}
		});

		if (moveFocus)
			tabs[active].focus();

		tabs[active].scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
	};

	const onKeyDown = (ev) => {
		if (ev.altKey || ev.ctrlKey || ev.metaKey)
			return;

		const current = tabs.indexOf(ev.target);
		const from = current >= 0 ? current : active;
		let next = -1;

		if (ev.key === 'ArrowRight')
			next = (from + 1) % items.length;
		else if (ev.key === 'ArrowLeft')
			next = (from - 1 + items.length) % items.length;
		else if (ev.key === 'Home')
			next = 0;
		else if (ev.key === 'End')
			next = items.length - 1;

		if (next < 0)
			return;

		ev.preventDefault();
		select(next, true);
	};

	items.forEach((item, i) => {
		const isSelected = i === active;
		const tabId = `page-tab-${++nextTabId}`;

		tabs.push(E('button', {
			'type': 'button',
			'id': tabId,
			'class': 'page-tab',
			'role': 'tab',
			'aria-selected': isSelected ? 'true' : 'false',
			'tabindex': isSelected ? '0' : '-1',
			'click': () => select(i, false),
			'focus': () => {
				if (active !== i)
					select(i, false);
			}
		}, [ item.title ?? item.id ]));

		panels.push(E('div', {
			'role': 'tabpanel',
			'aria-labelledby': tabId,
			'tabindex': isSelected ? '0' : null,
			'hidden': isSelected ? null : 'until-found',
			'beforematch': () => select(i, false)
		}, [
			E('pre', { 'class': 'command-output page-code' }, [
				E('code', {}, [ item.code ?? '' ])
			])
		]));
	});

	return E('div', { 'class': 'page-snippets' }, [
		E('div', { 'class': 'page-snippets-head' }, [
			E('div', {
				'class': 'page-tablist',
				'role': 'tablist',
				'keydown': onKeyDown
			}, tabs),
			copy(() => items[active]?.code ?? '')
		]),
		...panels
	]);
}

return baseclass.extend({
	Panel,

	// operations(object, declared, failures): bind rpcd methods on object into
	// Promise-returning functions accepting positional parameters in declared
	// order, rejecting on transport errors, timeouts, or { error } replies.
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

	// follow(read, panels): poll read() immediately and every INTERVAL seconds,
	// updating all panels on success or marking the lead panel unread on error.
	follow(read, panels) {
		poll.add(() => read().then(
			(state) => panels.forEach((panel) => panel.update(state)),
			(error) => panels[0]?.unread?.(error)), INTERVAL);
	},

	// label(tone, text): render a status pill in the theme's semantic tone.
	label(tone, text) {
		return E('span', { 'class': `label ${TONES[tone] ?? ''}` }, [ text ]);
	},

	summary,

	// facts(facts): render [ name, value, wide ] pairs in a responsive definition
	// list, omitting entries whose value is null or undefined.
	facts(facts) {
		const known = facts.filter(([ , value ]) => value != null);

		return known.length ? E('dl', { 'class': 'page-facts' }, known.map(([ name, value, wide ]) =>
			E('div', { 'class': wide ? 'wide' : null }, [ E('dt', {}, [ name ]), E('dd', {}, [ value ].flat()) ]))) : '';
	},

	// cards(cards, empty): render resource cards side by side, or empty when none exist.
	cards(cards, empty) {
		return cards.length ? E('div', { 'class': 'page-cards' }, cards.map(({ title, label, tone, contents, buttons }) =>
			E('div', { 'class': 'page-card', 'data-tone': tone }, [
				E('div', { 'class': 'page-title' }, [ E('strong', {}, [ title ]), label ?? '' ]),
				...[ contents ?? [] ].flat(),
				buttons?.length ? this.buttons(buttons) : ''
			]))) : none(empty);
	},

	// meter(used, total): render a clamped usage progress bar, guarding against
	// zero, negative, or non-finite capacities.
	meter(used, total) {
		const safeUsed = Number.isFinite(used) && used > 0 ? used : 0;
		const safeTotal = Number.isFinite(total) && total > 0 ? total : 0;
		const percent = safeTotal > 0 ? Math.min(100, Math.max(0, Math.round(100 * safeUsed / safeTotal))) : 0;

		return E('div', {
			'class': 'cbi-progressbar',
			'title': _('%s of %s used (%d%%)').format(this.bytes(safeUsed), this.bytes(safeTotal), percent)
		}, [ E('div', { 'style': `width:${percent}%` }) ]);
	},

	// table(titles, rows, empty): render a responsive data table stacked on narrow
	// viewports, or empty when rows is empty.
	table(titles, rows, empty) {
		return rows.length ? E('div', {}, [ E('table', { 'class': 'table cbi-section-table' }, [
			E('tr', { 'class': 'tr table-titles' }, titles.map((title) => E('th', { 'class': 'th' }, [ title ]))),
			...rows.map((row) => E('tr', { 'class': 'tr cbi-section-table-row' }, row.map((cell, i) =>
				E('td', { 'class': 'td', 'data-title': titles[i] }, [ cell ].flat()))))
		]) ]) : none(empty);
	},

	// line(parts): render related inline items that wrap between items rather than
	// mid-item, filtering out null, undefined, and empty entries.
	line(parts) {
		const shown = (parts ?? []).filter((part) => part != null && part !== '');

		return shown.length ? E('div', { 'class': 'page-line' }, shown) : '';
	},

	// list(items): render a vertical list of items, or a dash when empty.
	list(items) {
		return items?.length ? E('ul', { 'class': 'page-list' }, items.map((item) => E('li', {}, [ item ].flat()))) : '-';
	},

	// link(url, text): render an external link opening in a separate tab.
	link(url, text) {
		return E('a', { 'href': url, 'target': '_blank', 'rel': 'noreferrer' }, [ text ?? url ]);
	},

	copy,

	snippets,

	// log(lines, title): render a collapsible syslog disclosure preserving open state.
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

	// field(title, contents, description): render a labeled dialog form row,
	// programmatically linking the label and description to the primary control.
	field(title, contents, description) {
		const items = [ contents ].flat();
		const control = items.find((item) => item?.nodeType == 1 && /^(INPUT|SELECT|TEXTAREA)$/.test(item.tagName));
		let controlId = null;
		let descrId = null;

		if (control) {
			controlId = control.id || `page-field-${++nextFieldId}`;
			control.id = controlId;
			if (description && !control.hasAttribute('aria-describedby')) {
				descrId = `${controlId}-descr`;
				control.setAttribute('aria-describedby', descrId);
			}
		}

		return E('div', { 'class': 'cbi-value' }, [
			E('label', { 'class': 'cbi-value-title', 'for': controlId }, [ title ]),
			E('div', { 'class': 'cbi-value-field' }, [
				...items,
				description ? E('div', { 'class': 'cbi-value-description', 'id': descrId }, [ description ]) : ''
			])
		]);
	},

	// buttons(buttons): render an inline button group.
	buttons(buttons) {
		return E('div', { 'class': 'page-buttons' }, buttons);
	},

	// done(message): display a transient confirmation notification.
	done(message) {
		ui.addTimeLimitedNotification(null, E('p', {}, [ message ]), 5000, 'info');
	},

	// failed(error): display a persistent error notification with any command output.
	failed(error) {
		const detail = errorText(error);

		ui.addNotification(null, [
			E('p', {}, [ error?.said ?? _('The operation failed.') ]),
			detail ? E('pre', {}, [ detail ]) : ''
		], 'danger');
	},

	// button(role, text, handle, disabled): render a role-toned LuCI button that
	// shows a busy spinner while handle() runs and reports any failure.
	button(role, text, handle, disabled) {
		return E('button', {
			'type': 'button',
			'class': `cbi-button cbi-button-${role}`,
			'disabled': disabled ? '' : null,
			'click': ui.createHandlerFn(this, () => Promise.resolve().then(handle).catch((error) => this.failed(error)))
		}, [ text ]);
	},

	// input(type, placeholder): render an identifier input with browser autofill
	// and text correction disabled.
	input(type, placeholder) {
		return E('input', {
			'type': type,
			'class': 'cbi-input-text',
			'placeholder': placeholder ?? '',
			'autocomplete': 'off',
			'autocorrect': 'off',
			'autocapitalize': 'none',
			'spellcheck': 'false'
		});
	},

	// bytes(n): format a byte count in binary IEC units.
	bytes(n) {
		return n != null ? '%1024.2mB'.format(n) : null;
	},

	// time(at): format Unix epoch seconds or an ISO timestamp in the local locale.
	time(at) {
		const ms = typeof at == 'number' ? at * 1000 : Date.parse(at ?? '');

		return ms > 0 ? new Date(ms).toLocaleString() : null;
	},

	// dialog(role, title, body, confirm, run, ready): open a confirmation modal
	// whose primary action closes the modal, runs run(), and reports failures.
	dialog(role, title, body, confirm, run, ready) {
		const go = E('button', {
			'type': 'button',
			'class': `cbi-button cbi-button-${role} important`,
			'disabled': ready && !ready() ? '' : null,
			'click': () => {
				ui.hideModal();

				return Promise.resolve().then(run).catch((error) => this.failed(error));
			}
		}, [ confirm ]);

		ui.showModal([ title ], [
			...body,
			E('div', { 'class': 'right' }, [
				E('button', { 'type': 'button', 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Cancel') ]), ' ', go
			])
		]);

		if (ready)
			document.querySelectorAll('.modal :is(input, select, textarea)').forEach((control) =>
				[ 'input', 'change' ].forEach((event) =>
					control.addEventListener(event, () => { go.disabled = !ready(); })));
	},

	// ask(title, body, confirm, run, ready): open a destructive-action confirmation modal.
	ask(title, body, confirm, run, ready) {
		this.dialog('negative', title, body, confirm, run, ready);
	},

	// show(title, body): open a read-only informational modal.
	show(title, body) {
		ui.showModal([ title ], [
			...body,
			E('div', { 'class': 'right' }, [
				E('button', { 'type': 'button', 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Close') ])
			])
		]);
	},

	// settings(build, set, key): render a non-UCI settings form driven by polled
	// state, rebuilding only on initial load or when key(state) changes so unsaved
	// edits in the form are not overwritten across routine poll ticks.
	settings(build, set, key = () => '') {
		const node = E('div');
		let map = null;
		let drawnKey = null;

		const save = () => map.save().then(
			() => set((option) => map.data.get('json', 'settings', option)).catch((error) => this.failed(error)), () => {});

		return {
			node,
			update: (state) => {
				const nextKey = key(state);

				if (map && nextKey === drawnKey)
					return;

				const next = build(state);

				if (!next)
					return;

				drawnKey = nextKey;
				map = next;
				map.render().then((form) => dom.content(node, [
					form,
					E('div', { 'class': 'cbi-page-actions' }, [
						E('button', {
							'type': 'button',
							'class': 'btn cbi-button cbi-button-apply important',
							'click': ui.createHandlerFn(this, save)
						}, [ _('Save & Apply') ])
					])
				]));
			}
		};
	},

	// rebooting(text, read, { running, hosts }): display a reboot modal and poll
	// until the current LuCI session disappears (indicating the router rebooted)
	// or one of the fallback hosts responds. If running(state) turns false while
	// the session remains valid, report that the reboot did not occur and expand
	// recent tool logs.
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
			(error) => error?.name == 'SessionError' ? window.location.reload() : ping(here).then(again, moved));

		poll.stop();
		ui.showModal([ _('Rebooting…') ], [ E('p', { 'class': 'spinning' }, [ text ]) ]);

		return again();
	}
});
