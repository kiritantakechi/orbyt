'use strict';
'require view';
'require rpc';
'require ui';

// System → Terminal: browser shell backed by orbyt-terminal over uhttpd's
// authenticated ubus endpoint and server-sent event subscriptions, rendered
// with xterm.js without opening an extra network port or separate login.

// Root ubus object of orbyt-terminal; per-session objects live at orbyt.terminal.<id>.
const OBJECT = 'orbyt.terminal';

// Output byte interval between flow-control acknowledgements (daemon window is 256 KiB).
const ACK_EVERY = 64 * 1024;

// Maximum payload bytes per input RPC call (daemon limit is 64 KiB).
const INPUT_MAX = 8 * 1024;

// Minimum terminal height in rows regardless of viewport height.
const MIN_ROWS = 10;

// System monospace font stack avoiding fallback to Courier where possible.
const FONT = 'ui-monospace, "SF Mono", Menlo, Consolas, monospace';

// xterm.js core and fit addon ES module paths under LuCI resources.
const EMULATOR = 'xterm/xterm.js';
const FIT = 'xterm/addon-fit.js';

const callOpen = rpc.declare({ object: OBJECT, method: 'open', params: [ 'rows', 'cols' ], expect: { id: '' } });
const callInput = rpc.declare({ object: OBJECT, method: 'input', params: [ 'id', 'data' ] });
const callResize = rpc.declare({ object: OBJECT, method: 'resize', params: [ 'id', 'rows', 'cols' ] });
const callAck = rpc.declare({ object: OBJECT, method: 'ack', params: [ 'id', 'end' ] });

// bytes(text): decode base64 text into a Uint8Array.
function bytes(text) {
	return Uint8Array.from(window.atob(text), (c) => c.charCodeAt(0));
}

// utf8(text): encode text as a binary byte string suitable for btoa().
function utf8(text) {
	return Array.from(new window.TextEncoder().encode(text), (byte) => String.fromCharCode(byte)).join('');
}

// events(response, handle): parse an SSE stream, delivering each complete
// event's type and JSON payload to handle(name, data) until EOF.
async function events(response, handle) {
	const reader = response.body.pipeThrough(new window.TextDecoderStream()).getReader();
	let buffered = '';

	for (;;) {
		const { value, done } = await reader.read();

		if (done)
			return;

		buffered = (buffered + value).replace(/\r\n/g, '\n');

		for (let end = buffered.indexOf('\n\n'); end >= 0; end = buffered.indexOf('\n\n')) {
			let event = '';
			const data = [];

			for (const line of buffered.slice(0, end).split('\n')) {
				const colon = line.indexOf(':');

				if (colon <= 0)
					continue;

				const field = line.slice(0, colon);
				const rest = line.slice(colon + 1).replace(/^ /, '');

				if (field == 'event')
					event = rest;
				else if (field == 'data')
					data.push(rest);
			}

			buffered = buffered.slice(end + 2);

			if (event && data.length)
				handle(event, JSON.parse(data.join('\n')));
		}
	}
}

