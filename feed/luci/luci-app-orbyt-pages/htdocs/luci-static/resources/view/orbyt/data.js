'use strict';
'require form';
'require view';
'require orbyt.page as page';

// Services → Data disk (web-pages D5): the data disk, its use, its subvolumes
// and snapshots; a snapshot now; the USB disks, one set up as the data disk or
// an existing one taken in.

const disk = page.operation('disk');
const snapshot = page.operation('snapshot');
const setup = page.operation('disk_setup', [ 'device', 'confirm' ]);
const adopt = page.operation('disk_adopt', [ 'device' ]);

// The data disk's filesystem, as orbyt-data makes it.
const LABEL = 'orbytdata';

const FAILURES = {
	unmounted: _('The data disk is not mounted.'),
	mounted: _('A data disk is mounted already.'),
	disk: _('That is not one of the USB disks.'),
	confirm: _('The name typed is not the disk\'s; nothing was erased.'),
	running: _('A disk is being set up already.')
};

// holdsData(disk): whether a disk holds a data disk's filesystem.
function holdsData(disk) {
	return disk.filesystems.some((fs) => fs.device == disk.device && fs.type == 'btrfs' && fs.label == LABEL);
}

// snapshotTime(name): a snapshot's name, 20261202T031700Z, as a moment.
function snapshotTime(name) {
	const at = name.match(/^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/);

	return at ? new Date(Date.UTC(at[1], at[2] - 1, at[3], at[4], at[5], at[6])).toLocaleString() : name;
}

function handleSnapshot() {
	return snapshot().then((result) => page.done(result, _('Snapshots taken.'), FAILURES));
}

function handleSetup(target) {
	const typed = E('input', { 'type': 'text', 'class': 'cbi-input-text', 'placeholder': target.device, 'autocomplete': 'off', 'spellcheck': 'false' });

	page.ask(_('Erase %s?').format(target.device), [
		E('p', {}, [ _('Everything on %s (%s, %s) is erased. It becomes the data disk: a btrfs filesystem with the subvolumes for the containers, downloads, shares and logs, mounted at /mnt/data, and the services that wait for it start.').format(target.device, target.model || '?', target.size) ]),
		E('p', {}, [ _('Type the disk\'s full name, %s, to go on:').format(target.device) ]),
		typed
	], _('Erase and set up'), () => setup(target.device, typed.value).then((result) => page.done(result, _('The disk is being set up.'), FAILURES)),
	() => typed.value == target.device);
}

function handleAdopt(target) {
	return adopt(target.device).then((result) => page.done(result, _('The disk is being taken in.'), FAILURES));
}

function diskRows(state) {
	return state.disks.map((target) => {
		const own = target.filesystems.map((fs) => '%s: %s%s'.format(fs.device, fs.type, fs.label ? ` (${fs.label})` : ''));
		const buttons = [];

		if (target.data)
			buttons.push(page.label('good', _('The data disk')));
		else if (!state.mounted && holdsData(target))
			buttons.push(page.button('action', _('Take in'), () => handleAdopt(target), state.busy));
		else if (!state.mounted)
			buttons.push(page.button('negative', _('Set up…'), () => handleSetup(target), state.busy));

		return [ target.device, target.size, target.model || '-', page.list(own.length ? own : [ _('None') ]), E('span', {}, buttons) ];
	});
}

return view.extend({
	load() {
		return disk();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Data disk'),
			_('A USB SSD holds what writes a lot: the containers, downloads, the file shares and the persistent log. Without it the router routes as before, and the services that need it wait for it.'));

		const shown = m.section(page.Panel, _('State'), null, (state) => [
			page.rows([
				[ _('Data disk'), state.mounted ? page.label('good', _('Mounted at /mnt/data')) : page.label('warn', state.busy ? _('Being set up') : _('Not mounted')) ],
				[ _('Device'), state.device ],
				[ _('UUID'), state.uuid ? E('code', {}, [ state.uuid ]) : null ],
				[ _('Size'), page.bytes(state.size) ],
				[ _('Used'), state.mounted ? _('%s (%d%%)').format(page.bytes(state.size - state.free), Math.round(100 * (state.size - state.free) / state.size)) : null ],
				[ _('Available'), page.bytes(state.available) ],
				[ _('Subvolumes'), state.mounted ? state.subvolumes.join(', ') : null ],
				[ _('Recent messages'), state.log?.length ? page.log(state.log) : null ]
			])
		]);

		const snapshots = m.section(page.Panel, _('Snapshots'),
			_('Every day at 03:17 the router takes a read-only snapshot of the containers and the shares, and keeps those of the last seven days. A file comes back by copying it out of a snapshot, under /mnt/data/.snapshots.'),
			(state) => state.mounted ? [
				page.table([ _('Subvolume'), _('Snapshots'), _('Newest'), _('Oldest') ], Object.keys(state.snapshots).map((of) => {
					const taken = state.snapshots[of];

					return [ of, String(taken.length), taken.length ? snapshotTime(taken[0]) : '-', taken.length ? snapshotTime(taken[taken.length - 1]) : '-' ];
				}), _('No snapshot yet.')),
				page.action(_('Snapshot'), [ page.button('action', _('Take snapshots now'), handleSnapshot) ],
					_('A read-only snapshot of the containers and the shares, as orbyt-snap now takes.'))
			] : [ E('em', {}, [ _('Snapshots need the data disk.') ]) ]);

		const disks = m.section(page.Panel, _('USB disks'),
			_('A disk set up here is erased and becomes the data disk. A disk that already holds a data disk, from another router or before a reset, is taken in as it is.'),
			(state) => [
				page.table([ _('Device'), _('Size'), _('Model'), _('Filesystems'), '' ], diskRows(state), _('No USB disk is plugged in.'))
			]);

		[ shown, snapshots, disks ].forEach((panel) => panel.update(state));
		page.follow(disk, [ shown, snapshots, disks ]);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
