// The router's half of config-push (r4s-release-pipeline D6, device-modernization D3),
// sent over SSH for every push, so the router never runs a stale copy.
// Usage: ucode - validate | hashes | unsteady | apply <service>   (in /var/run/orbyt-push)
// config-push uploads each service's new files to /var/run/orbyt-push/new/<service>:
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
// unrestarted for as long as a restart may take (device-integrity D8). The
// commands it runs report on standard error: standard output is the hashes'.
'use strict';

import { glob, lsdir, lstat, mkdir, open, popen, readfile, stat, unlink, writefile } from 'fs';
import * as ubus from 'ubus';
import { cursor } from 'uci';

const PUSH = '/var/run/orbyt-push';
const NEW = `${PUSH}/new`;
const SAVED = `${PUSH}/saved`;
const STATE = '/etc/orbyt-config';
const TAILSCALE_KEY = `${STATE}/tailscale.key`;
const TAILSCALE_OPTIONS = `${STATE}/tailscale.options`;
const PODS = '/mnt/data/containers/pods';
// The proxy's engine, its model and its copies of the subscriptions
// (proxy-engine D2, D4), and its backends, one of which runs it
// (sing-box-backend D2).
const ENGINE = '/usr/bin/orbyt-proxy';
const MODEL = '/etc/orbyt-proxy';
const SUBSCRIPTIONS = '/etc/orbyt-proxy-cache';
const BACKENDS = [ 'sing-box', 'honk' ];
const KSMBD_CONF = '/var/etc/ksmbd/ksmbd.conf';
// The user and group id of every share user.
const SHARE_ID = '1000';
// Seconds procd has to run what a change queued, a service then has to come
// back in, and between two of its checks.
const QUEUE_WAIT = 300;
const WAIT = 60;
const STEP = 2;
// Seconds the daemons are watched for before a push, three times procd's
// default respawn delay, and where those that restarted meanwhile are kept.
const WATCH = 15;
const UNSTEADY = `${PUSH}/unsteady`;
// Seconds the WAN has to come up in after the network's push.
const WAN_WAIT = 60;

// failed(message): say what went wrong, and go on; false.
function failed(message) {
	warn(`config-push: ${message}\n`);
	return false;
}

// fail(message): say what went wrong, and stop.
function fail(message) {
	failed(message);
	exit(1);
}

// quoted(word): word as one argument of a shell command line.
function quoted(word) {
	return `'${replace(word, "'", "'\\''")}'`;
}

// ubus_call(object, method): the method's answer, over a connection of its own;
// null when ubus or the method does not answer.
function ubus_call(object, method) {
	let connection = ubus.connect();
	let reply = connection?.call(object, method);

	connection?.disconnect();

	return reply;
}

// run(command): run a shell command line, its output on standard error; true when
// it succeeded.
function run(command) {
	return system(`${command} >&2`) == 0;
}

// output(command): what a shell command line prints, its standard error too, and
// whether it succeeded.
function output(command) {
	let process = popen(`${command} 2>&1`);
	let text = process.read('all') ?? '';

	return { text: trim(text), ok: process.close() == 0 };
}

// basename(path): the last part of a path.
function basename(path) {
	return match(path, /[^\/]+$/)[0];
}

// services(): the services config-push uploaded files of.
function services() {
	return sort(filter(lsdir(NEW) ?? [], (name) => stat(`${NEW}/${name}`)?.type == 'directory'));
}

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

// backend(): the proxy's backend, which /etc/config/orbyt-proxy selects: the
// default, the first, without one.
function backend() {
	return cursor().get('orbyt-proxy', 'proxy', 'backend') ?? BACKENDS[0];
}

// validate(): the validate command: fails, naming why, unless the engine, the
// proxy's backend and uci would take every service's new files as they are.
function validate() {
	// The model rendered with the subscriptions as last fetched, beside the
	// push's copy: the engine writes it once the backend's check passes.
	if (stat(`${NEW}/proxy`) && !run(`${ENGINE} --model ${quoted(`${NEW}/proxy`)}` +
		` --output ${quoted(`${PUSH}/proxy-check/rendered`)} render`))
		fail(`proxy: the model does not render for ${backend()}`);

	for (let name in services()) {
		for (let package in dry_run(name)) {
			if (length(output(`uci changes ${quoted(package)}`).text))
				fail(`${name}: the router has uncommitted changes to ${package} (uci changes ${package}):` +
					' commit or revert them, then push again');
		}
	}
}

