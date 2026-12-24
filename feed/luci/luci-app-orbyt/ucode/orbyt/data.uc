// luci.orbyt.data: what the pages of the data disk share: where the disk is, the
// names it holds, whether one of its tools runs, and an operation refused without
// the disk.
'use strict';

import { open, readfile } from 'fs';
import { guarded } from 'luci.page';

export const DATA = '/mnt/data';
// A Pod's, a release's or a snapshot's name: a plain file name.
export const NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;

// The data disk's line in /proc/mounts (/lib/functions/orbyt-data.sh).
const DATA_MOUNT = ` ${DATA} btrfs `;

// mounted(): the data disk's device while it is mounted at /mnt/data; null
// otherwise.
export function mounted() {
	for (let line in split(readfile('/proc/mounts') ?? '', '\n'))
		if (index(line, DATA_MOUNT) > 0)
			return split(line, ' ')[0];

	return null;
}

// held(lock): whether a run of a tool holds its lock, which a shared lock here
// would wait for. The lock is taken for no longer than the question.
export function held(lock) {
	let file = open(lock, 'r');
	let free = file?.lock('sn');

	file?.close();

	return file != null && !free;
}

// on_disk(operation): the operation, refused while the data disk is not
// mounted: the releases and the Pods' declarations are on it, and podman
// anywhere else would make its storage on the boot disk.
export function on_disk(operation) {
	return guarded(() => mounted() ? null : { error: 'unmounted' }, operation);
}
