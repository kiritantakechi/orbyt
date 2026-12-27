// luci.orbyt.releases: System → Release updates backend: running firmware
// metadata, local release repository state, recent sync and upgrade syslog
// entries, on-demand repository sync, and slot upgrades.
'use strict';

import { access, lsdir, readfile, readlink, stat } from 'fs';
import { DATA, NAME, held, mounted, on_disk } from 'luci.orbyt.data';
import { LOG_LINES, detached, guarded, logged, parsed } from 'luci.page';
import { cursor } from 'uci';

const REPO = `${DATA}/repo`;
// Runtime locks held by orbyt-sync and orbyt-update; SYNC_LOCK persists in
// tmpfs after the first sync of the current boot.
const SYNC_LOCK = '/var/lock/orbyt-sync.lock';
const UPGRADE_LOCK = '/var/lock/orbyt-update.lock';

// device(): normalized OpenWrt board identifier used to select release assets.
function device() {
	return replace(trim(readfile('/tmp/sysinfo/board_name') ?? ''), ',', '_');
}

// os_release(): parse key-value pairs from /etc/os-release.
function os_release() {
	let fields = {};

	for (let line in split(readfile('/etc/os-release') ?? '', '\n')) {
		let field = match(line, /^([A-Z_]+)="?([^"]*)"?$/);

		if (field)
			fields[field[1]] = field[2];
	}

	return fields;
}

// release(tag): return metadata for a locally stored release directory.
function release(tag) {
	let directory = `${REPO}/releases/${tag}`;

	return {
		tag,
		time: stat(directory)?.mtime,
		commit: parsed(readfile(`${directory}/manifest.json`) ?? '')?.commit
	};
}

// current(): return the active release tag linked by /mnt/data/repo/current, or
// null when unset or invalid.
function current() {
	let target = readlink(`${REPO}/current`);

	return target ? match(target, /^releases\/([A-Za-z0-9][A-Za-z0-9_.-]*)$/)?.[1] ?? null : null;
}

// syncing(): return whether orbyt-sync is currently running.
function syncing() {
	return held(SYNC_LOCK);
}

// upgrading(): return whether orbyt-update is currently running.
function upgrading() {
	return held(UPGRADE_LOCK);
}

// on_repository(operation): refuse repository mutations while /mnt/data is
// unmounted or while a sync or upgrade holds its lock.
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
				synced: access(SYNC_LOCK) == true,
				log: logged(LOG_LINES, 'orbyt-sync', 'orbyt-update'),
				current: null,
				releases: []
			};

			if (!found.mounted)
				return found;

			found.current = current();
			found.releases = sort(map(filter(lsdir(`${REPO}/releases`) ?? [], (tag) => match(tag, NAME)), release),
				(a, b) => (b.time ?? 0) - (a.time ?? 0));

			return found;
		}
	},

	release_sync: on_repository({
		call: () => detached('orbyt-sync', 'orbyt-sync')
	}),

	// Verify and write the current release image to the standby slot; pass -n
	// when the administrator opts out of carrying configuration forward.
	release_upgrade: on_repository({
		args: { keep: true },
		call: (request) => current()
			? detached(`orbyt-update${request.args?.keep === false ? ' -n' : ''}`, 'orbyt-update')
			: { error: 'none' }
	})
};
