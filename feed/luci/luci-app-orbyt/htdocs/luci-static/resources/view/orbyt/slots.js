'use strict';
'require form';
'require view';
'require orbyt.page as page';

// System → Boot slots (web-pages D5): the A/B state as orbyt-slot status shows
// it, the manual switch, and the health check's time limits.

const call = page.operations({
	slots: [],
	slot_switch: []
});

const FAILURES = {
	unknown: _('The U-Boot environment cannot be read: the slot cannot be switched.')
};

// slotName(slot): a slot's name as the page writes it.
function slotName(slot) {
	return slot ? slot.toUpperCase() : '?';
}

function condition(state) {
	switch (state.state) {
	case 'confirmed':
		return page.label('good', _('Confirmed'));
	case 'trial':
		return page.label('warn', _('On trial, boot %d of %d').format(state.boot, state.bootlimit));
	default:
		return page.label('bad', _('Unknown: the U-Boot environment cannot be read'));
	}
}

function health(checked) {
	if (!checked)
		return page.label('busy', _('Pending'));

	return E('span', {}, [
		checked.result == 'pass' ? page.label('good', _('Passed')) : page.label('bad', _('Failed')),
		' ', page.time(checked.time),
		checked.failed?.length ? E('div', {}, [ _('Failed checks: %s').format(checked.failed.join(', ')) ]) : ''
	]);
}

function handleSwitch(state) {
	page.ask(_('Switch to slot %s?').format(slotName(state.other)), [
		E('p', {}, [ _('The router reboots into slot %s, on trial. The health check confirms it; if three boots in a row go unconfirmed, the router goes back to slot %s by itself.').format(slotName(state.other), slotName(state.slot)) ])
	], _('Switch and reboot'), () => call.slot_switch().then((result) => {
		if (page.done(result, null, FAILURES))
			page.rebooting(_('The router is rebooting into slot %s. This page reloads once it is back.').format(slotName(state.other)));
	}));
}

return view.extend({
	load() {
		return call.slots();
	},

	render(state) {
		const m = new form.Map('orbyt-ab', _('Boot slots'),
			_('The router has two slots for its system, A and B. An upgrade writes the slot that is not running and boots it on trial; the health check confirms it, or the router goes back to the other slot.'));

		const shown = m.section(page.Panel, _('State'), null, (state) => state.error ? [
			page.rows([ [ _('State'), page.label('bad', _('The slots cannot be read.')) ] ]),
			E('pre', {}, [ state.output ?? '' ])
		] : [
			page.rows([
				[ _('Running slot'), slotName(state.slot) ],
				[ _('State'), condition(state) ],
				[ _('Last health check'), health(state.health) ]
			]),
			page.messages(state.log)
		]);

		const operations = m.section(page.Panel, _('Operations'), null, (state) => [
			page.action(_('Switch slot'), [
				page.button('negative', _('Switch to slot %s…').format(slotName(state.other)), () => handleSwitch(state), state.error || state.state == 'unknown')
			], _('Boots the other slot on trial, as orbyt-slot switch does: for example to go back to the previous version.'))
		]);

		page.follow(call.slots, [ shown, operations ], state);

		let s = m.section(form.NamedSection, 'healthcheck', 'healthcheck', _('Health check'),
			_('How long the health check may take after a boot before it decides, in seconds.'));

		let o = s.option(form.Value, 'total', _('Total time'), _('The time all checks together may take before the boot counts as failed.'));
		o.datatype = 'range(30,3600)';
		o.placeholder = '300';
		o.rmempty = false;

		o = s.option(form.Value, 'interval', _('Interval'), _('The time between two rounds of checks.'));
		o.datatype = 'range(1,300)';
		o.placeholder = '10';
		o.rmempty = false;

		o = s.option(form.Value, 'timeout', _('Time per check'), _('The time one check may take before it counts as failed.'));
		o.datatype = 'range(1,300)';
		o.placeholder = '30';
		o.rmempty = false;

		s = m.section(form.NamedSection, 'trial', 'trial', _('Trial boot'));

		o = s.option(form.Value, 'deadline', _('Deadline'), _('Seconds from the kernel\'s start by which the health check must have decided a trial boot; a trial still undecided then reboots, and the reboot counts toward going back.'));
		o.datatype = 'range(60,7200)';
		o.placeholder = '900';
		o.rmempty = false;

		return m.render();
	}
});
