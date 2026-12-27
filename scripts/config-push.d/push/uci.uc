// push.uci: a service's uci batches, tried on a copy of the configuration and
// then committed, each with a change directory of the push's own.
'use strict';

import { basename, glob, lsdir, readfile, stat } from 'fs';
import { cursor } from 'uci';
import { NEW, PUSH, files } from 'push.files';
import { fail, failed, output, quoted, run } from 'push.shell';

// Where uci keeps the configuration, and rpcd, a directory for each session, the
// changes that the web interface has yet to apply.
const CONFIG = '/etc/config';
const WEB_CHANGES = '/var/run/rpcd/uci-*';

// What uci reads as off.
const OFF = [ '0', 'no', 'off', 'false', 'disabled' ];

// refusal(name, configuration, changes): run the service's uci batches, in order,
// on a configuration directory, their changes kept in a directory of their own: a
// package's in a file of its name. The first line uci refuses, or null when it took
// them all. uci's status is 0 whatever became of a line, but a line it took prints
// nothing, unless it adds a section without a name.
function refusal(name, configuration, changes) {
	for (let file in files(name)) {
		let batch = `${NEW}/${name}/${file}`;
		let said = output(`uci -c ${quoted(configuration)} -t ${quoted(changes)} batch < ${quoted(batch)}`);

		if (match(readfile(batch), /(^|\n)\s*add\s/))
			return `${file}: uci add makes a section without a name, another at every push:` +
				' name it, with set <package>.<name>=<type>';

		if (!said.ok || length(said.text))
			return `${file}: ${length(said.text) ? said.text : 'uci batch failed'}`;
	}

	return null;
}

// packages(name): determine which UCI packages the service's batches modify by
// dry-running them on a scratch copy of /etc/config so neither /etc/config nor
// /tmp/.uci is touched. Fails naming the first line uci rejects.
function packages(name) {
	let copy = `${PUSH}/uci-check/${name}`;

	if (!run(`rm -rf ${quoted(copy)} && mkdir -p ${quoted(`${copy}/changes`)}` +
		` && cp -a ${CONFIG} ${quoted(`${copy}/config`)}`))
		fail(`${name}: cannot copy ${CONFIG} to check the batches on`);

	let refused = refusal(name, `${copy}/config`, `${copy}/changes`);

	return refused ? fail(refused) : sort(lsdir(`${copy}/changes`) ?? []);
}

// check(name): fail unless uci accepts the service's batches cleanly and none
// of the target packages holds uncommitted CLI or LuCI changes on the router.
function check(name) {
	for (let package in packages(name)) {
		if (length(output(`uci changes ${quoted(package)}`).text))
			fail(`${name}: the router has uncommitted changes to ${package} (uci changes ${package}):` +
				' commit or revert them, then push again');

		for (let changes in glob(`${WEB_CHANGES}/${package}`))
			if (stat(changes)?.size)
				fail(`${name}: the web interface holds uncommitted changes to ${package} (${changes}):` +
					' apply or revert them there, then push again');
	}
}

// commit(name): apply and commit the service's UCI batches using a dedicated
// staging directory so uncommitted changes to unrelated packages remain intact,
// removing the staging directory on both success and failure.
function commit(name) {
	let changes = `${PUSH}/uci-changes`;

	if (!run(`rm -rf ${quoted(changes)} && mkdir -p ${quoted(changes)}`))
		return failed(`${name}: cannot make the push's change directory`);

	let refused = refusal(name, CONFIG, changes);

	for (let package in refused ? [] : sort(lsdir(changes) ?? []))
		if (!run(`uci -t ${quoted(changes)} commit ${quoted(package)}`)) {
			refused = `uci commit ${package} failed`;
			break;
		}

	run(`rm -rf ${quoted(changes)}`);

	return !refused || failed(`${name}: ${refused}`);
}

// sections_on(package): the names of the package's sections that are not switched
// off by an option enabled, as true.
function sections_on(package) {
	let on = {};

	cursor().foreach(package, null, (section) => {
		if (!(section.enabled in OFF))
			on[section['.name']] = true;
	});

	return on;
}

// uci_service(name): a service that is a uci configuration (push.services): its
// batches, committed, and whatever procd reloads for them.
export function uci_service(name) {
	let before = {};

	return {
		check: () => check(name),

		paths: () => map(packages(name), (package) => {
			before[package] = sections_on(package);

			return `${CONFIG}/${package}`;
		}),

		write: () => commit(name),
		reload: () => run('reload_config'),

		off: function() {
			let off = {};

			for (let package, sections in before) {
				let on = sections_on(package);

				if (length(filter(keys(sections), (section) => !(section in on))))
					off[package] = on;
			}

			return off;
		},

		back: () => true
	};
}
