// tailscale.ports: whether a port is free on the router for a relay to listen on.
'use strict';

import { dirname, glob, readfile, readlink } from 'fs';
import { flag } from 'tailscale.flag';
import { cursor } from 'uci';

// State of a listening TCP socket in /proc/net/tcp.
const LISTENING = '0A';

// holder(inode): return the name of the process that holds the socket inode, or
// null when none does, as with the kernel's own sockets (WireGuard, ksmbd).
function holder(inode) {
	for (let path in glob('/proc/[0-9]*/fd/*') ?? [])
		if (readlink(path) == `socket:[${inode}]`)
			return trim(readfile(`${dirname(dirname(path))}/comm`) ?? '');

	return null;
}

// sockets(proto, port): return the inodes of the sockets bound to a port on any
// address, of TCP's the listening ones alone.
function sockets(proto, port) {
	let local = sprintf(':%04X', port);
	let found = [];

	for (let table in [ proto, `${proto}6` ]) {
		for (let line in split(readfile(`/proc/net/${table}`) ?? '', '\n')) {
			// Slot, local and remote address, state, queues, timer, retransmits,
			// user, timeout and inode.
			let field = split(trim(line), /[[:space:]]+/);

			if (substr(field[1] ?? '', -5) == local && (proto == 'udp' || field[3] == LISTENING))
				push(found, field[9]);
		}
	}

	return found;
}

// port_conflict(proto, port, own): say what keeps a program named own (null for
// any) from listening on a port: another holder of it, or einat's NAT range,
// whose inbound packets never reach the router's sockets. Return null when free.
export function port_conflict(proto, port, own) {
	let label = `${uc(proto)} port ${port}`;
	let einat = cursor().get_all('einat', 'config');

	if (flag(einat?.enabled))
		for (let range in match(einat.ports ?? '', /([0-9]+)(-([0-9]+))?/g))
			if (port >= +range[1] && port <= +(range[3] ?? range[1]))
				return `${label} is in einat's range ${range[0]}`;

	for (let inode in sockets(proto, port)) {
		let name = holder(inode);

		if (name == null || name != own)
			return `${label} is in use by ${name ?? 'the kernel'}`;
	}

	return null;
}
