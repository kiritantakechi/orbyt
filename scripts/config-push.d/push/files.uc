// push.files: the push's own directory on the router, and what a service has,
// kept there while its new files are tried.
'use strict';

import { lsdir, lstat, stat } from 'fs';
import { fail, failed, quoted, run } from 'push.shell';

// PUSH: where config-push.sh puts this program and, in NEW, each service's new
// files.
export const PUSH = '/var/run/orbyt-push';
export const NEW = `${PUSH}/new`;
const SAVED = `${PUSH}/saved`;

// STATE: what the router keeps of its pushes: each service's hash, and
// Tailscale's login.
export const STATE = '/etc/orbyt-config';

// services(): the services config-push uploaded files of.
export function services() {
	return sort(filter(lsdir(NEW) ?? [], (name) => stat(`${NEW}/${name}`)?.type == 'directory'));
}

// save(name, paths): keep a copy of each path the service's push changes, an
// absent one as absent, for restore to put back as it was, removing what the
// push added.
export function save(name, paths) {
	let saved = `${SAVED}/${name}`;

	if (!run(`rm -rf ${quoted(saved)} && mkdir -p ${quoted(saved)}`))
		fail(`${name}: cannot save its files`);

	for (let i, path in paths)
		if (lstat(path) && !run(`cp -a ${quoted(path)} ${quoted(`${saved}/${i}`)}`))
			fail(`${name}: cannot save ${path}`);
}

// put_back(copy, path): the path as its saved copy has it, or gone when it had
// none. A file or a symbolic link is replaced in one rename; a directory gets the
// copy over it, then loses what the push added: neither is ever missing
// meanwhile. A saved link is a link, whatever its target, which a relative one
// misses from where it is saved.
function put_back(copy, path) {
	switch (lstat(copy)?.type) {
	case null:
		return run(`rm -rf ${quoted(path)}`);

	case 'directory':
		return run(`mkdir -p ${quoted(path)} && cp -a ${quoted(copy)}/. ${quoted(path)}/` +
			` && cd ${quoted(path)} && for entry in * .[!.]*; do` +
			' { [ -e "${entry}" ] || [ -L "${entry}" ]; } || continue;' +
			` [ -e ${quoted(copy)}/"\${entry}" ] || [ -L ${quoted(copy)}/"\${entry}" ] || rm -rf "\${entry}"; done`);

	default:
		return run(`cp -a ${quoted(copy)} ${quoted(`${path}.restored`)}` +
			` && mv ${quoted(`${path}.restored`)} ${quoted(path)}`);
	}
}

// restore(name, paths): put back what save kept of the service, saying what it
// cannot.
export function restore(name, paths) {
	let saved = `${SAVED}/${name}`;

	for (let i, path in paths)
		if (!put_back(`${saved}/${i}`, path))
			failed(`${name}: cannot put ${path} back`);
}
