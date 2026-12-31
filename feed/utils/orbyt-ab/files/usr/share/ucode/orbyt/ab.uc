// orbyt.ab: A/B boot-slot state, U-Boot environment access, and monotonic
// health-check/trial-boot timers. Stage-2 sysupgrade runs from a RAM root
// without ucode and has its own in /lib/upgrade/orbyt-ab.sh.
'use strict';

import { popen, readfile } from 'fs';
import { cursor } from 'uci';

// RESULT: JSON file recording this boot's health-check outcome for orbyt-slot
// and orbyt-trial.
export const RESULT = '/var/run/orbyt-healthcheck.json';

// seconds(): elapsed monotonic seconds since kernel boot, unaffected by NTP
// wall-clock adjustments.
export function seconds() {
	return clock(true)[0];
}

// time_setting(section, option, fallback): return a positive numeric duration
// in seconds from /etc/config/orbyt-ab, or fallback when unset/non-positive.
export function time_setting(section, option, fallback) {
	let configured = +(cursor().get('orbyt-ab', section, option) ?? fallback);

	return configured > 0 ? configured : fallback;
}

// slot(): return the active boot slot ('a' or 'b') from /proc/cmdline, or null.
export function slot() {
	let found = match(readfile('/proc/cmdline') ?? '', /(^|\s)orbyt\.slot=(a|b)(\s|$)/);

	return found ? found[2] : null;
}

// environment(cmdline): parse U-Boot environment ranges from orbyt.env=<size>@<offset>,...
// on the kernel command line as [ { size, offset }, ... ], or null if absent/malformed.
export function environment(cmdline) {
	let found = match(cmdline ?? readfile('/proc/cmdline') ?? '', /(^|\s)orbyt\.env=(\S+)/);
	let copies = [];

	for (let copy in split(found?.[2] ?? '', ',')) {
		let place = match(copy, /^(0x[0-9A-Fa-f]+)@(0x[0-9A-Fa-f]+)$/);

		if (!place)
			return null;

		push(copies, { size: place[1], offset: place[2] });
	}

	return length(copies) ? copies : null;
}

// other(running): return the inactive slot opposite running.
export function other(running) {
	return running == 'a' ? 'b' : 'a';
}

// variables(): read all U-Boot environment variables via fw_printenv as an
// object, returning null when the environment cannot be read.
export function variables() {
	let tool = popen('fw_printenv 2>/dev/null');

	if (!tool)
		return null;

	let text = tool.read('all') ?? '';

	if (tool.close() != 0)
		return null;

	let found = {};

	for (let line in split(text, '\n')) {
		let equals = index(line, '=');

		if (equals > 0)
			found[substr(line, 0, equals)] = substr(line, equals + 1);
	}

	return found;
}

// condition(environment, running): classify the running slot against the U-Boot
// environment as 'confirmed', 'trial', 'fallback' (when U-Boot fell back within
// this power cycle from an unbootable primary slot), or 'unknown'.
export function condition(environment, running) {
	if (!environment || !running)
		return 'unknown';

	// U-Boot boots slot a unless boot_slot is explicitly b (uboot/orbyt-ab.env).
	if (running != (environment.boot_slot == 'b' ? 'b' : 'a'))
		return 'fallback';

	return environment.upgrade_available == '1' ? 'trial' : 'confirmed';
}

// setenv(values): write U-Boot variables atomically via fw_setenv and sync to
// storage, ignoring SIGPIPE so an early fw_setenv exit returns false cleanly.
export function setenv(values) {
	for (let name in values)
		if (index(`${name}`, '\n') >= 0 || index(`${values[name]}`, '\n') >= 0)
			return false;

	let previous = signal('SIGPIPE');

	signal('SIGPIPE', 'ignore');

	let tool = popen('fw_setenv -s - && sync', 'w');

	if (!tool) {
		signal('SIGPIPE', previous);

		return false;
	}

	for (let name in values)
		tool.write(`${name} ${values[name]}\n`);

	let written = tool.close() == 0;

	signal('SIGPIPE', previous);

	return written;
}
