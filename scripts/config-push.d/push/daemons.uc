// push.daemons: procd's daemons before a push, and after it until the service
// it pushed is back.
'use strict';

import { STEP, fail, failed, info, ubus_call, within } from 'push.shell';

// Seconds procd has to run what a change queued, and a service then has to come
// back in.
const QUEUE_WAIT = 300;
const WAIT = 60;
// Seconds the daemons are watched for before a push, three times procd's
// default respawn delay.
const WATCH = 15;

// procd_services(): procd's services, with their instances and their triggers.
function procd_services() {
	return ubus_call('service', 'list', { verbose: true }) ?? {};
}

// trigger_commands(): the commands procd's triggers queued that have yet to
// end. procd runs them one at a time, each after its trigger's delay, so a
// change's own can wait behind those of every other change.
function trigger_commands() {
	return ubus_call('service', 'trigger_commands')?.commands ??
		fail('procd does not report its trigger commands');
}

// daemons(): the procd instances that run and are respawned when they end, the
// services' daemons: service/instance to its incarnation, which procd counts up
// whenever it starts an instance.
export function daemons() {
	let found = {};

	for (let service, description in procd_services())
		for (let instance, state in description.instances ?? {})
			if (state.running && (state.respawn ?? state.respawn_policy))
				found[`${service}/${instance}`] = state.incarnation;

	return found;
}

// unsteady(): the daemons that stop, start or restart within WATCH seconds, by
// name. procd starts a daemon that keeps ending again and again, as it does
// cloudflared while the WAN is down; no push made it so, and a push that held a
// service to it would fail and put back a service that came back (first-push D3).
export function unsteady() {
	let last = daemons(), found = {};

	within(WATCH, () => {
		let now = daemons();

		for (let daemon in uniq([ ...keys(last), ...keys(now) ]))
			if ((daemon in last) != (daemon in now) || last[daemon] != now[daemon])
				found[daemon] = true;

		last = now;

		return false;
	});

	if (length(found))
		info(`${join(' ', sort(keys(found)))}: restarting by themselves before the push, so no service's` +
			' push is held to them');

	return found;
}

// staying(before, off): the daemons (before) that have to run on once a push has
// switched something off (push.services, off): all but those whose service acts on
// a change of such a package, unless they are named after one of its sections that
// are still on, as a service that runs an instance for each section names them.
export function staying(before, off) {
	let listed = procd_services();
	let kept = { ...before };

	for (let daemon in keys(before)) {
		let name = split(daemon, '/', 2);
		let triggers = sprintf('%J', listed[name[0]]?.triggers);

		for (let package, on in off)
			if (index(triggers, sprintf('%J', [ 'eq', 'package', package ])) >= 0 && !(name[1] in on))
				delete kept[daemon];
	}

	return kept;
}

// quiet(before): the seconds the daemons (before) may take to show a change
// procd has acted on: the longest one of them takes to stop before it starts
// again, at most twice its term_timeout (a jailed instance's), and a check's time.
function quiet(before) {
	let stop = 0;

	for (let service, description in procd_services())
		for (let instance, state in description.instances ?? {})
			if (`${service}/${instance}` in before)
				stop = max(stop, 2 * (state.term_timeout ?? 0));

	return stop + STEP;
}

// acted(): wait until procd has run every command its triggers queued; true if
// it did within QUEUE_WAIT. A command that hangs would hold up all the others.
function acted() {
	let commands;

	return within(QUEUE_WAIT, () => !length(commands = trigger_commands())) ||
		failed(`procd still has to run: ${join(' ', commands[0].command)}`);
}

// settle(name, service, before): wait until procd has acted on the change, then
// until the service's own check passes, and every daemon that ran before runs
// through one incarnation for quiet() seconds. A restart under way and a failing
// daemon, which procd respawns and which then runs for a moment at a time, break
// the run; the commands other services' triggers bring all the while, on
// interface events for one, do not. True if the service came back within WAIT of
// procd's acting on the change; otherwise says what kept it from counting as
// back.
export function settle(name, service, before) {
	if (!acted())
		return false;

	let needed = quiet(before);
	let held = 0, last = null, holding;

	return within(WAIT + needed, () => {
		let now = daemons();
		let stopped = filter(keys(before), (daemon) => !(daemon in now));
		let restarted = filter(keys(before), (daemon) => last && daemon in now && now[daemon] != last[daemon]);

		holding = [];

		if (!service.back())
			push(holding, 'its own check fails');

		if (length(stopped))
			push(holding, `stopped: ${join(' ', stopped)}`);

		if (length(restarted))
			push(holding, `restarted: ${join(' ', restarted)}`);

		held = last && !length(holding) ? held + STEP : 0;
		last = now;

		return held >= needed;
	}) || failed(`${name}: ${join('; ', holding)}`);
}
