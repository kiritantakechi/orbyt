// luci.orbyt.data: shared helpers for pages backed by the /mnt/data btrfs
// filesystem: mount detection, identifier validation, non-blocking flock
// probes, and the mount precondition guard.
'use strict';

import { open, readfile } from 'fs';
import { guarded } from 'luci.page';

export const DATA = '/mnt/data';
// Valid identifier for a Pod, release tag, or snapshot directory entry.
export const NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;

// Exact mount substring for the btrfs data disk in /proc/mounts.
const DATA_MOUNT = ` ${DATA} btrfs `;

// mounted(): return the block device mounted at /mnt/data, or null when unmounted.
export function mounted() {
	for (let line in split(readfile('/proc/mounts') ?? '', '\n'))
		if (index(line, DATA_MOUNT) > 0)
			return split(line, ' ')[0];

	return null;
}

// held(lock): probe whether a tool currently holds an exclusive flock on lock.
export function held(lock) {
	let file = open(lock, 'r');
	let free = file?.lock('sn');

	file?.close();

	return file != null && !free;
}

// on_disk(operation): refuse operation with { error: 'unmounted' } when
// /mnt/data is not mounted so tools never fall back to root storage.
export function on_disk(operation) {
	return guarded(() => mounted() ? null : { error: 'unmounted' }, operation);
}
