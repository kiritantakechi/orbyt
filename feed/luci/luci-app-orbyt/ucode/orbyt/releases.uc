// luci.orbyt.releases: System → Release updates: the running system, the local
// repository, the sync's and the upgrade's last messages; a sync, the upgrade.
'use strict';

import { access, lsdir, readfile, readlink, stat } from 'fs';
import { DATA, NAME, held, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, detached, guarded, logged, parsed } from 'luci.page';
import { cursor } from 'uci';

const REPO = `${DATA}/repo`;
// The locks orbyt-sync and orbyt-update hold while they run, in memory: a sync's
// is there from the first sync of this boot on, whatever the log still holds of
// it.
const SYNC_LOCK = '/var/lock/orbyt-sync.lock';
const UPGRADE_LOCK = '/var/lock/orbyt-update.lock';

// device(): the router's OpenWrt device, after which a release names its
// asset set (orbyt_sync_device).
function device() {
	return replace(trim(readfile('/tmp/sysinfo/board_name') ?? ''), ',', '_');
}

// os_release(): /etc/os-release's fields.
function os_release() {
	let fields = {};

	for (let line in split(readfile('/etc/os-release') ?? '', '\n')) {
		let field = match(line, /^([A-Z_]+)="?([^"]*)"?$/);

		if (field)
			fields[field[1]] = field[2];
	}

	return fields;
}

// release(tag): a kept release: when it became current, and the build it is
// of, from its signed manifest.
function release(tag) {
	let directory = `${REPO}/releases/${tag}`;

	return {
		tag,
		time: stat(directory)?.mtime,
		commit: parsed(readfile(`${directory}/manifest.json`) ?? '')?.commit
	};
}

// current(): the current release's tag; null while there is none.
function current() {
	let found = readlink(`${REPO}/current`);

	return found ? replace(found, /^releases\//, '') : null;
}

// syncing(): whether a sync runs.
function syncing() {
	return held(SYNC_LOCK);
}

// upgrading(): whether an upgrade runs: orbyt-update ends only where it failed.
function upgrading() {
	return held(UPGRADE_LOCK);
}

// on_repository(operation): the operation on the local repository, refused
// without the data disk, and while a sync or an upgrade runs.
function on_repository(operation) {
	return on_disk(guarded(() => {
		if (syncing())
			return { error: 'syncing' };

		return upgrading() ? { error: 'upgrading' } : null;
	}, operation));
}

export const methods = {
	releases: {
		call: function() {
			let system = os_release();
			let found = {
				system: { name: system.PRETTY_NAME, build: system.BUILD_ID },
				device: device(),
				channel: cursor().get('orbyt-sync', 'main', 'channel'),
				mounted: mounted() != null,
				syncing: syncing(),
				upgrading: upgrading(),
				synced: access(SYNC_LOCK),
				log: logged(LOG_LINES, 'orbyt-sync', 'orbyt-update'),
				current: null,
				releases: []
			};

			if (!found.mounted)
				return found;

			found.current = current();
			found.releases = sort(map(filter(lsdir(`${REPO}/releases`) ?? [], (tag) => match(tag, NAME)), release),
				(a, b) => b.time - a.time);

			return found;
		}
	},

	release_sync: on_repository({
		call: () => detached('orbyt-sync', 'orbyt-sync')
	}),

	// orbyt-update checks the image before it writes it; -n starts the new slot
	// without the settings.
	release_upgrade: on_repository({
		args: { keep: true },
		call: (request) => current()
			? detached(`orbyt-update${request.args.keep === false ? ' -n' : ''}`, 'orbyt-update')
			: { error: 'none' }
	})
};
