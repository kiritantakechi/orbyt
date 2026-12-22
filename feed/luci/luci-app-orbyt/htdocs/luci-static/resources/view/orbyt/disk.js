'use strict';
'require form';
'require view';
'require page';

// Services → Data disk (web-pages D5): the data disk, its use and its
// subvolumes, their snapshots, and the USB disks, one set up as the data disk
// or an existing one taken in; a snapshot now.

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

function diskRows(state) {
	return state.disks.map((target) => {
		const own = target.filesystems.map((fs) => '%s: %s%s'.format(fs.device, fs.type, fs.label ? ` (${fs.label})` : ''));
		const buttons = [];

		if (target.data)
			buttons.push(page.label('good', _('The data disk')));
		else if (!state.mounted && target.adoptable)
			buttons.push(page.button('action', _('Take in'), () => handleAdopt(target), state.busy));
		else if (!state.mounted)
			buttons.push(page.button('negative', _('Set up…'), () => handleInit(target), state.busy));

		return [ target.device, target.size, target.model || '-', page.list(own.length ? own : [ _('None') ]), page.buttons(buttons) ];
	});
}

return view.extend({
	load() {
		return call.disk();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Data disk'),
			_('A USB SSD holds what writes a lot: the containers, downloads, the file shares and the persistent log. Without it the router routes as before, and the services that need it wait for it.'));

		const shown = m.section(page.Panel, _('State'), (state) => [
			page.rows([
				[ _('Data disk'), state.mounted ? page.label('good', _('Mounted at /mnt/data')) : page.label('warn', state.busy ? _('Being set up') : _('Not mounted')) ],
				[ _('Device'), state.device ],
				[ _('UUID'), state.uuid ? E('code', {}, [ state.uuid ]) : null ],
				[ _('Size'), page.bytes(state.size) ],
				[ _('Used'), state.mounted ? _('%s (%d%%)').format(page.bytes(state.size - state.free), Math.round(100 * (state.size - state.free) / state.size)) : null ],
				[ _('Available'), page.bytes(state.available) ],
				[ _('Subvolumes'), state.mounted ? state.subvolumes.join(', ') : null ]
			]),
			page.messages(state.log)
		]);

		const snapshots = m.section(page.Panel, _('Snapshots'), (state) => [
			page.table([ _('Subvolume'), _('Snapshots'), _('Newest'), _('Oldest') ], state.mounted ? Object.entries(state.snapshots).map(([ of, taken ]) =>
				[ of, String(taken.length), snapshotTime(taken.at(0)), snapshotTime(taken.at(-1)) ]) : [],
			state.mounted ? _('No snapshot yet.') : _('Snapshots need the data disk.'))
		], _('Every day at 03:17 the router takes a read-only snapshot of the containers and the shares, and keeps those of the last seven days. A file comes back by copying it out of a snapshot, under /mnt/data/.snapshots.'));

		const disks = m.section(page.Panel, _('USB disks'), (state) => [
			page.table([ _('Device'), _('Size'), _('Model'), _('Filesystems'), '' ], diskRows(state), _('No USB disk is plugged in.'))
		], _('A disk set up here is erased and becomes the data disk. A disk that already holds a data disk, from another router or before a reset, is taken in as it is.'));

		const operations = m.section(page.Panel, _('Operations'), (state) => [
			page.action(_('Snapshot'), [ page.button('action', _('Take snapshots now'), handleSnapshot, !state.mounted) ],
				_('A read-only snapshot of the containers and the shares, as orbyt-snap now takes.'))
		]);

		page.follow(call.disk, [ shown, snapshots, disks, operations ], state);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
