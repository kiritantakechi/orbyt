'use strict';
'require form';
'require view';
'require orbyt.page as page';

// System → Release updates (web-pages D5): the running system and the sync,
// then the releases the local repository on the data disk keeps; a sync now,
// an upgrade to the current release; the channel and how many releases to
// keep.

const call = page.operations({
	releases: [],
	release_sync: [],
	release_check: [],
	release_upgrade: [ 'keep' ]
});

// Where the router answers after an upgrade without its settings: the image's
// LAN address and its name there (config/system.seed, 90-orbyt-defaults).
const DEFAULT_HOSTS = [ '10.0.0.1', 'orbyt.internal' ];

const FAILURES = {
	unmounted: _('The data disk is not mounted: there is no local repository.'),
	running: _('A sync is running already.'),
	none: _('The local repository has no current release.'),
	check: _('The upgrade image did not pass its check; nothing was written.')
};

function handleSync() {
	return call.release_sync().then((result) => page.done(result, _('The sync has started.'), FAILURES));
}

function handleUpgrade(state) {
	return call.release_check().then((checked) => {
		if (!page.done(checked, null, FAILURES))
			return;

		const keep = E('input', { 'type': 'checkbox', 'checked': '' });

		page.ask(_('Upgrade to %s?').format(state.current), [
			E('p', {}, [ _('The router writes release %s to the slot that is not running, then reboots into it on trial. The health check confirms it; if three boots in a row go unconfirmed, the router goes back to the running system.').format(state.current) ]),
			E('p', {}, [ E('label', {}, [ keep, ' ', _('Keep the settings') ]) ]),
			E('p', {}, [ _('Without them, the router comes back with the image\'s defaults, at %s.').format(DEFAULT_HOSTS[0]) ])
		], _('Upgrade and reboot'), () => call.release_upgrade(keep.checked).then((result) => {
			if (page.done(result, null, FAILURES))
				page.rebooting(_('The router is writing the upgrade and will reboot. Do not power it off. This page reloads once it is back.'),
					keep.checked ? [] : DEFAULT_HOSTS);
		}));
	});
}

// syncState(state): a sync running, or none since the boot; a sync's last
// messages are under the state.
function syncState(state) {
	if (state.syncing)
		return page.label('busy', _('Syncing'));

	return state.synced ? null : E('em', {}, [ _('No sync since the last boot.') ]);
}

return view.extend({
	load() {
		return call.releases();
	},

	render(state) {
		const m = new form.Map('orbyt-sync', _('Release updates'),
			_('The router keeps the newest releases of its channel in a local repository on the data disk, synced daily through the proxy, and upgrades from it. Packages install from it as well.'));

		const shown = m.section(page.Panel, _('State'), null, (state) => [
			page.rows([
				[ _('Running system'), [ state.system.name, state.system.build ].filter((part) => part).join(' / ') ],
				[ _('Device'), state.device ],
				[ _('Release channel'), state.channel == 'candidate' ? _('Candidates and stable releases') : _('Stable releases') ],
				[ _('Local repository'), state.mounted ? page.label('good', _('On the data disk')) : page.label('warn', _('None: the data disk is not mounted')) ],
				[ _('Current release'), state.mounted ? (state.current ?? E('em', {}, [ _('None yet') ])) : null ],
				[ _('Sync'), syncState(state) ]
			]),
			page.messages(state.log)
		]);

		const kept = m.section(page.Panel, _('Local repository'), null, (state) => [
			page.table([ _('Release'), _('Build'), _('Current since') ], state.mounted ? state.releases.map((release) => [
				release.tag == state.current ? E('span', {}, [ E('strong', {}, [ release.tag ]), ' ', page.label('good', _('Current')) ]) : release.tag,
				E('code', {}, [ release.commit?.substring(0, 12) ?? '-' ]),
				page.time(release.time) ?? '-'
			]) : [], state.mounted ? _('No release has been synced yet.') : FAILURES.unmounted)
		]);

		const operations = m.section(page.Panel, _('Operations'), null, (state) => [
			page.action(_('Sync'), [
				page.button('action', _('Sync now'), handleSync, !state.mounted || state.syncing)
			], _('Fetches the newest release of the channel and makes it current once its signature and files are verified, as the daily sync does.')),
			page.action(_('Upgrade'), [
				page.button('negative', _('Upgrade to the current release…'), () => handleUpgrade(state), !state.current || state.syncing)
			], _('Writes the current release to the slot that is not running and boots it on trial, as orbyt-update does.'))
		]);

		page.follow(call.releases, [ shown, kept, operations ], state);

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
