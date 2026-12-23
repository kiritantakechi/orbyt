// luci.orbyt.disk: Services → Data disk: the disk, its use and snapshots, the USB
// disks; a snapshot, a disk set up or taken in.
'use strict';

import { glob, lsdir, open, stat, statvfs } from 'fs';
import { DATA, NAME, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, answered, detached, guarded, logged, quoted, run } from 'luci.page';
import { cursor } from 'uci';

const SUBVOLUMES = [ 'containers', 'downloads', 'shares', 'logs', '.snapshots' ];
// The subvolumes orbyt-snap takes snapshots of.
const SNAPSHOTTED = [ 'containers', 'shares' ];
const DISK = /^\/dev\/sd[a-z]+$/;
// The lock orbyt-data holds while it sets a disk up or takes one in.
const DISK_LOCK = '/var/lock/orbyt-data.lock';

// filesystems(): the filesystems block finds, by device: type, label and
// UUID. block probes every device for one as for all, so it runs once.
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

// usb_disks(): the USB disks as orbyt-data lists them, each by its fields:
// device, size, model, and "data" when it holds a data disk's filesystem.
function usb_disks() {
	return filter(map(split(run('orbyt-data disks').output, '\n'), (line) => split(line, '\t')),
		(fields) => match(fields[0], DISK));
}

// disks(data): the USB disks, each with the filesystems on it and on its
// partitions; data, the data disk's mounted device, marks its own.
function disks(data) {
	let found = filesystems();

	return map(usb_disks(), (fields) => {
		let name = substr(fields[0], 5);
		let devices = [ fields[0], ...map(glob(`/sys/block/${name}/${name}[0-9]*`), (path) => `/dev/${substr(path, rindex(path, '/') + 1)}`) ];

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

// disk_busy(): whether a disk is being set up or taken in: whether a run holds
// orbyt-data's lock, which a shared lock here would wait for. The lock is
// taken for no longer than the question.
function disk_busy() {
	let file = open(DISK_LOCK, 'r');
	let free = file?.lock('sn');

	file?.close();

	return file != null && !free;
}

// off_disk(operation): an operation that sets up or takes in the disk its
// request names, refused while a data disk is mounted, while the disk is not
// one of the USB disks, and while another such operation runs. orbyt-data
// checks all three again.
function off_disk(operation) {
	return guarded((request) => {
		if (mounted())
			return { error: 'mounted' };

		if (!(request.args.device in map(usb_disks(), (fields) => fields[0])))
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

				found.size = use.frsize * use.blocks;
				found.free = use.frsize * use.bfree;
				found.available = use.frsize * use.bavail;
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
			let disk = request.args.device, typed = request.args.confirm;

			// The name typed again, as orbyt-data init asks for it (web-pages
			// D7); orbyt-data checks it once more.
			if (typed !== disk)
				return { error: 'confirm' };

			return detached(`printf '%s\\n' ${quoted(typed)} | orbyt-data init ${quoted(disk)}`, 'orbyt-data');
		}
	}),

	disk_adopt: off_disk({
		args: { device: '' },
		call: (request) => detached(`orbyt-data adopt ${quoted(request.args.device)}`, 'orbyt-data')
	})
};
