// push.files: the push's own directory on the router, how a file of the router's is
// replaced, and what the router keeps of its pushes.
'use strict';

import { basename, dirname, lsdir, lstat, mkdir, readfile, rename, writefile } from 'fs';
import { fail, failed, output, quoted, run } from 'push.shell';

// PUSH: where config-push.sh puts this program and, in NEW, each service's new
// files; the push's own go beside them.
export const PUSH = '/var/run/orbyt-push';
export const NEW = `${PUSH}/new`;

// What the router keeps of its pushes, for root alone: for each service, the
// checksums of its files as last pushed, a line for each file with its name.
const PUSHED = '/etc/orbyt-config';

// files(name): the names of the service's new files, in the order they are taken.
export function files(name) {
	return sort(lsdir(`${NEW}/${name}`) ?? []);
}

// checksums(name): the checksums of the service's new files, as pushed() keeps them;
// nothing for a service without files.
function checksums(name) {
	let sums = length(files(name)) ?
		output(`cd ${quoted(`${NEW}/${name}`)} && sha256sum ${join(' ', map(files(name), quoted))}`) :
		{ ok: true, text: '' };

	return sums.ok ? sums.text : fail(`${name}: ${sums.text}`);
}

// last(name): the service's checksums as last pushed, nothing if it never was.
function last(name) {
	return readfile(`${PUSHED}/${name}`) ?? '';
}

// services(): the services config-push sent, each a directory of files. One without
// files counts while the last push still had some for it: what it left has to go.
export function services() {
	return sort(filter(lsdir(NEW), (name) => length(files(name)) || length(last(name))));
}

// is_changed(name): whether the service's files are other than those last pushed.
export function is_changed(name) {
	return checksums(name) != last(name);
}

// dropped(name): the names of the files last pushed for the service that it no
// longer has.
export function dropped(name) {
	let had = map(filter(split(last(name), '\n'), length), (line) => replace(line, /^\S+ +/, ''));

	return filter(had, (file) => !(file in files(name)));
}

// pushed(name): keep that the service's files are the last pushed.
export function pushed(name) {
	mkdir(PUSHED, 0700);

	if (writefile(`${PUSHED}/${name}`, checksums(name)) == null)
		failed(`${name}: cannot keep what was pushed, so the next push pushes it again`);
}

// put(path, make): what make(place) makes, in the path's place, in one step: it is
// made beside the path, under a name that no reader of its directory takes, and on
// the disk before it takes the path's. A directory gives its name up first, as
// nothing can take it from it, and has it back when the new one does not come.
// True if the path is the new one.
export function put(path, make) {
	let made = `${dirname(path)}/.${basename(path)}.new`;
	let old = `${dirname(path)}/.${basename(path)}.old`;
	let clear = () => run(`rm -rf ${quoted(made)} ${quoted(old)}`);
	let is_placed = clear() && make(made) && run('sync') &&
		(lstat(path)?.type != 'directory' || run(`mv ${quoted(path)} ${quoted(old)}`)) &&
		rename(made, path);

	if (!is_placed && !lstat(path) && lstat(old))
		run(`mv ${quoted(old)} ${quoted(path)}`);

	clear();

	return is_placed == true;
}
