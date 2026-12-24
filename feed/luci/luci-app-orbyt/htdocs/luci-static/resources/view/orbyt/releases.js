'use strict';
'require form';
'require view';
'require page';

// System → Release updates (web-pages D5, web-redesign D5): the current release of
// the local repository on the data disk, with the sync and the upgrade to it; the
// releases the repository keeps; the channel and how many to keep.

// Where the router answers after an upgrade without its settings: the image's
// LAN address and its name there (config/system.seed, 90-orbyt-defaults).
const DEFAULT_HOSTS = [ '10.0.0.1', 'orbyt.internal' ];

const FAILURES = {
	unmounted: _('The data disk is not mounted: there is no local repository.'),
	syncing: _('A sync is running already.'),
	upgrading: _('An upgrade is running already.'),
	none: _('The local repository has no current release.')
};

const call = page.operations('luci.orbyt', {
	releases: [],
	release_sync: [],
	release_upgrade: [ 'keep' ]
}, FAILURES);

function handleSync() {
	return call.release_sync().then(() => page.done(_('The sync has started.')));
}

function handleUpgrade(state) {
	const keep = E('input', { 'type': 'checkbox', 'checked': '' });

	page.ask(_('Upgrade to %s?').format(state.current), [
		E('p', {}, [ _('The router checks release %s, writes it to the slot that is not running, then reboots into it on trial. The health check confirms it; if three boots in a row go unconfirmed, the router goes back to the running system.').format(state.current) ]),
		E('p', {}, [ E('label', {}, [ keep, ' ', _('Keep the settings') ]) ]),
		E('p', {}, [ _('Without them, the router comes back with the image\'s defaults, at %s.').format(DEFAULT_HOSTS[0]) ])
	], _('Upgrade and reboot'), () => call.release_upgrade(keep.checked).then(() =>
		page.rebooting(_('The router is writing the upgrade and will reboot. Do not power it off. This page reloads once it is back.'),
			call.releases, { running: (state) => state.upgrading, hosts: keep.checked ? [] : DEFAULT_HOSTS })));
}

// summary(state): the release an upgrade would install, or why there is none.
function summary(state) {
	const busy = state.syncing || state.upgrading;
	const buttons = [
		page.button('action', _('Sync now'), handleSync, !state.mounted || busy),
		page.button('action important', _('Upgrade…'), () => handleUpgrade(state), !state.current || busy)
	];

	if (!state.mounted)
		return page.summary('warn', _('No local repository'), [
			_('The releases are kept on the data disk, which is not mounted.'), ' ',
			E('a', { 'href': L.url('admin/services/orbyt-disk') }, [ _('Data disk') ])
		]);

	if (state.syncing)
		return page.summary('busy', _('Syncing'), _('The newest release of the channel becomes current once its signature and its files are verified.'), buttons);

	if (state.upgrading)
		return page.summary('busy', _('Upgrading'), _('The router writes the release to the slot that is not running, then reboots into it. Do not power it off.'), buttons);

	return state.current
		? page.summary('good', _('%s is the current release').format(state.current), _('An upgrade writes it to the slot that is not running and boots it on trial.'), buttons)
		: page.summary('warn', _('No release has been synced yet'), _('The router syncs once a day, or now.'), buttons);
}

return view.extend({
	render() {
		const m = new form.Map('orbyt-sync', _('Release updates'),
			_('The router keeps the newest releases of its channel, synced once a day through the proxy, and upgrades and installs packages from them.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				page.facts([
					[ _('Running system'), page.list([ state.system.name, state.system.build ].filter((part) => part)) ],
					[ _('Device'), state.device ],
					[ _('Release channel'), state.channel == 'candidate' ? _('Candidates and stable releases') : _('Stable releases') ],
					[ _('Last sync'), state.synced || state.syncing ? null : _('None since the last boot') ]
				]),
				page.log(state.log)
			]
		});

		const kept = m.section(page.Panel, {
			title: _('Local repository'),
			draw: (state) => page.table([ _('Release'), _('Build'), _('Current since') ], state.releases.map((release) => [
				page.line([ E('strong', {}, [ release.tag ]), release.tag == state.current ? page.label('good', _('Current')) : null ]),
				E('code', {}, [ release.commit?.substring(0, 12) ?? '-' ]),
				page.time(release.time) ?? '-'
			]), state.mounted ? _('No release has been synced yet') : FAILURES.unmounted)
		});

		page.follow(call.releases, [ shown, kept ]);

		const s = m.section(form.NamedSection, 'main', 'orbyt-sync', _('Settings'));

		s.tab('general', _('General Settings'));
		s.tab('advanced', _('Advanced Settings'));

		let o = s.taboption('general', form.ListValue, 'channel', _('Release channel'));
		o.value('stable', _('Stable releases'));
		o.value('candidate', _('Candidates and stable releases'));
		o.rmempty = false;

		o = s.taboption('general', form.Value, 'keep', _('Releases kept'), _('The newest releases stay on the data disk; older ones are deleted.'));
		o.datatype = 'range(1,10)';
		o.placeholder = '3';
		o.rmempty = false;

		o = s.taboption('advanced', form.Value, 'api', _('Releases API'), _('GitHub\'s API, or a mirror of it.'));
		o.datatype = 'string';
		o.placeholder = 'https://api.github.com';
		o.rmempty = false;
		o.validate = (section_id, value) => /^https:\/\/[^\s/]+(\/[^\s]*)?$/.test(value) || _('An address that starts with https://');

		o = s.taboption('advanced', form.Value, 'repository', _('Repository'), _('The repository whose releases are kept, as owner/name.'));
		o.placeholder = 'kiritantakechi/orbyt';
		o.rmempty = false;
		o.validate = (section_id, value) => /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(value) || _('owner/name');

		return m.render();
	}
});
