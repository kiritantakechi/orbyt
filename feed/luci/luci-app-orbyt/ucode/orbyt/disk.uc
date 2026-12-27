// luci.orbyt.disk: Services → Data disk backend: btrfs capacity, subvolumes,
// snapshots, and attached USB storage devices; on-demand snapshots, fresh disk
// formatting, and adoption of an existing data disk.
'use strict';

import { glob, lsdir, stat, statvfs } from 'fs';
import { DATA, NAME, held, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, answered, detached, guarded, logged, quoted, run } from 'luci.page';
import { cursor } from 'uci';

const SUBVOLUMES = [ 'containers', 'downloads', 'shares', 'logs', '.snapshots' ];
// Subvolumes snapshotted by orbyt-snap.
const SNAPSHOTTED = [ 'containers', 'shares' ];
const DISK = /^\/dev\/sd[a-z]+$/;
// Exclusive lock held by orbyt-data during disk initialization or adoption.
const DISK_LOCK = '/var/lock/orbyt-data.lock';

// filesystems(): return detected filesystems keyed by block device path.
function filesystems() {
	let found = {};

	for (let line in split(run('block info').output, '\n')) {
		let device = match(line, /^(\/dev\/[^:]+): /)?.[1];
		let fields = {};

		for (let field in match(line, /([A-Z]+)="([^"]*)"/g) ?? [])
			fields[lc(field[1])] = field[2];

		if (device && fields.type)
			found[device] = { device, type: fields.type, label: fields.label, uuid: fields.uuid };
	}

	return found;
}

// usb_disks(): list attached USB disks reported by orbyt-data disks.
function usb_disks() {
	return filter(map(split(run('orbyt-data disks').output, '\n'), (line) => split(line, '\t')),
		(fields) => match(fields[0], DISK));
}

// disks(data): return USB disks enriched with whole-disk and partition
// filesystems, marking whichever device matches the mounted data disk.
function disks(data) {
	let found = filesystems();

	return map(usb_disks(), (fields) => {
		let name = substr(fields[0], 5);
		let partitions = map(glob(`/sys/block/${name}/${name}[0-9]*`) ?? [],
			(path) => `/dev/${substr(path, rindex(path, '/') + 1)}`);
		let devices = [ fields[0], ...partitions ];

		return {
			device: fields[0],
			size: fields[1],
			model: fields[2],
			adoptable: fields[3] == 'data',
			data: data in devices,
			filesystems: filter(map(devices, (device) => found[device]), (fs) => fs)
		};
	});
}

// disk_busy(): return whether a disk initialization or adoption is running.
function disk_busy() {
	return held(DISK_LOCK);
}

// off_disk(operation): guard disk formatting and adoption against an already
// mounted data disk, non-USB target devices, and concurrent disk operations.
function off_disk(operation) {
	return guarded((request) => {
		if (mounted())
			return { error: 'mounted' };

		let device = request.args?.device;

		if (type(device) != 'string' || !match(device, DISK) || !(device in map(usb_disks(), (fields) => fields[0])))
			return { error: 'disk' };

		return disk_busy() ? { error: 'running' } : null;
	}, operation);
}

export const methods = {
	disk: {
		call: function() {
			let data = mounted();
			let found = {
				mounted: data != null,
				device: data,
				uuid: cursor().get('fstab', 'orbytdata', 'uuid'),
				busy: disk_busy(),
				log: logged(LOG_LINES, 'orbyt-data'),
				subvolumes: [],
				snapshots: {},
				disks: disks(data)
			};

			if (data) {
				let use = statvfs(DATA);

				if (use) {
					found.size = use.frsize * use.blocks;
					found.free = use.frsize * use.bfree;
					found.available = use.frsize * use.bavail;
				}

				found.subvolumes = filter(SUBVOLUMES, (name) => stat(`${DATA}/${name}`)?.type == 'directory');

				for (let of in SNAPSHOTTED)
					found.snapshots[of] = reverse(sort(filter(lsdir(`${DATA}/.snapshots/${of}`) ?? [], (name) => match(name, NAME))));
			}

			return found;
		}
	},

	disk_snapshot: on_disk({
		call: () => answered(run('orbyt-snap now'), 'snapshot')
	}),

	disk_init: off_disk({
		args: { device: '', confirm: '' },
		call: function(request) {
			let disk = request.args?.device, typed = request.args?.confirm;

			// Require exact device path confirmation before formatting;
			// orbyt-data init verifies the confirmation a second time on stdin.
			if (type(typed) != 'string' || typed !== disk)
				return { error: 'confirm' };

			return detached(`printf '%s\\n' ${quoted(typed)} | orbyt-data init ${quoted(disk)}`, 'orbyt-data');
		}
	}),

	disk_adopt: off_disk({
		args: { device: '' },
		call: (request) => detached(`orbyt-data adopt ${quoted(request.args?.device)}`, 'orbyt-data')
	})
};
