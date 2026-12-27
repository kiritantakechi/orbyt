// push.shell: commands and calls on the router, what the push says, and the wait
// for what they bring. All of it goes to standard error, the push's log.
'use strict';

import { popen } from 'fs';
import * as ubus from 'ubus';

// STEP: seconds between two looks at what a wait is for.
export const STEP = 2;

// info(message): say what the push does or found, as the workstation says its own.
export function info(message) {
	warn(`==> ${message}\n`);
}

// failed(message): say what went wrong, and go on; false.
export function failed(message) {
	warn(`config-push: ${message}\n`);
	return false;
}

// fail(message): stop, by an exception: what is half done is put back on its way
// out, and push.uc says why.
export function fail(message) {
	die(message);
}

// reason(e): why an exception stopped something: fail's message, or that of an
// error of the program's own, with its place.
export function reason(e) {
	return e.type == 'Error' ? e.message : `${e.message} ${e.stacktrace?.[0]?.context}`;
}

// quoted(word): word as one argument of a shell command line.
export function quoted(word) {
	return `'${replace(`${word ?? ''}`, "'", "'\\''")}'`;
}

// run(command): run a shell command line, its output on standard error; true when
// it succeeded.
export function run(command) {
	return system(`${command} >&2`) == 0;
}

// output(command): what a shell command line prints, its standard error too, and
// whether it succeeded.
export function output(command) {
	let process = popen(`${command} 2>&1`);
	let text = process?.read('all') ?? '';

	return { text: trim(text), ok: process != null && process.close() == 0 };
}

// ubus_call(object, method, message): the method's answer, over a connection of its
// own; null when ubus or the method does not answer.
export function ubus_call(object, method, message) {
	let connection = ubus.connect();
	let reply = connection?.call(object, method, message);

	connection?.disconnect();

	return reply;
}

// Whether the program was told to end, and has yet to.
let is_told = false;

// end_when_told(): have SIGTERM end what the program does at its next wait, where
// nothing is half written.
export function end_when_told() {
	signal('SIGTERM', () => {
		is_told = true;
	});
}

// within(seconds, holds): wait until holds() is true, for at most that long; true
// if it came true. Fails, once, when the program was told to end: what then puts
// something back waits as long as it needs.
export function within(seconds, holds) {
	for (let waited = 0; waited <= seconds; waited += STEP) {
		if (is_told) {
			is_told = false;
			fail('told to end');
		}

		if (holds())
			return true;

		sleep(STEP * 1000);
	}

	return false;
}
