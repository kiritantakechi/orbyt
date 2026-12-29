// Device-side runner for config-push, uploaded over SSH alongside each push's
// files so the router never executes a stale version.
// Usage: ucode -L '<directory>/*.uc' push.uc push | follow <push> <seen> | leave <push> | undo
// receive.sh launches `push` in a detached session holding the exclusive push
// lock; it continues independently of the SSH connection and removes uploaded
// inputs on exit (including SIGTERM). The workstation polls status over fresh
// SSH connections:
//  push     validates every service changed since the last push before writing
//           any configuration, waits for the workstation to read the validation
//           result, rolls back any unfinished prior push, then applies each
//           service sequentially (saving previous state, writing new files,
//           reloading, waiting for procd and service checks to settle, and
//           requiring a fresh SSH poll to prove reachability; automatically
//           restores previous state on failure or lost reachability);
//  follow   records <seen>, prints current push state, and streams log output
//           after byte offset <seen>;
//  leave    terminates an active push and removes its runtime directory;
//  undo     restores any service whose push was interrupted by a power loss or
//           reboot before services start at boot.
'use strict';

import { fdopen, lsdir, open, readfile, rename, stat, writefile } from 'fs';
import { daemons, settle, staying, unsteady } from 'push.daemons';
import { PUSH, is_changed, pushed, services } from 'push.files';
import { service_of } from 'push.services';
import { end_when_told, fail, failed, info, quoted, reason, run, within } from 'push.shell';
import { forget, restore, save, unfinished } from 'push.undo';

// Services applied first in order: network connectivity first (bringing up WAN
// interfaces on a fresh router), followed by the proxy (DNS and outbound routing).
const FIRST = [ 'network', 'proxy' ];

// The lock a push holds while it runs, as receive.sh took it, and the descriptor
// it left it on.
const LOCK = '/var/run/orbyt-push.lock';
const LOCK_DESCRIPTOR = 9;

// What a push keeps beside its files: its name, its process and what it says, all
// three receive.sh's, how it stands, and how much of what it said the workstation
// has read. What stays of the directory when it ends is KEPT.
const NAME = `${PUSH}/name`;
const PROCESS = `${PUSH}/process`;
const LOG = `${PUSH}/log`;
const STATE = `${PUSH}/state`;
const SEEN = `${PUSH}/seen`;
const KEPT = [ 'push.uc', 'push', 'name', 'log', 'state', 'seen', 'seen.new' ];

// How a push stands: while it has changed nothing, and while it does. How it ended:
// with nothing changed, with something put back, or with every service pushed.
const CHECKING = 'checking', PUSHING = 'pushing';
const REFUSED = 'refused', FAILED = 'failed', PUSHED = 'pushed';

// Seconds the workstation has to read what the push waits for it to read, and a push
// has to end once it is told to.
const READ_WAIT = 60;
const END_WAIT = 30;

// stand(state): say how the push stands, in one step: it is read at any time.
function stand(state) {
	writefile(`${STATE}.new`, state);
	rename(`${STATE}.new`, STATE);
}

// changed(): the services whose files changed since their last push, in the order
// they are pushed: those of FIRST, then the others by name, which reach the internet
// through both.
function changed() {
	let names = filter(services(), (name) => is_changed(name) || (info(`${name}: unchanged`), false));

	return [
		...filter(FIRST, (name) => name in names),
		...filter(names, (name) => !(name in FIRST))
	];
}

// is_read(): whether the workstation reads all that the push has said so far, within
// READ_WAIT. It tells with the next connection it opens, so the router can be
// reached as it is now.
function is_read() {
	let said = stat(LOG)?.size ?? 0;

	return within(READ_WAIT, () => int(readfile(SEEN)) >= said);
}

// steady(flapping): the daemons a service is held to: those that run, but for those
// that restart by themselves (flapping).
function steady(flapping) {
	let running = daemons();

	for (let daemon in keys(flapping))
		delete running[daemon];

	return running;
}

// put_back(name, before): the service with what it had before its push, and the
// daemons (before) that ran then.
function put_back(name, before) {
	let service = service_of(name);
	let reload = service.restored ?? service.reload;

	restore(name);

	if (reload() && settle(name, service, before))
		failed(`${name} is back with its previous configuration`);
	else
		failed(`${name} did not come back with its previous configuration either`);
}

