// push.services.smb: the share users, a file for each, its name the user's and its
// content the password; each with an account and a group.
'use strict';

import { popen, readfile, writefile } from 'fs';
import { NEW, dropped, files, put } from 'push.files';
import { fail, failed, quoted, run } from 'push.shell';

// ksmbd's configuration, as its service renders it, and its users.
const KSMBD_CONF = '/var/etc/ksmbd/ksmbd.conf';
const KSMBD_USERS = '/etc/ksmbd/ksmbdpwd.db';
// The user and group id of every share user.
const SHARE_ID = '1000';
// The files of the accounts and the groups, with a share user's entry in each.
const ACCOUNTS = {
	'/etc/passwd': (user) => `${user}:x:${SHARE_ID}:${SHARE_ID}::/var:/bin/false`,
	'/etc/group': (user) => `${user}:x:${SHARE_ID}:`
};

// lines(file): the lines of a file.
function lines(file) {
	return filter(split(readfile(file) ?? '', '\n'), length);
}

// name_of(line): whose entry a line of an account file or of ksmbd's users is.
function name_of(line) {
	return split(line, ':')[0];
}

// is_share_user(line): whether an account file's line is a share user's.
function is_share_user(line) {
	return split(line, ':')[2] == SHARE_ID;
}

// set_accounts(users, gone): every user with an account and a group, and those that
// are gone without; false when a file cannot be written.
function set_accounts(users, gone) {
	for (let file, entry in ACCOUNTS) {
		let others = filter(lines(file),
			(line) => !is_share_user(line) || !(name_of(line) in [ ...users, ...gone ]));
		let text = join('', map([ ...others, ...map(users, entry) ], (line) => `${line}\n`));

		if (!put(file, (made) => writefile(made, text) != null))
			return false;
	}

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

// sharing(): ksmbd runs if its configuration offers a share.
function sharing() {
	let offered = filter(lines(KSMBD_CONF), (line) => match(line, /^\[/) && line != '[global]');

	return !length(offered) || system('pidof ksmbd.mountd >/dev/null') == 0;
}

export default {
	// A share user's account and group are as an earlier push made them, never
	// the system's (release-chain-hardening D6).
	check: function() {
		for (let file in keys(ACCOUNTS))
			for (let line in lines(file))
				if (name_of(line) in files('smb') && !is_share_user(line))
					fail(`smb: ${name_of(line)} is a system account, not a share user`);
	},

	paths: () => [ ...keys(ACCOUNTS), KSMBD_USERS ],

	write: function() {
		let gone = dropped('smb');

		if (!set_accounts(files('smb'), gone))
			return failed('smb: cannot write the accounts');

		for (let user in files('smb'))
			if (!adduser(user, readfile(`${NEW}/smb/${user}`)))
				return failed(`smb: cannot add ${user}`);

		for (let user in filter(map(lines(KSMBD_USERS), name_of), (name) => name in gone))
			if (!run(`ksmbd.adduser --delete ${quoted(user)}`))
				return failed(`smb: cannot remove ${user}`);

		return true;
	},

	reload: () => run('/etc/init.d/ksmbd restart'),
	back: sharing
};
