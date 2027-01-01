// tailscale.localapi: client of tailscaled's LocalAPI, the HTTP interface on its
// Unix socket that the tailscale command itself speaks.
'use strict';

import { AF_UNIX, SOCK_STREAM, create } from 'socket';

const SOCKET = '/var/run/tailscale/tailscaled.sock';
const CHUNK = 65536;

// decoded(text): return what an answer's body says, JSON or plain text.
function decoded(text) {
	try {
		return json(text);
	}
	catch (e) {
		return trim(text);
	}
}

// request(method, path, body): send one request, body as JSON, and return
// { ok: true, body } or { ok: false, output }, output saying what is wrong. An
// HTTP/1.0 request is answered unchunked and ends with the connection.
export function request(method, path, body) {
	let connection = create(AF_UNIX, SOCK_STREAM);

	if (!connection?.connect(SOCKET))
		return { ok: false, output: 'tailscaled does not listen' };

	let content = body == null ? '' : sprintf('%J', body);

	connection.send(join('\r\n', [
		`${method} /localapi/v0/${path} HTTP/1.0`,
		`Content-Length: ${length(content)}`,
		'',
		content
	]));

	let answer = '';

	for (let data = connection.recv(CHUNK); length(data); data = connection.recv(CHUNK))
		answer += data;

	connection.close();

	let parts = split(answer, '\r\n\r\n', 2);
	let said = decoded(parts[1] ?? '');

	return match(parts[0], /^HTTP\/1\.[01] 2/)
		? { ok: true, body: said }
		: { ok: false, output: said?.Error ?? said?.error ?? said };
}
