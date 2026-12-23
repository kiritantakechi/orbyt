// push.uci: a service's uci batches, tried on a copy of the configuration and
// then committed, each with a change directory of the push's own.
'use strict';

import { glob, lsdir } from 'fs';
import { NEW, PUSH } from 'push.files';
import { basename, fail, failed, output, quoted, run } from 'push.shell';

// batches(name): the service's uci batches, in the order they are applied.
function batches(name) {
	return sort(glob(`${NEW}/${name}/*.uci`) ?? []);
}

// dry_run(name): the packages the service's batches change, run in order on a
// copy of /etc/config whose changes uci keeps in a directory of the copy's: uci
// keeps a package's changes in a file of the package's name, and its own change
// directory, /tmp/.uci, gets none (push-isolation D1). Fails naming a batch uci
// refuses.
function dry_run(name) {
	let copy = `${PUSH}/uci-check/${name}`;

	if (!length(batches(name)))
		return [];

	if (!run(`rm -rf ${quoted(copy)} && mkdir -p ${quoted(`${copy}/changes`)}` +
		` && cp -a /etc/config ${quoted(`${copy}/config`)}`))
		fail('cannot copy /etc/config to check the batches on');

	for (let batch in batches(name)) {
		let result = output(`uci -c ${quoted(`${copy}/config`)} -t ${quoted(`${copy}/changes`)}` +
			` batch < ${quoted(batch)}`);

		if (!result.ok || length(result.text))
			fail(`${basename(batch)}: ${length(result.text) ? result.text : 'failed'}`);
	}

	return sort(lsdir(`${copy}/changes`) ?? []);
}

// commit_batches(name): the service's uci batches applied with the push's own
// change directory, and committed package by package: the device's uncommitted
// changes to other packages stay, and it has none to these (validate). False,
// having said why, when uci refuses one; the directory goes either way, and so
// with it every change of a push that failed (push-isolation D3).
function commit_batches(name) {
	let changes = `${PUSH}/uci-changes/${name}`;
	let written = run(`rm -rf ${quoted(changes)} && mkdir -p ${quoted(changes)}`) ||
		failed(`${name}: cannot make the push's change directory`);

	for (let batch in written ? batches(name) : []) {
		if (!run(`uci -t ${quoted(changes)} batch < ${quoted(batch)}`)) {
			written = failed(`${basename(batch)}: uci batch failed`);
			break;
		}
	}

	for (let package in written ? sort(lsdir(changes) ?? []) : []) {
		if (!run(`uci -t ${quoted(changes)} commit ${quoted(package)}`)) {
			written = failed(`${name}: uci commit ${package} failed`);
			break;
		}
	}

	run(`rm -rf ${quoted(changes)}`);

	return written;
}

// check(name): fail, naming why, unless uci takes the service's batches as they
// are, and none of the packages they change has changes of the device's own
// (push-isolation D2).
function check(name) {
	for (let package in dry_run(name))
		if (length(output(`uci changes ${quoted(package)}`).text))
			fail(`${name}: the router has uncommitted changes to ${package} (uci changes ${package}):` +
				' commit or revert them, then push again');
}

// uci_service(name): a service that is a uci configuration (push.services): its
// batches, committed, and whatever procd reloads for them.
export function uci_service(name) {
	return {
		check: () => check(name),
		paths: () => [ '/etc/config' ],
		write: () => commit_batches(name),
		reload: () => run('reload_config'),
		back: () => true
	};
}
