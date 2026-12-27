// luci.orbyt.pods: Services → Containers backend: declared and running Podman
// Pods, lifecycle actions (start, stop, restart), container logs, Kubernetes
// YAML declarations, and full declaration reconciliation. Podman runs only
// while /mnt/data is mounted so container storage is never created on rootfs.
'use strict';

import { access, glob, readfile } from 'fs';
import { DATA, NAME, held, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, detached, logged, output, parsed, quoted, run } from 'luci.page';

const PODS = `${DATA}/containers/pods`;
// Exclusive lock held by orbyt-containers while reconciling declarations.
const PODS_LOCK = '/var/lock/orbyt-containers.lock';
const POD_LOG_LINES = 200;
const POD_LOG_BYTES = 65536;

// declared(): sorted Pod names with valid YAML declarations on the data disk.
function declared() {
	let names = map(glob(`${PODS}/*.yaml`) ?? [], (path) => substr(path, length(PODS) + 1, -5));

	return sort(filter(names, (name) => match(name, NAME)));
}

// applying(): return whether orbyt-containers apply is currently running.
function applying() {
	return held(PODS_LOCK);
}

// podman_pods(): list Pods known to Podman.
function podman_pods() {
	let found = parsed(output('podman pod ps --format json'));

	return type(found) == 'array' ? found : [];
}

// pod_addresses(pods): map each Pod ID to non-empty IP addresses assigned to
// its infra container.
function pod_addresses(pods) {
	let infra = filter(map(pods, (pod) => pod.InfraId), (id) => type(id) == 'string' && length(id) > 0);
	let addresses = {};

	if (!length(infra))
		return addresses;

	let listed = output(`podman inspect --format '{{.Pod}} {{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' ${join(' ', map(infra, quoted))}`);

	for (let line in split(listed, '\n')) {
		let words = filter(split(trim(line), ' '), length);

		if (length(words) > 1)
			addresses[words[0]] = slice(words, 1);
	}

	return addresses;
}

// pods_listed(): merge declared Pods and live Podman Pods with their statuses,
// non-infra containers, and IP addresses.
function pods_listed() {
	let pods = podman_pods();
	let listedContainers = parsed(output('podman ps --all --format json'));
	let containers = type(listedContainers) == 'array' ? listedContainers : [];
	let addresses = pod_addresses(pods);
	let names = declared();

	for (let pod in pods)
		if (type(pod?.Name) == 'string' && match(pod.Name, NAME) && !(pod.Name in names))
			push(names, pod.Name);

	return map(names, (name) => {
		let pod = filter(pods, (item) => item.Name == name)[0];

		return {
			name,
			declared: access(`${PODS}/${name}.yaml`) == true,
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

// pod_known(name): return whether Podman knows a Pod with valid identifier name.
function pod_known(name) {
	return type(name) == 'string' && match(name, NAME) && name in map(podman_pods(), (pod) => pod.Name);
}

// pod_declared(name): return whether a Pod with valid identifier name has a
// declaration file on the data disk.
function pod_declared(name) {
	return type(name) == 'string' && match(name, NAME) && name in declared();
}

// pod_command(command): build a detached start, stop, or restart operation for
// a declared or live Pod.
function pod_command(command) {
	return on_disk({
		args: { name: '' },
		call: function(request) {
			let name = request.args?.name;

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
			let name = request.args?.name;

			if (!pod_known(name))
				return { error: 'pod' };

			let logs = run(`podman pod logs --names --tail ${POD_LOG_LINES} ${quoted(name)}`).output;

			return { logs: substr(logs, -POD_LOG_BYTES) };
		}
	}),

	pod_declaration: on_disk({
		args: { name: '' },
		call: function(request) {
			let name = request.args?.name;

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
