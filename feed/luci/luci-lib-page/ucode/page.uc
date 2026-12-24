// luci.page: what the rpcd backends of Orbyt's pages share (shared-parts
// D3): the operations served beside rpcd, commands run at once or detached,
// their output, their processes and their lines in the system log, and an
// operation's answer. An answer is an object: { ok: true }, or { error } with
// the failure's name and, where a command said something, its output, which
// the page's module page shows. rpcd ends a call after 30 seconds, so what
// may take that long runs detached, and the page follows it through the state
// it reads.
'use strict';

import { fdopen, glob, mkstemp, popen, readfile, readlink } from 'fs';
import { connect } from 'ubus';
import { process } from 'uloop';

// The system log's lines a page shows of a tool, unless it needs more.
export const LOG_LINES = 5;

// ubus' status for a call that failed, UBUS_STATUS_UNKNOWN_ERROR.
const FAILED = 9;

// What a script's command line starts with before the script itself.
const INTERPRETERS = [ '/bin/sh', '/etc/rc.common', '/usr/bin/ucode' ];

// The calls that run, each by its operation and arguments: the requests its
// answer goes to.
const calls = {};

// printed(command): a command line's exit status and what it prints.
function printed(command) {
	let pipe = popen(command);
	let output = pipe?.read('all') ?? '';

	return { status: pipe?.close() ?? -1, output: trim(output) };
}

// quoted(word): a word for the shell, in single quotes.
export function quoted(word) {
	return `'${replace(word, "'", "'\\''")}'`;
}

// run(command): a command line's exit status and its output, both streams.
export function run(command) {
	return printed(`${command} 2>&1`);
}

// output(command): what a command prints on its standard output alone, its
// diagnostics left out: the JSON a tool prints, which a warning would break.
export function output(command) {
	return printed(`${command} 2>/dev/null`).output;
}

// parsed(text): a JSON value, or null for text that is none.
export function parsed(text) {
	try {
		return json(text);
	}
	catch (e) {
		return null;
	}
}

// answered(found, failure): an operation's answer to a command it ran: ok when
// the command succeeded, otherwise the failure, with what the command said.
export function answered(found, failure) {
	return found.status == 0 ? { ok: true } : { error: failure, output: found.output };
}

// detached(command, tag): an operation's answer to a command it started and
// does not wait for: the command outlives the call, without input, its output
// in the system log under the tag.
export function detached(command, tag) {
	system(`( ${command} ) </dev/null 2>&1 | logger -t ${tag} >/dev/null 2>&1 &`);

	return { ok: true };
}

// guarded(refused, operation): the operation, called only while
// refused(request) is null; otherwise that failure is its answer.
export function guarded(refused, operation) {
	return { ...operation, call: (request) => refused(request) ?? operation.call(request) };
}

// leave_rpcd(): close what a process forked from rpcd has of its sockets. The
// connection to ubus, kept open, would hold the names of rpcd's objects while
// rpcd restarts, and the new one could not serve them.
function leave_rpcd() {
	for (let path in glob('/proc/self/fd/*'))
		if (match(readlink(path), /^socket:/))
			fdopen(+match(path, /[0-9]+$/)[0], 'r').close();
}

// answer(request, said): send a call's answer, or that the call failed, to a
// request that rpcd has not ended in the meantime.
function answer(request, said) {
	try {
		said ? request.reply(said) : request.error(FAILED);
	}
	catch (e) {
		// rpcd ended it: nobody waits for the answer.
	}
}

// beside(name, operation): the operation, each call of it run in a process of
// its own. A request for what runs already, the operation with the same
// arguments, takes the answer of that call: however often a page asks, a
// command that hangs hangs once.
function beside(name, operation) {
	return { ...operation, call: function(request) {
		let key = `${name} ${request.args}`;

		if (!calls[key]) {
			let said = mkstemp() ?? die('no file for the answer');
			let requests = [];

			process(() => {
				leave_rpcd();
				said.write(sprintf('%J', operation.call(request)));
				said.close();
				exit(0);
			}, null, null, () => {
				delete calls[key];
				said.seek(0);

				let found = parsed(said.read('all'));

				said.close();
				map(requests, (request) => answer(request, found));
			}) ?? die('no process for the call');

			calls[key] = requests;
		}

		push(calls[key], request);

		return request.defer();
	} };
}

// served(operations): the operations as a backend hands them to rpcd. rpcd
// serves one call at a time, and the web server waits for it: each call runs
// in a process beside rpcd, so that no command keeps another page waiting.
export function served(operations) {
	let found = {};

	for (let name, operation in operations)
		found[name] = beside(name, operation);

	return found;
}

// processes(program, ...words): the IDs of the processes that run the program,
// a binary, a script or a service's init script, which runs under its name in
// rc.d as the router boots, by its file name, with one of the words among its
// arguments when any is given.
export function processes(program, ...words) {
	let found = [];

	for (let path in glob('/proc/[0-9]*/cmdline')) {
		let command = split(rtrim(readfile(path) ?? '', '\0'), '\0');

		while (command[0] in INTERPRETERS)
			shift(command);

		let named = replace(shift(command) ?? '', /^.*\/(rc\.d\/[SK][0-9]+)?/, '') == program;

		if (named && (!length(words) || length(filter(command, (word) => word in words))))
			push(found, split(path, '/')[2]);
	}

	return found;
}

// running(service): whether procd runs an instance of the service.
export function running(service) {
	let connection = connect();
	let found = connection?.call('service', 'list', { name: service })?.[service];

	connection?.disconnect();

	return length(filter(values(found?.instances ?? {}), (instance) => instance.running)) > 0;
}

// logged(count, ...tags): the system log's last lines, count of them at most,
// that the tools wrote, by their tags; blank ones left out. logread picks them
// out of logd's buffer in memory (1 MiB, 90-orbyt-defaults), in its own
// pattern's grammar, POSIX's basic one: a line the buffer has rolled past is
// not among them.
export function logged(count, ...tags) {
	let mine = `^\\(${join('\\|', tags)}\\)\\(\\[[0-9]*\\]\\)\\{0,1\\}: .*[^[:space:]]`;
	let lines = filter(split(run(`logread -e ${quoted(mine)}`).output, '\n'), length);

	return slice(lines, -count);
}
