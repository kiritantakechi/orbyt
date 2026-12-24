// The router's half of config-push (r4s-release-pipeline D6, device-modernization
// D3), sent over SSH with every push's files, so the router never runs a stale
// copy.
// Usage: ucode -L '<directory>/*.uc' push.uc push | follow <push> <seen> | leave <push> | undo
// receive.sh starts push apart from the SSH session, and from then on the push is
// the router's own (failure-paths D11): it goes on without the workstation, holds
// the lock that keeps a second push out, and all it was sent goes when it ends, told
// to (SIGTERM) or not. The workstation follows over connections of their own.
//  push     checks the files of every service that changed since its last push,
//           touching no configuration, and waits until the workstation has read
//           that they are right. It first puts back what an earlier push left
//           half done (undo). Then, for one service after the other, it saves what
//           the service has, writes the new files, reloads the service and waits
//           for it to come back; and for the workstation to read that it did, over
//           a connection opened since: the router can be reached with the new
//           configuration. A service that does not come back, or that is not read
//           about, gets back what it had and is reloaded with it. The push goes on
//           after the one and ends at the other;
//  follow   prints how the push stands, a line, and what it has said after the
//           first <seen> bytes, which the workstation has read;
//  leave    ends the push if it still runs, and removes what is left of it: its
//           program and what it said;
//  undo     puts back what a service had whose push was cut short, by a restart of
//           the router: push.undo has the router run it as it boots, before the
//           services start.
// What a service's push changes is saved whole, Tailscale's state and the SMB
// users included, and a service is back once procd has run what the change queued,
// its own check passes and every daemon that ran before runs on, unrestarted for as
// long as a restart may take (device-integrity D8).
'use strict';

import { fdopen, lsdir, open, readfile, rename, stat, writefile } from 'fs';
import { daemons, settle, staying, unsteady } from 'push.daemons';
import { PUSH, is_changed, pushed, services } from 'push.files';
import { service_of } from 'push.services';
import { end_when_told, fail, failed, info, quoted, reason, run, within } from 'push.shell';
import { forget, restore, save, unfinished } from 'push.undo';

// The services pushed first, in this order (first-push D1): the network's, as a new
// router dials only now, and the proxy's, the router's DNS and its route out.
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
const KEPT = [ 'push.uc', 'push', 'name', 'log', 'state' ];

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
	let said = stat(LOG).size;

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
	writefile(SEEN, seen);

	let runs = !open(LOCK, 'a').lock('sn');
	let state = readfile(STATE) ?? CHECKING;
	let said = substr(readfile(LOG), int(seen));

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

	if (!lock.lock('xn')) {
		run(`kill ${trim(readfile(PROCESS))}`);
		within(END_WAIT, () => lock.lock('xn')) || fail('the push has not ended yet');
	}

	run(`rm -rf ${PUSH}`);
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
