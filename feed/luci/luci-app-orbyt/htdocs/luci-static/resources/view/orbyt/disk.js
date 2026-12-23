'use strict';
'require form';
'require view';
'require page';

// Services → Data disk (web-pages D5, web-redesign D5): the data disk and how full
// it is; the USB disks, one set up as the data disk or an existing one taken in;
// the snapshots, and one now.

const call = page.operations('luci.orbyt', {
	disk: [],
	disk_snapshot: [],
	disk_init: [ 'device', 'confirm' ],
	disk_adopt: [ 'device' ]
}, {
	unmounted: _('The data disk is not mounted.'),
	mounted: _('A data disk is mounted already.'),
	disk: _('That is not one of the USB disks.'),
	confirm: _('The name typed is not the disk\'s; nothing was erased.'),
	running: _('A disk is being set up or taken in already.'),
	snapshot: _('The snapshots could not be taken.')
});

// snapshotTime(name): a snapshot's name, 20261202T031700Z, as a moment; a dash
// for none.
function snapshotTime(name) {
	if (!name)
		return '-';

	const at = name.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/);

	return at ? new Date(Date.UTC(at[1], at[2] - 1, at[3], at[4], at[5], at[6])).toLocaleString() : name;
}

function handleSnapshot() {
	return call.disk_snapshot().then(() => page.done(_('Snapshots taken.')));
}

function handleInit(target) {
	const typed = page.input('text', target.device);

	page.ask(_('Erase %s?').format(target.device), [
		E('p', {}, [ _('Everything on %s (%s, %s) is erased. It becomes the data disk: a btrfs filesystem with the subvolumes for the containers, downloads, shares and logs, mounted at /mnt/data, and the services that wait for it start.').format(target.device, target.model || '?', target.size) ]),
		E('p', {}, [ _('Type the disk\'s full name, %s, to go on:').format(target.device) ]),
		typed
	], _('Erase and set up'), () => call.disk_init(target.device, typed.value).then(() => page.done(_('The disk is being set up.'))),
	() => typed.value == target.device);
}

function handleAdopt(target) {
	return call.disk_adopt(target.device).then(() => page.done(_('The disk is being taken in.')));
}

// summary(state): whether there is a data disk, and what follows where there is
// none.
function summary(state) {
	if (state.mounted)
		return page.summary('good', _('The data disk is mounted'), _('%s, at /mnt/data').format(state.device));

	return state.busy
		? page.summary('busy', _('A disk is being set up'), _('The services that wait for the data disk start once it is mounted.'))
		: page.summary('warn', _('No data disk is mounted'), _('The router routes as before; the containers, the file shares and the persistent log wait for a disk.'));
}

// disk(target, state): a USB disk's card: what is on it, and what the page can
// make of it while there is no data disk.
function disk(target, state) {
	const found = target.filesystems.map((fs) => '%s: %s%s'.format(fs.device, fs.type, fs.label ? ` (${fs.label})` : ''));
	const buttons = target.adoptable
		? [ page.button('action important', _('Take in'), () => handleAdopt(target), state.busy) ]
		: [ page.button('negative', _('Set up…'), () => handleInit(target), state.busy) ];

	return {
		title: target.model || target.device,
		label: target.data ? page.label('good', _('The data disk')) : null,
		tone: target.data ? 'good' : null,
		contents: page.facts([
			[ _('Device'), target.device ],
			[ _('Size'), target.size ],
			[ _('Filesystems'), page.list(found.length ? found : [ _('None') ]), true ]
		]),
		buttons: state.mounted ? [] : buttons
	};
}

return view.extend({
	load() {
		return call.disk();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Data disk'),
			_('A USB SSD for what writes a lot: the containers, downloads, the file shares and the persistent log.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				state.mounted ? page.meter(state.size - state.free, state.size) : '',
				page.facts([
					[ _('Available'), page.bytes(state.available) ],
					[ _('Subvolumes'), state.mounted ? state.subvolumes.join(', ') : null ],
					[ _('UUID'), state.uuid ? E('code', {}, [ state.uuid ]) : null, true ]
				]),
				page.log(state.log)
			]
		});

		const disks = m.section(page.Panel, {
			title: _('USB disks'),
			description: _('A disk set up here is erased and becomes the data disk. A disk that already holds a data disk, from another router or before a reset, is taken in as it is.'),
			draw: (state) => page.cards(state.disks.map((target) => disk(target, state)), _('No USB disk is plugged in.'))
		});

		const snapshots = m.section(page.Panel, {
			title: _('Snapshots'),
			description: _('Every day at 03:17 the router takes a read-only snapshot of the containers and the shares, and keeps those of the last seven days. A file comes back by copying it out of a snapshot, under /mnt/data/.snapshots.'),
			buttons: (state) => [ page.button('action', _('Take snapshots now'), handleSnapshot, !state.mounted) ],
			draw: (state) => page.table([ _('Subvolume'), _('Snapshots'), _('Newest'), _('Oldest') ], Object.entries(state.snapshots).map(([ of, taken ]) =>
				[ E('strong', {}, [ of ]), String(taken.length), snapshotTime(taken.at(0)), snapshotTime(taken.at(-1)) ]),
			state.mounted ? _('No snapshot yet.') : _('Snapshots need the data disk.'))
		});

		page.follow(call.disk, [ shown, disks, snapshots ], state);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