// hashes(): the hashes command: each uploaded service's hash as last pushed,
// none for a service never pushed.
function hashes() {
	mkdir(STATE);

	for (let name in services())
		printf('%s %s\n', name, trim(readfile(`${STATE}/${name}`) ?? '') || 'none');
}

// save(name, paths): keep a copy of each path the service's push changes, an
// absent one as absent, for restore to put back as it was, removing what the
// push added.
function save(name, paths) {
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
function restore(name, paths) {
	let saved = `${SAVED}/${name}`;

	for (let i, path in paths)
		if (!put_back(`${saved}/${i}`, path))
			failed(`${name}: cannot put ${path} back`);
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

// procd_services(): procd's services.
function procd_services() {
	return ubus_call('service', 'list') ?? {};
}

// trigger_commands(): the commands procd's triggers queued that have yet to
// end. procd runs them one at a time, each after its trigger's delay, so a
// change's own can wait behind those of every other change.
function trigger_commands() {
	return ubus_call('service', 'trigger_commands')?.commands ??
		fail('procd does not report its trigger commands');
}

// daemons(): the procd instances that run and are respawned when they end, the
// services' daemons: service/instance to its incarnation, which procd counts up
// whenever it starts an instance.
function daemons() {
	let found = {};

	for (let service, description in procd_services())
		for (let instance, state in description.instances ?? {})
			if (state.running && (state.respawn ?? state.respawn_policy))
				found[`${service}/${instance}`] = state.incarnation;

	return found;
}

// unsteady(): the unsteady command: watch the daemons for WATCH seconds, and
// keep in UNSTEADY those that stopped, started or restarted meanwhile, saying
// which. procd starts a daemon that keeps ending again and again, as it does
// cloudflared while the WAN is down; no push made it so, and a push that held
// a service to it would fail and put back a service that came back
// (first-push D3).
function unsteady() {
	let last = daemons(), found = {};

	for (let waited = 0; waited < WATCH; waited += STEP) {
		sleep(STEP * 1000);

		let now = daemons();

		for (let daemon in uniq([ ...keys(last), ...keys(now) ]))
			if ((daemon in last) != (daemon in now) || last[daemon] != now[daemon])
				found[daemon] = true;

		last = now;
	}

	let names = sort(keys(found));

	if (writefile(UNSTEADY, join('', map(names, (name) => `${name}\n`))) == null)
		fail('cannot keep the daemons that restart by themselves');

	if (length(names))
		failed(`${join(' ', names)}: restarting by themselves before the push, so no service's push` +
			' is held to them');
}

// steady(found): the daemons found, but those unsteady saw restart by
// themselves before the push.
function steady(found) {
	for (let daemon in split(readfile(UNSTEADY) ?? '', '\n'))
		delete found[daemon];

	return found;
}

// quiet(before): the seconds the daemons (before) may take to show a change
// procd has acted on: the longest one of them takes to stop before it starts
// again, at most twice its term_timeout (a jailed instance's), and a check's time.
function quiet(before) {
	let stop = 0;

	for (let service, description in procd_services())
		for (let instance, state in description.instances ?? {})
			if (`${service}/${instance}` in before)
				stop = max(stop, 2 * (state.term_timeout ?? 0));

	return stop + STEP;
}

// acted(): wait until procd has run every command its triggers queued; true if
// it did within QUEUE_WAIT. A command that hangs would hold up all the others.
function acted() {
	let commands;

	for (let waited = 0; waited <= QUEUE_WAIT; waited += STEP) {
		commands = trigger_commands();

		if (!length(commands))
			return true;

		sleep(STEP * 1000);
	}

	return failed(`procd still has to run: ${join(' ', commands[0].command)}`);
}

// settle(name, service, before): wait until procd has acted on the change, then
// until the service's own check passes, and every daemon that ran before runs
// through one incarnation for quiet() seconds. A restart under way and a failing
// daemon, which procd respawns and which then runs for a moment at a time, break
// the run; the commands other services' triggers bring all the while, on
// interface events for one, do not. True if the service came back within WAIT of
// procd's acting on the change; otherwise says what kept it from counting as
// back.
function settle(name, service, before) {
	if (!acted())
		return false;

	let needed = quiet(before);
	let steady = 0, last = null, holding;

	for (let waited = 0; waited <= WAIT + needed; waited += STEP) {
		let now = daemons();
		let stopped = filter(keys(before), (daemon) => !(daemon in now));
		let restarted = filter(keys(before), (daemon) => last && daemon in now && now[daemon] != last[daemon]);

		holding = [];

		if (!service.back())
			push(holding, 'its own check fails');

		if (length(stopped))
			push(holding, `stopped: ${join(' ', stopped)}`);

		if (length(restarted))
			push(holding, `restarted: ${join(' ', restarted)}`);

		steady = last && !length(holding) ? steady + STEP : 0;
		last = now;

		if (steady >= needed)
			return true;

		sleep(STEP * 1000);
	}

	return failed(`${name}: ${join('; ', holding)}`);
}

// The services a push knows, each by what is its own:
//   paths()     the paths its push changes, files or directories;
//   write()     puts its new files in place: false, having said why, when one
//               could not be written, which apply puts back as it puts back a
//               failed reload;
//   reload()    has it take its configuration: false when the command that does
//               so fails. Whether the service came back is for settle to tell;
//   back()      whether its own check passes after its reload;
//   restored()  has it take back its saved files, where reload() would not do;
//   pushed()    what follows a push it came back from, if anything does.

// uci_service(name): a service that is a uci configuration: its batches,
// committed, and whatever procd reloads for them.
function uci_service(name) {
	return {
		paths: () => [ '/etc/config' ],
		write: () => commit_batches(name),
		reload: () => run('reload_config'),
		back: () => true
	};
}

// online(): wait until the WAN is up, for at most WAN_WAIT: a new PPPoE account
// dials once the network's push is in, and the services pushed after it reach
// the internet through it. A WAN that stays down is said, and fails nothing:
// the network came back (first-push D2). A router without a WAN that starts on
// its own has none to wait for.
function online() {
	for (let waited = 0; waited <= WAN_WAIT; waited += STEP) {
		let wan = ubus_call('network.interface.wan', 'status');

		if (!wan?.autostart || wan.up)
			return;

		sleep(STEP * 1000);
	}

	failed(`network: the WAN is not up after ${WAN_WAIT} s; a service pushed after it that needs the internet` +
		' may not come back');
}

// The network: its interfaces, the WAN up before what is pushed after it.
const network = {
	...uci_service('network'),
	reload: () => run('/etc/init.d/network reload'),
	back: () => ubus_call('network.interface.lan', 'status')?.up == true,
	pushed: online
};

// The proxy: its model, and the backend it selects.
const proxy = {
	// The model, the subscriptions as fetched, and each backend's configuration
	// as rendered and start-at-boot switch: its init script's rc.d links.
	paths: function() {
		let paths = [ MODEL, SUBSCRIPTIONS ];

		for (let each in BACKENDS)
			push(paths, `/etc/${each}`, `/etc/rc.d/S99${each}`, `/etc/rc.d/K01${each}`);

		return paths;
	},

	// The pushed model replaces the directory's, readable by root alone; a copy
	// that fails goes. Every subscription is fetched anew, one that fails
	// keeping its last good copy (proxy-engine D4); then the backend's
	// configuration is rendered, and the backend starts at boot from now on,
	// the other not.
	write: function() {
		if (!run(`rm -rf ${MODEL}.new && mkdir -m 700 ${MODEL}.new && cp ${NEW}/proxy/* ${MODEL}.new/` +
			` && chmod 600 ${MODEL}.new/* && rm -rf ${MODEL} && mv ${MODEL}.new ${MODEL}`)) {
			run(`rm -rf ${MODEL}.new`);

			return failed('proxy: cannot write its model');
		}

		if (!run(`${ENGINE} fetch --all`))
			failed('proxy: a subscription could not be fetched; its last good copy stays');

		let selected = backend();
		let others = filter(BACKENDS, (other) => other != selected);

		return (run(`${ENGINE} render`) &&
			run(`/etc/init.d/${selected} enable`) &&
			length(filter(others, (other) => !run(`/etc/init.d/${other} disable`))) == 0) ||
			failed(`proxy: cannot render ${selected}'s configuration and switch the proxy to it`);
	},

	// A backend runs while it starts at boot: a push turns the selected one on
	// and the other off, and putting back a router where the proxy was off
	// stops it again. The backends that stay off stop first, so that two never
	// run at once.
	reload: function() {
		let enabled = filter(BACKENDS, (each) => run(`/etc/init.d/${each} enabled`));
		let stopped = filter(BACKENDS, (each) => !(each in enabled) && !run(`/etc/init.d/${each} stop`));
		let restarted = filter(enabled, (each) => !run(`/etc/init.d/${each} restart`));

		return length(stopped) + length(restarted) == 0;
	},

	back: () => length(filter(BACKENDS,
		(each) => system(`/etc/healthcheck.d/50-${each} >/dev/null 2>&1`) != 0)) == 0
};

// pods_running(): every declared Pod runs.
function pods_running() {
	for (let declaration in glob(`${PODS}/*.yaml`) ?? []) {
		let pod = replace(basename(declaration), /\.yaml$/, '');

		if (output(`podman pod inspect --format '{{.State}}' ${quoted(pod)}`).text != 'Running')
			return false;
	}

	return true;
}

// The Pods' declarations.
const pods = {
	paths: () => [ PODS ],
	write: () => run(`mkdir -p ${PODS} && cp ${NEW}/pods/* ${PODS}/`) || failed('pods: cannot write the Pods'),
	reload: () => !stat(PODS) || run('/etc/init.d/orbyt-containers restart'),
	back: pods_running
};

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

// The share users.
const smb = {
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

// tailscale_state(): where tailscaled keeps its node's state, its login among it.
function tailscale_state() {
	return cursor().get('tailscale', 'settings', 'state_file') ?? '/etc/tailscale/tailscaled.state';
}

// Tailscale's login.
const tailscale = {
	paths: () => [ TAILSCALE_KEY, TAILSCALE_OPTIONS, tailscale_state() ],

	// The key readable by root alone.
	write: () => run(`mkdir -p ${STATE} && cp ${NEW}/tailscale/auth_key ${TAILSCALE_KEY}` +
		` && chmod 600 ${TAILSCALE_KEY} && cp ${NEW}/tailscale/options ${TAILSCALE_OPTIONS}`) ||
		failed('tailscale: cannot write its login'),

	// The key from its file, never on the command line; the options are separate
	// words. tailscale up takes a key only to log in anew, which a node logged
	// in already does with --force-reauth alone. A key control refuses fails
	// it, while tailscaled keeps its earlier login and reports itself running.
	reload: () => run(`tailscale up --reset --force-reauth --auth-key=file:${TAILSCALE_KEY}` +
		` ${trim(readfile(TAILSCALE_OPTIONS) ?? '')} --timeout=60s`),

	back: () => system('tailscale status >/dev/null 2>&1') == 0,

	// On its saved state rather than by logging in once more: the key of an
	// earlier login may be spent.
	restored: () => run('/etc/init.d/tailscale restart'),

	// The auth key served its login, which tailscaled keeps: no restart and no
	// later push needs it (release-chain-hardening D6).
	pushed: () => unlink(TAILSCALE_KEY)
};

const SERVICES = { network, proxy, pods, smb, tailscale };

// apply(name): the apply command: the service's new files in place, or its
// previous ones back; fails unless the new ones came back.
function apply(name) {
	let service = SERVICES[name] ?? uci_service(name);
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
