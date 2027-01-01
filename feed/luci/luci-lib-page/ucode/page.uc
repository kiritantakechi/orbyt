// luci.page: shared helpers for Orbyt's rpcd backends: non-blocking worker
// execution beside rpcd, synchronous and detached command execution, process
// and syslog inspection, and uniform operation replies. Every mutating
// operation replies with { ok: true } or { error, output }, which the client
// page module surfaces. Commands that may outlive rpcd's 30-second call
// timeout run detached and log to syslog while the view polls status.
'use strict';

import { fdopen, glob, mkstemp, popen, readfile, readlink } from 'fs';
import { connect } from 'ubus';
import { process } from 'uloop';

// Default number of recent syslog lines a page displays for a tool.
export const LOG_LINES = 5;

// ubus status code for an internal failure (UBUS_STATUS_UNKNOWN_ERROR).
const FAILED = 9;

// Leading interpreter argv entries before a script path in /proc/*/cmdline.
const INTERPRETERS = [ '/bin/sh', '/etc/rc.common', '/usr/bin/ucode' ];

// Active worker calls keyed by operation name and canonicalized arguments.
const calls = {};

// printed(command): run a shell command and return its exit status and trimmed output.
function printed(command) {
	let pipe = popen(command);
	let output = pipe?.read('all') ?? '';

	return { status: pipe?.close() ?? -1, output: trim(output) };
}

// quoted(word): single-quote word for safe shell interpolation.
export function quoted(word) {
	return `'${replace(`${word ?? ''}`, "'", "'\\''")}'`;
}

// run(command): run command and capture combined stdout and stderr.
export function run(command) {
	return printed(`${command} 2>&1`);
}

// output(command): run command and capture stdout alone, discarding stderr so
// diagnostic messages cannot corrupt structured JSON output.
export function output(command) {
	return printed(`${command} 2>/dev/null`).output;
}

// parsed(text): parse JSON text, returning null when empty or malformed.
export function parsed(text) {
	if (type(text) != 'string' || !length(trim(text)))
		return null;

	try {
		return json(text);
	}
	catch (e) {
		return null;
	}
}

// answered(found, failure): convert a command result into an operation reply.
export function answered(found, failure) {
	return found.status == 0 ? { ok: true } : { error: failure, output: found.output };
}

// detached(command, tag): start command in the background with stdin closed and
// combined output piped to syslog under tag, then reply immediately.
export function detached(command, tag) {
	system(`( ${command} ) </dev/null 2>&1 | logger -t ${quoted(tag)} >/dev/null 2>&1 &`);

	return { ok: true };
}

// guarded(refused, operation): wrap operation so refused(request) short-circuits
// when non-null before operation.call(request) runs.
export function guarded(refused, operation) {
	return { ...operation, call: (request) => refused(request) ?? operation.call(request) };
}

// leave_rpcd(): close inherited socket descriptors in a forked worker so a
// long-running child cannot hold rpcd's ubus connection across rpcd restarts.
function leave_rpcd() {
	let sockets = [];

	for (let path in glob('/proc/self/fd/*') ?? []) {
		let fd = match(path, /\/([0-9]+)$/)?.[1];

		if (fd != null && match(readlink(path) ?? '', /^socket:/))
			push(sockets, +fd);
	}

	for (let fd in sockets)
		fdopen(fd, 'r')?.close();
}

// answer(request, said): deliver a worker's JSON object reply, or report an
// internal ubus error when the worker failed.
function answer(request, said) {
	try {
		type(said) == 'object' ? request.reply(said) : request.error(FAILED);
	}
	catch (e) {
		// rpcd already terminated the request before the worker finished.
	}
}

// canonical(value): serialize value as JSON with object keys sorted so equal
// argument sets share one deduplication key regardless of wire key order.
function canonical(value) {
	if (type(value) == 'array')
		return `[${join(',', map(value, canonical))}]`;

	if (type(value) == 'object')
		return `{${join(',', map(sort(keys(value)), (key) => `${sprintf('%J', key)}:${canonical(value[key])}`))}}`;

	return sprintf('%J', value);
}

// beside(name, operation): run each distinct call in a child process beside
// rpcd, coalescing concurrent requests for the same operation and arguments.
function beside(name, operation) {
	return { ...operation, call: function(request) {
		let key = `${name} ${canonical(request.args ?? {})}`;

		if (!calls[key]) {
			let said = mkstemp();

			if (!said) {
				answer(request, null);

				return 0;
			}

			let requests = [];
			let spawned = process(() => {
				leave_rpcd();
				try {
					said.write(sprintf('%J', operation.call(request)));
				}
				catch (e) {
					// Leave the scratch file empty so the parent reports FAILED.
				}
				said.close();
				exit(0);
			}, null, null, () => {
				delete calls[key];
				said.seek(0);

				let found = parsed(said.read('all'));

				said.close();
				map(requests, (pending) => answer(pending, found));
			});

			if (!spawned) {
				said.close();
				answer(request, null);

				return 0;
			}

			calls[key] = requests;
		}

		push(calls[key], request);

		return request.defer();
	} };
}

// served(operations): wrap every backend operation to run asynchronously in a
// worker process so slow commands never block rpcd's main event loop.
export function served(operations) {
	let found = {};

	for (let name, operation in operations)
		found[name] = beside(name, operation);

	return found;
}

// processes(program, ...words): return PIDs of processes running program (a
// binary, script, or rc.d init symlink), optionally filtered to those passing
// at least one of words in argv.
export function processes(program, ...words) {
	let found = [];

	for (let path in glob('/proc/[0-9]*/cmdline') ?? []) {
		let command = split(rtrim(readfile(path) ?? '', '\0'), '\0');

		while (command[0] in INTERPRETERS)
			shift(command);

		let named = replace(shift(command) ?? '', /^.*\/(rc\.d\/[SK][0-9]+)?/, '') == program;

		if (named && (!length(words) || length(filter(command, (word) => word in words))))
			push(found, split(path, '/')[2]);
	}

	return found;
}

// called(object, method, args): make one ubus call and return its reply, or null
// when it fails.
export function called(object, method, args) {
	let connection = connect();
	let reply = connection?.call(object, method, args);

	connection?.disconnect();

	return reply;
}

// running(service): return whether procd reports at least one running instance of service.
export function running(service) {
	let found = called('service', 'list', { name: service })?.[service];

	return length(filter(values(found?.instances ?? {}), (instance) => instance.running)) > 0;
}

// bre_literal(text): escape POSIX BRE metacharacters so text matches literally in logread -e.
function bre_literal(text) {
	return replace(`${text ?? ''}`, /[.\\*[^$]/g, (ch) => `\\${ch}`);
}

// logged(count, ...tags): return up to the last count non-blank syslog lines
// emitted under any of tags from logd's ring buffer.
export function logged(count, ...tags) {
	if (count <= 0 || !length(tags))
		return [];

	let mine = `^\\(${join('\\|', map(tags, bre_literal))}\\)\\(\\[[0-9]*\\]\\)\\{0,1\\}: .*[^[:space:]]`;
	let lines = filter(split(run(`logread -e ${quoted(mine)}`).output, '\n'), length);

	return slice(lines, -count);
}
