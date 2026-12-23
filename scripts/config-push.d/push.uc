// The router's half of config-push (r4s-release-pipeline D6, device-modernization
// D3), sent over SSH with every push's files, so the router never runs a stale
// copy.
// Usage: ucode -L '<directory>/*.uc' push.uc validate | hashes | unsteady | apply <service>
// config-push.sh uploads this directory and each service's new files
// (push.files):
//  validate      checks them without touching the configuration: the proxy's
//                model with the engine's own checks and its backend's of what
//                the engine renders from it, as the backend's service would run
//                it (/etc/init.d/<backend> check), each service's uci batches
//                on a copy of /etc/config with changes of their own, and
//                refuses beside uncommitted changes to the packages they change
//                (push-isolation D1, D2);
//  hashes        prints the hash of each service as last pushed;
//  unsteady      watches the daemons before any service is pushed, and keeps
//                those that restart by themselves meanwhile, which no service's
//                push is held to (first-push D3);
//  apply <name>  saves what the service has now, writes the new files, reloads
//                the service and waits for it to come back; if a file cannot be
//                written, the reload fails or it does not come back, puts the
//                saved files back, reloads it again and fails. After the
//                network's, it waits a while for the WAN (first-push D2).
// What a service's push changes is saved whole, Tailscale's state and the SMB
// users included, and a service is back once procd has run what the change
// queued, its own check passes and every daemon that ran before runs on,
// unrestarted for as long as a restart may take (device-integrity D8).
'use strict';

import { mkdir, readfile, writefile } from 'fs';
import { daemons, settle, steady, unsteady } from 'push.daemons';
import { NEW, STATE, restore, save, services } from 'push.files';
import { service_of } from 'push.services';
import { fail } from 'push.shell';

// validate(): the validate command.
function validate() {
	for (let name in services())
		service_of(name).check?.();
}

// hashes(): the hashes command: each uploaded service's hash as last pushed,
// none for a service never pushed.
function hashes() {
	mkdir(STATE);

	for (let name in services())
		printf('%s %s\n', name, trim(readfile(`${STATE}/${name}`) ?? '') || 'none');
}

// apply(name): the apply command: the service's new files in place, or its
// previous ones back; fails unless the new ones came back.
function apply(name) {
	let service = service_of(name);
	let paths = service.paths();
	let before = steady(daemons());

	save(name, paths);

	if (service.write() && service.reload() && settle(name, service, before)) {
		mkdir(STATE);
		writefile(`${STATE}/${name}`, readfile(`${NEW}/${name}.sha256`) ?? '');
		service.pushed?.();

		return;
	}

	restore(name, paths);

	if (!(service.restored ?? service.reload)() || !settle(name, service, before))
		fail(`${name} did not come back with the new configuration, nor with the previous one`);

	fail(`${name} did not come back with the new configuration; the previous one is back`);
}

const COMMANDS = { validate, hashes, unsteady, apply };

if (!(ARGV[0] in COMMANDS))
	fail('usage: validate | hashes | unsteady | apply <service>');

COMMANDS[ARGV[0]](ARGV[1]);
