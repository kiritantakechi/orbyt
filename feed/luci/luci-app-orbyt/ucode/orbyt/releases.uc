// luci.orbyt.releases: System → Release updates: the running system, the local
// repository, the sync's and the upgrade's last messages; a sync, the upgrade
// image's check, the upgrade.
'use strict';

import { access, lsdir, readfile, readlink, stat } from 'fs';
import { DATA, NAME, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, answered, detached, logged, parsed, processes, run } from 'luci.page';
import { cursor } from 'uci';

const REPO = `${DATA}/repo`;
// The lock orbyt-sync takes for a sync, in memory: there from the first sync
// of this boot on, whatever the log still holds of it.
const SYNC_LOCK = '/var/lock/orbyt-sync.lock';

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
	return length(processes('orbyt-sync')) > 0;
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

	release_sync: on_disk({
		call: () => syncing() ? { error: 'running' } : detached('orbyt-sync', 'orbyt-sync')
	}),

	// orbyt-update passes its options to sysupgrade: with -T, it checks the
	// image the upgrade would write, as the upgrade checks it.
	release_check: on_disk({
		call: () => current() ? answered(run('orbyt-update -T'), 'check') : { error: 'none' }
	}),

	release_upgrade: on_disk({
		args: { keep: true },
		call: function(request) {
			if (!current())
				return { error: 'none' };

			// orbyt-update writes the image its signed manifest names, and
			// never forces it; -n starts the new slot without the settings.
			return detached(`sleep 1; orbyt-update${request.args.keep === false ? ' -n' : ''}`, 'orbyt-update');
		}
	})
};
