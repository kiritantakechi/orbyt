// push.shell: commands and calls on the router, what they say, and the wait for
// what they bring. The commands report on standard error: standard output is what
// the push reads.
'use strict';

import { popen } from 'fs';
import * as ubus from 'ubus';

// STEP: seconds between two looks at what a wait is for.
export const STEP = 2;

// failed(message): say what went wrong, and go on; false.
export function failed(message) {
	warn(`config-push: ${message}\n`);
	return false;
}

// fail(message): say what went wrong, and stop.
export function fail(message) {
	failed(message);
	exit(1);
}

// quoted(word): word as one argument of a shell command line.
export function quoted(word) {
	return `'${replace(word, "'", "'\\''")}'`;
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
	let text = process.read('all') ?? '';

	return { text: trim(text), ok: process.close() == 0 };
}

// basename(path): the last part of a path.
export function basename(path) {
	return match(path, /[^\/]+$/)[0];
}

// ubus_call(object, method): the method's answer, over a connection of its own;
// null when ubus or the method does not answer.
export function ubus_call(object, method) {
	let connection = ubus.connect();
	let reply = connection?.call(object, method);

	connection?.disconnect();

	return reply;
}

// within(seconds, holds): wait until holds() is true, for at most that long;
// true if it came true.
export function within(seconds, holds) {
	for (let waited = 0; waited <= seconds; waited += STEP) {
		if (holds())
			return true;

		sleep(STEP * 1000);
	}

	return false;
}
