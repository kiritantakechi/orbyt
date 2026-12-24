// luci.orbyt.pods: Services → Containers: the Pods; a Pod started, stopped or
// restarted, its logs and its declaration; the declarations played again. podman
// runs only while the data disk is mounted: anywhere else it would make its
// storage on the boot disk.
'use strict';

import { access, glob, readfile } from 'fs';
import { DATA, NAME, held, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, detached, logged, output, parsed, quoted, run } from 'luci.page';

const PODS = `${DATA}/containers/pods`;
// orbyt-containers' lock, held while it plays the declarations.
const PODS_LOCK = '/var/lock/orbyt-containers.lock';
const POD_LOG_LINES = 200;
const POD_LOG_BYTES = 65536;

// declared(): the Pods declared on the data disk, by name.
function declared() {
	return sort(map(glob(`${PODS}/*.yaml`), (path) => substr(path, length(PODS) + 1, -5)));
}

// applying(): whether the declarations are being played.
function applying() {
	return held(PODS_LOCK);
}

// podman_pods(): the Pods podman knows, as it lists them.
function podman_pods() {
	return parsed(output('podman pod ps --format json')) ?? [];
}

// pod_addresses(pods): each Pod's addresses, by its ID: those of its infra
// container.
function pod_addresses(pods) {
	let infra = filter(map(pods, (pod) => pod.InfraId), (id) => id);
	let addresses = {};

	if (!length(infra))
		return addresses;

	let listed = output(`podman inspect --format '{{.Pod}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' ${join(' ', map(infra, quoted))}`);

	for (let line in split(listed, '\n')) {
		let words = split(trim(line), ' ');

		if (length(words) > 1)
			addresses[words[0]] = slice(words, 1);
	}

	return addresses;
}

// pods_listed(): the declared Pods and those podman knows, with their states,
// containers and addresses.
function pods_listed() {
	let pods = podman_pods();
	let containers = parsed(output('podman ps --all --format json')) ?? [];
	let addresses = pod_addresses(pods);
	let names = declared();

	for (let pod in pods)
		if (!(pod.Name in names))
			push(names, pod.Name);

	return map(names, (name) => {
		let pod = filter(pods, (pod) => pod.Name == name)[0];

		return {
			name,
			declared: access(`${PODS}/${name}.yaml`),
			state: pod?.Status,
			addresses: pod ? (addresses[pod.Id] ?? []) : [],
			containers: map(filter(containers, (container) => pod && container.Pod == pod.Id && !container.IsInfra),
				(container) => ({
					name: container.Names?.[0],
					image: container.Image,
					state: container.State
				}))
		};
	});
}

// pod_known(name): whether podman knows a Pod of that name.
function pod_known(name) {
	return match(name, NAME) && name in map(podman_pods(), (pod) => pod.Name);
}

// pod_declared(name): whether a Pod of that name is declared on the data disk.
function pod_declared(name) {
	return match(name, NAME) && name in declared();
}

// pod_command(command): the operation that runs podman pod's command (start,
// stop or restart) on a Pod declared or known to podman, detached.
function pod_command(command) {
	return on_disk({
		args: { name: '' },
		call: function(request) {
			let name = request.args.name;

			if (!pod_declared(name) && !pod_known(name))
				return { error: 'pod' };

			return detached(`podman pod ${command} ${quoted(name)} >/dev/null`, 'orbyt-containers');
		}
	});
}

export const methods = {
	pods: {
		call: function() {
			if (!mounted())
				return { mounted: false, applying: false, log: [], pods: [] };

			return {
				mounted: true,
				applying: applying(),
				log: logged(LOG_LINES, 'orbyt-containers'),
				pods: pods_listed()
			};
		}
	},

	pod_start: pod_command('start'),
	pod_stop: pod_command('stop'),
	pod_restart: pod_command('restart'),

	pod_logs: on_disk({
		args: { name: '' },
		call: function(request) {
			let name = request.args.name;

			if (!pod_known(name))
				return { error: 'pod' };

			let logs = run(`podman pod logs --names --tail ${POD_LOG_LINES} ${quoted(name)}`).output;

			return { logs: substr(logs, -POD_LOG_BYTES) };
		}
	}),

	pod_declaration: on_disk({
		args: { name: '' },
		call: function(request) {
			let name = request.args.name;

			if (!pod_declared(name))
				return { error: 'pod' };

			return {
				declaration: readfile(`${PODS}/${name}.yaml`),
				options: readfile(`${PODS}/${name}.options`)
			};
		}
	}),

	pods_apply: on_disk({
		call: () => applying() ? { error: 'running' } : detached('orbyt-containers apply', 'orbyt-containers')
	})
};
