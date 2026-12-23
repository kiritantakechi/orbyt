// push.services.smb: the share users, each with an account and a group.
'use strict';

import { open, popen, readfile } from 'fs';
import { NEW } from 'push.files';
import { failed, quoted, run } from 'push.shell';

// ksmbd's configuration, as its service renders it.
const KSMBD_CONF = '/var/etc/ksmbd/ksmbd.conf';
// The user and group id of every share user.
const SHARE_ID = '1000';

// entry_of(file, name): the passwd-style file's entry for name, its fields, or null.
function entry_of(file, name) {
	let entry = filter(split(readfile(file) ?? '', '\n'), (line) => index(line, `${name}:`) == 0)[0];

	return entry != null ? split(entry, ':') : null;
}

// append(file, line): add a line to the end of the file; false if it cannot.
function append(file, line) {
	let handle = open(file, 'a');

	if (!handle)
		return failed(`cannot write ${file}`);

	handle.write(`${line}\n`);
	handle.close();

	return true;
}

// adduser(user, password): the SMB user added or updated with the password, which
// ksmbd.adduser reads on its standard input, typed twice as at its prompt, and
// never on a command line (packages 0014); true if it took it.
function adduser(user, password) {
	let process = popen(`ksmbd.adduser ${quoted(user)} >&2`, 'w');

	if (!process)
		return false;

	process.write(`${password}\n${password}\n`);

	return process.close() == 0;
}

// share_user(user, password): the SMB user as the push has it, with an account
// and a group of its own; false, having said why, when it cannot be made.
function share_user(user, password) {
	let account = entry_of('/etc/passwd', user), group = entry_of('/etc/group', user);

	// The account and the group are as an earlier push made them, never the
	// system's (release-chain-hardening D6).
	if ((account && account[2] != SHARE_ID) || (group && group[2] != SHARE_ID))
		return failed(`smb: ${user} is a system account, not a share user`);

	if (!account && !append('/etc/passwd', `${user}:x:${SHARE_ID}:${SHARE_ID}::/var:/bin/false`))
		return false;

	if (!group && !append('/etc/group', `${user}:x:${SHARE_ID}:`))
		return false;

	return adduser(user, password) || failed(`smb: cannot add ${user}`);
}

// sharing(): ksmbd runs if its configuration offers a share.
function sharing() {
	let offered = filter(split(readfile(KSMBD_CONF) ?? '', '\n'),
		(line) => match(line, /^\[/) && line != '[global]');

	return !length(offered) || system('pidof ksmbd.mountd >/dev/null') == 0;
}

export default {
	paths: () => [ '/etc/passwd', '/etc/group', '/etc/ksmbd/ksmbdpwd.db' ],

	// A user per line, its password after the first blank.
	write: function() {
		for (let line in split(readfile(`${NEW}/smb/users`) ?? '', '\n')) {
			let entry = match(trim(line), /^(\S+)\s+(.*)$/);

			if (entry && !share_user(entry[1], entry[2]))
				return false;
		}

		return true;
	},

	reload: () => run('/etc/init.d/ksmbd restart'),
	back: sharing
};