// apply(name, flapping): the service's new files in place, or what it had before; true
// if the new ones stay. The push ends here, with the service put back, when nobody
// reads that it came back, and when the push is told to end.
function apply(name, flapping) {
	let service = service_of(name);
	let before = steady(flapping);
	let stays = false, ended = false;

	save(name, service.paths());

	try {
		if ((service.write?.() ?? true) && service.reload() &&
			settle(name, service, staying(before, service.off?.() ?? {}))) {
			info(`${name}: back with its new configuration`);
			stays = is_read() || fail(`${name}: no new connection has reached the router within ${READ_WAIT} s`);
		}
	}
	catch (e) {
		failed(reason(e));
		ended = true;
	}

	if (stays) {
		forget(name);
		pushed(name);
		info(`${name}: pushed`);
		service.finished?.();

		return true;
	}

	put_back(name, before);

	return ended ? fail('the push ends here') : false;
}

// push_services(): the command push.
function push_services() {
	// The lock's descriptor closes in what the push runs, or a daemon that a
	// service starts would hold the lock on.
	let lock = fdopen(LOCK_DESCRIPTOR, 'ae');
	let end = REFUSED;

	end_when_told();
	stand(CHECKING);

	try {
		let names = changed();

		for (let name in names)
			service_of(name).check?.();

		info('the configuration validates');

		if (!is_read())
			fail(`nobody has followed the push for ${READ_WAIT} s`);

		end = FAILED;
		stand(PUSHING);

		let left = unfinished();
		let flapping = length(names) || length(left) ? unsteady() : {};

		for (let name in left) {
			info(`${name}: an earlier push of it was cut short`);
			put_back(name, steady(flapping));
		}

		if (!length(filter(names, (name) => !apply(name, flapping))))
			end = PUSHED;
	}
	catch (e) {
		failed(reason(e));
	}

	for (let entry in lsdir(PUSH))
		if (!(entry in KEPT))
			run(`rm -rf ${quoted(`${PUSH}/${entry}`)}`);

	// Last: whoever reads how it ended finds all it said.
	stand(end);
	lock.close();
}

// follow(seen): the command follow. A push that no longer runs, and has not said how
// it ended, was killed or did not start.
function follow(seen) {
	if (writefile(`${SEEN}.new`, seen) == null || !rename(`${SEEN}.new`, SEEN))
		fail('another push has taken the place of this one');

	let lock = open(LOCK, 'a') ?? fail('another push has taken the place of this one');
	let runs = !lock.lock('sn');

	lock.close();

	let log = readfile(LOG);

	if (log == null || trim(readfile(NAME) ?? '') != ARGV[1])
		fail('another push has taken the place of this one');

	let state = readfile(STATE) ?? CHECKING;
	let said = substr(log, int(seen));

	if (!runs && state in [ CHECKING, PUSHING ]) {
		state = FAILED;
		said += 'config-push: the push has stopped on the router without an end: the service it was at' +
			' is put back when the router restarts, or by the next push\n';
	}

	print(state, '\n', said);
}

// leave(): the command leave.
function leave() {
	let lock = open(LOCK, 'a');

	if (lock != null && !lock.lock('xn')) {
		let pid = trim(readfile(PROCESS) ?? '');

		if (match(pid, /^[0-9]+$/))
			run(`kill ${pid}`);

		within(END_WAIT, () => lock.lock('xn')) || fail('the push has not ended yet');
	}

	lock?.close();
	run(`rm -rf ${quoted(PUSH)}`);
}

// undo(): the command undo.
function undo() {
	for (let name in unfinished())
		if (restore(name))
			info(`${name}: back as before a push that was cut short`);
}

const COMMANDS = { push: push_services, follow, leave, undo };
// Those that the workstation runs, for the push it names.
const FOR_A_PUSH = [ 'follow', 'leave' ];

try {
	if (!(ARGV[0] in COMMANDS))
		fail('usage: push | follow <push> <seen> | leave <push> | undo');

	if (ARGV[0] in FOR_A_PUSH && trim(readfile(NAME)) != ARGV[1])
		fail('another push has taken the place of this one');

	COMMANDS[ARGV[0]](ARGV[2]);
}
catch (e) {
	failed(reason(e));
	exit(1);
}