return view.extend({
	load() {
		return Promise.all([ import(L.resource(EMULATOR)), import(L.resource(FIT)) ]);
	},

	render([ emulator, fit ]) {
		this.screen = E('div');
		this.state = E('div', { 'class': 'cbi-section-descr' });
		this.terminal = new emulator.Terminal({
			cursorBlink: true,
			fontFamily: FONT,
			scrollback: 5000
		});
		this.fitter = new fit.FitAddon();
		this.terminal.loadAddon(this.fitter);
		this.terminal.onData((text) => this.type(utf8(text)));
		this.terminal.onBinary((data) => this.type(data));
		this.terminal.onResize(() => this.resize());

		window.requestAnimationFrame(() => {
			this.terminal.open(this.screen);
			this.size();
			if (this.screen.parentNode)
				new window.ResizeObserver(() => this.size()).observe(this.screen.parentNode);
			window.addEventListener('resize', () => this.size());
			window.addEventListener('pagehide', () => this.leave());
			this.start();
		});

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, [ _('Terminal') ]),
			E('div', { 'class': 'cbi-map-descr' }, [
				_('The router\'s shell, as root, opened with this page\'s login. The shell ends when it exits, or shortly after the page is closed.')
			]),
			E('div', { 'class': 'cbi-section' }, [ this.state, this.screen ])
		]);
	},

	// size(): fit terminal columns to container width and rows to remaining viewport height.
	size() {
		const proposed = this.fitter.proposeDimensions();

		if (!proposed || !this.terminal.rows)
			return;

		const box = this.screen.getBoundingClientRect();
		const cell = box.height / this.terminal.rows;
		const rows = cell > 0 ? Math.max(MIN_ROWS, Math.floor((window.innerHeight - box.top) / cell) - 1) : this.terminal.rows;

		if (proposed.cols != this.terminal.cols || rows != this.terminal.rows)
			this.terminal.resize(proposed.cols, rows);
	},

	// start(): open a fresh PTY session matching the terminal grid and stream its output.
	async start() {
		this.say('');
		this.terminal.reset();
		this.id = null;
		this.typed = '';
		this.sending = false;
		this.acked = 0;

		try {
			this.id = await callOpen(this.terminal.rows, this.terminal.cols);
		}
		catch (e) {
			return this.stopped(_('The terminal could not be opened: %s').format(e?.message ?? String(e)));
		}

		if (!this.id)
			return this.stopped(_('The terminal could not be opened: the router runs as many terminals as it allows, or none.'));

		this.terminal.focus();
		this.follow();
	},

	// follow(): subscribe to the terminal's SSE stream until exit or disconnect.
	async follow() {
		const id = this.id;
		let exited = false;

		// The grid may have changed while no session could be told.
		this.resize();

		try {
			const response = await window.fetch(`${L.env.ubuspath}subscribe/${OBJECT}.${id}`, {
				headers: { 'Authorization': `Bearer ${rpc.getSessionID()}` },
				cache: 'no-store'
			});

			// uhttpd answers refused or expired subscriptions with a JSON body rather than an event stream.
			if (!response.ok || !(response.headers.get('Content-Type') ?? '').startsWith('text/event-stream'))
				exited = true;
			else
				await events(response, (name, data) => {
					if (name == 'output')
						this.draw(bytes(data.data), data.end);
					else if (name == 'ping')
						this.terminal.write('', () => this.acknowledge(data.end));
					else if (name == 'exit')
						exited = true;
				});
		}
		catch {
			// Surface transport drops below as a resumable disconnect.
		}

		if (id != this.id)
			return;

		if (exited) {
			this.id = null;
			this.stopped(_('The terminal has ended.'));
		}
		else {
			this.stopped(_('The connection to the terminal was lost.'), true);
		}
	},

	// resume(): reconnect to the existing PTY session after a transient stream drop.
	resume() {
		this.say('');
		this.terminal.focus();
		this.follow();
	},

	// resize(): tell the session the terminal grid's size.
	resize() {
		if (this.id)
			callResize(this.id, this.terminal.rows, this.terminal.cols).catch(() => {});
	},

	// draw(output, end): write PTY bytes into xterm.js and advance the flow-control window.
	draw(output, end) {
		this.terminal.write(output, () => {
			if (end - this.acked >= ACK_EVERY)
				this.acknowledge(end);
		});
	},

	// acknowledge(end): notify the daemon that output through byte offset end has been rendered.
	acknowledge(end) {
		if (!this.id)
			return;

		this.acked = end;
		callAck(this.id, end).catch(() => {});
	},

	// type(data): enqueue outgoing input bytes for serialized transmission.
	type(data) {
		if (!this.id)
			return;

		this.typed += data;

		if (!this.sending)
			this.send();
	},

	// send(): transmit queued input chunks sequentially for the active session.
	send() {
		const id = this.id;

		if (!id) {
			this.typed = '';
			this.sending = false;

			return;
		}

		const part = this.typed.slice(0, INPUT_MAX);

		this.typed = this.typed.slice(INPUT_MAX);
		this.sending = part != '';

		if (this.sending)
			callInput(id, window.btoa(part)).catch(() => {}).finally(() => {
				if (this.id == id)
					this.send();
			});
	},

	// stopped(message, resumable): show session termination status with reconnect or reopen action.
	stopped(message, resumable) {
		this.say(message, E('button', {
			'type': 'button',
			'class': 'cbi-button cbi-button-action',
			'click': ui.createHandlerFn(this, () => resumable ? this.resume() : this.start())
		}, [ resumable ? _('Connect again') : _('Open a new terminal') ]));
	},

	// say(message, button): update the status banner above the terminal viewport.
	say(message, button) {
		this.state.replaceChildren(...(message ? [ E('p', {}, [ message, ' ', button ?? '' ]) ] : []));
	},

	// leave(): send a best-effort close RPC beacon on page unload.
	leave() {
		if (this.id)
			window.navigator.sendBeacon(L.env.ubuspath, JSON.stringify({
				jsonrpc: '2.0',
				id: 0,
				method: 'call',
				params: [ rpc.getSessionID(), OBJECT, 'close', { id: this.id } ]
			}));
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
