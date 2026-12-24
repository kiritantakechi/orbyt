'use strict';
'require view';
'require rpc';
'require ui';

// The router's shell in the web interface (rust-daemons D2): orbyt-terminal
// runs it on a pseudo-terminal, and this page draws it with xterm.js, which
// orbyt-terminal installs among LuCI's resources. Everything goes through
// uhttpd's ubus with the page's own session, which rpcd checks against the
// app's grant: calls for what is typed, the terminal's size and the output
// drawn, and a subscription to the terminal's own object, whose notifications
// uhttpd streams as server-sent events. No port and no login of its own.

// The daemon's object; each terminal's is below it, by the terminal's id.
const OBJECT = 'orbyt.terminal';

// Bytes of output drawn between two acknowledgements: the daemon reads no more
// than 256 KiB past the last one, so a page that stops drawing stops the shell.
const ACK_EVERY = 64 * 1024;

// The most bytes one call of input carries (the daemon takes 64 KiB).
const INPUT_MAX = 8 * 1024;

// The fewest rows the terminal has, however short the window.
const MIN_ROWS = 10;

// The terminal's face: the system's own monospace where the browser knows one,
// before its generic one, which some browsers draw in Courier.
const FONT = 'ui-monospace, "SF Mono", Menlo, Consolas, monospace';

// xterm.js and its addon that sizes the terminal to its element, as ES
// modules; the page's menu entry links the emulator's own css, which draws the
// terminal's cells.
const EMULATOR = 'xterm/xterm.js';
const FIT = 'xterm/addon-fit.js';

const callOpen = rpc.declare({ object: OBJECT, method: 'open', params: [ 'rows', 'cols' ], expect: { id: '' } });
const callInput = rpc.declare({ object: OBJECT, method: 'input', params: [ 'id', 'data' ] });
const callResize = rpc.declare({ object: OBJECT, method: 'resize', params: [ 'id', 'rows', 'cols' ] });
const callAck = rpc.declare({ object: OBJECT, method: 'ack', params: [ 'id', 'end' ] });

// Output and input are bytes, which the calls carry in base64. A string of
// bytes, a character for each, is what atob gives and btoa takes, and what
// xterm.js gives a mouse report as.

// bytes(text): the bytes a base64 text holds.
function bytes(text) {
	return Uint8Array.from(window.atob(text), (c) => c.charCodeAt(0));
}

// utf8(text): text in UTF-8, as a string of bytes.
function utf8(text) {
	return Array.from(new window.TextEncoder().encode(text), (byte) => String.fromCharCode(byte)).join('');
}

// events(response, handle): read a stream of server-sent events, handing each
// one's name and its data, parsed, to handle(name, data), until the stream
// ends.
async function events(response, handle) {
	const reader = response.body.pipeThrough(new window.TextDecoderStream()).getReader();
	let buffered = '';

	for (;;) {
		const { value, done } = await reader.read();

		if (done)
			return;

		buffered += value.replace(/\r\n/g, '\n');

		for (let end = buffered.indexOf('\n\n'); end >= 0; end = buffered.indexOf('\n\n')) {
			const fields = Object.fromEntries(buffered.slice(0, end).split('\n').map((line) => {
				const colon = line.indexOf(':');

				return [ line.slice(0, colon), line.slice(colon + 1).trimStart() ];
			}));

			buffered = buffered.slice(end + 2);

			if (fields.event && fields.data)
				handle(fields.event, JSON.parse(fields.data));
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
		this.terminal.onResize(({ rows, cols }) => this.id && callResize(this.id, rows, cols));

		window.requestAnimationFrame(() => {
			this.terminal.open(this.screen);
			this.size();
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

	// size(): as many columns as the page's width takes, and as many rows as
	// the window has room for below the terminal's top; taken again as either
	// changes.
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

	// start(): open a terminal of the screen's size and follow its output.
	async start() {
		this.say('');
		this.terminal.reset();
		this.id = null;
		this.typed = '';
		this.acked = 0;

		try {
			this.id = await callOpen(this.terminal.rows, this.terminal.cols);
		}
		catch (e) {
			return this.stopped(_('The terminal could not be opened: %s').format(e.message));
		}

		if (!this.id)
			return this.stopped(_('The terminal could not be opened: the router runs as many terminals as it allows, or none.'));

		this.terminal.focus();
		this.follow();
	},

	// follow(): the terminal's output, drawn as it comes, until the terminal
	// ends or the connection is lost.
	async follow() {
		const id = this.id;
		let exited = false;

		try {
			const response = await window.fetch(`${L.env.ubuspath}subscribe/${OBJECT}.${id}`, {
				headers: { 'Authorization': `Bearer ${rpc.getSessionID()}` },
				cache: 'no-store'
			});

			// uhttpd answers a refused or unknown subscription with JSON: the
			// terminal is no more, as one that exited.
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
			// A connection lost is said below, as a stream that ended.
		}

		if (id != this.id)
			return;

		// The exit's status is login's, 0 whatever the shell's was: login
		// waits for the shell as its child.
		if (exited) {
			this.id = null;
			this.stopped(_('The terminal has ended.'));
		}
		else {
			this.stopped(_('The connection to the terminal was lost.'), true);
		}
	},

	// resume(): follow the terminal again after a connection lost, which is
	// no longer said.
	resume() {
		this.say('');
		this.terminal.focus();
		this.follow();
	},

	// draw(output, end): draw a chunk of output, which ends at end in the
	// terminal's output, and acknowledge it once enough is drawn.
	draw(output, end) {
		this.terminal.write(output, () => {
			if (end - this.acked >= ACK_EVERY)
				this.acknowledge(end);
		});
	},

	// acknowledge(end): tell the daemon that the output is drawn up to end.
	// The daemon's ping, which comes once nothing was sent for a while, says
	// where the output is, so neither output lost with a connection nor an
	// acknowledgement lost on the way stalls the shell for good.
	acknowledge(end) {
		this.acked = end;
		callAck(this.id, end).catch(() => {});
	},

	// type(data): send bytes typed, a call at a time, in order.
	type(data) {
		if (!this.id)
			return;

		this.typed += data;

		if (!this.sending)
			this.send();
	},

	// send(): send the next part of what was typed, then the rest.
	send() {
		const part = this.typed.slice(0, INPUT_MAX);

		this.typed = this.typed.slice(INPUT_MAX);
		this.sending = part != '';

		if (this.sending)
			callInput(this.id, window.btoa(part)).finally(() => this.send());
	},

	// stopped(message, resumable): say why the terminal stopped, with a button
	// that starts a new one or, while the terminal may still run, follows it
	// again.
	stopped(message, resumable) {
		this.say(message, E('button', {
			'class': 'cbi-button cbi-button-action',
			'click': ui.createHandlerFn(this, () => resumable ? this.resume() : this.start())
		}, [ resumable ? _('Connect again') : _('Open a new terminal') ]));
	},

	// say(message, button): a line above the terminal; nothing for none.
	say(message, button) {
		this.state.replaceChildren(...(message ? [ E('p', {}, [ message, ' ', button ?? '' ]) ] : []));
	},

	// leave(): close the terminal as the page goes, in a request the browser
	// sends after it; without it, the terminal ends shortly after anyway.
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
