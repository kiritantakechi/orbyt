// push.undo: what a service had before a push changes it, on the router's disk
// until the push of the service is over (failure-paths D11). A push that ends
// without putting it back, as the power goes or the router restarts, is undone from
// there: as the router boots, before its services start, or else by the next push.
'use strict';

import { chmod, dirname, lsdir, lstat, readfile, writefile } from 'fs';
import { PUSH, put } from 'push.files';
import { fail, failed, quoted, run } from 'push.shell';

// UNDO: for root alone, the push's program, and a directory for each service whose
// push is not over: a copy of what each of its paths held, and RECORD, which names
// the paths. A service without a record has nothing to put back.
const UNDO = '/etc/orbyt-push';
const SAVED = `${UNDO}/saved`;
const RECORD = 'record';
// What runs the program's command undo as the router boots.
const HOOK = '/etc/rc.d/S01orbyt-push';

// unfinished(): the services whose push is not over.
export function unfinished() {
	return sort(filter(lsdir(SAVED) ?? [], (name) => lstat(`${SAVED}/${name}/${RECORD}`)));
}

// forget(name): the service's push is over: what it has now is on the disk, and
// then its record gone.
export function forget(name) {
	let saved = `${SAVED}/${name}`;

	run(`sync && rm -f ${quoted(`${saved}/${RECORD}`)} && sync && rm -rf ${quoted(saved)}`);

	if (!length(unfinished()))
		run(`rm -rf ${HOOK} ${UNDO}`);
}

// save(name, paths): keep what each path holds, and that there is nothing where
// there is nothing. All of it is on the disk before the service changes.
export function save(name, paths) {
	let directory = `${SAVED}/${name}`;
	let record = map(paths, (path, i) => ({ path, copy: lstat(path) ? `${directory}/${i}` : null }));
	let is_saved = run(`mkdir -p -m 700 ${UNDO} && cp -R ${PUSH}/push.uc ${PUSH}/push ${UNDO}/` +
		` && rm -rf ${quoted(directory)} && mkdir -p ${quoted(directory)}`);

	for (let each in record)
		is_saved = is_saved && (!each.copy || run(`cp -a ${quoted(each.path)} ${quoted(each.copy)}`));

	is_saved = is_saved &&
		put(HOOK, (made) => writefile(made, `#!/bin/sh\nexec ucode -L '${UNDO}/*.uc' ${UNDO}/push.uc undo\n`) &&
			chmod(made, 0700)) &&
		put(`${directory}/${RECORD}`, (made) => writefile(made, sprintf('%J', record))) &&
		run('sync');

	if (!is_saved) {
		forget(name);
		fail(`${name}: cannot save what it has`);
	}
}

// restore(name): every path as its record has it, or gone where there was nothing,
// saying what cannot be put back: the record then stays, for the next try. A path
// whose directory is missing is one of a disk that is not mounted.
export function restore(name) {
	let left = filter(json(readfile(`${SAVED}/${name}/${RECORD}`)), (each) => !(each.copy ?
		put(each.path, (made) => run(`cp -a ${quoted(each.copy)} ${quoted(made)}`)) :
		run(`cd ${quoted(dirname(each.path))} && rm -rf ${quoted(each.path)}`)));

	for (let each in left)
		failed(`${name}: cannot put ${each.path} back`);

	if (length(left))
		return false;

	forget(name);

	return true;
}
