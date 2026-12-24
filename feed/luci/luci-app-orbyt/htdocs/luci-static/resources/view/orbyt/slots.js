'use strict';
'require form';
'require view';
'require page';

// System → Boot slots (web-pages D5, web-redesign D5): the A/B state as orbyt-slot
// status shows it, the two slots, with the manual switch on the one that does not
// run, and the health check's time limits.

const call = page.operations('luci.orbyt', {
	slots: [],
	slot_switch: []
}, {
	unknown: _('The U-Boot environment cannot be read: the slot cannot be switched.')
});

// slotName(slot): a slot's name as the page writes it.
function slotName(slot) {
	return slot ? slot.toUpperCase() : '?';
}

// summary(state): what the slots' state means for the next boot.
function summary(state) {
	const running = slotName(state.slot), other = slotName(state.other);

	if (state.unreadable != null)
		return page.summary('bad', _('The slots cannot be read'));

	switch (state.state) {
	case 'confirmed':
		return state.health?.result == 'fail'
			? page.summary('warn', _('Slot %s runs, and its last health check failed').format(running), _('The slot was confirmed before and stays; the checks that failed are named below.'))
			: page.summary('good', _('Slot %s runs, confirmed').format(running), _('The router starts from it until an upgrade or a switch.'));
	case 'trial':
		return page.summary('warn', _('Slot %s is on trial, boot %d of %d').format(running, state.boot, state.bootlimit), _('The health check confirms it; after the last boot without that, the router goes back to slot %s by itself.').format(other));
	case 'fallback':
		return page.summary('warn', _('Slot %s runs because slot %s did not boot').format(running, other), _('The next start tries slot %s first again. An upgrade writes it anew.').format(other));
	default:
		return page.summary('bad', _('Slot %s runs; whether it is confirmed is unknown').format(running), _('The U-Boot environment cannot be read, so the slot cannot be switched.'));
	}
}

// health(checked): the last health check's result and time.
function health(checked) {
	if (!checked)
		return page.label('busy', _('Pending'));

	return page.line([
		checked.result == 'pass' ? page.label('good', _('Passed')) : page.label('bad', _('Failed')),
		page.time(checked.time)
	]);
}

function handleSwitch(state) {
	page.ask(_('Switch to slot %s?').format(slotName(state.other)), [
		E('p', {}, [ _('The router reboots into slot %s, on trial. The health check confirms it; if three boots in a row go unconfirmed, the router goes back to slot %s by itself.').format(slotName(state.other), slotName(state.slot)) ])
	], _('Switch and reboot'), () => call.slot_switch().then(() =>
		page.rebooting(_('The router is rebooting into slot %s. This page reloads once it is back.').format(slotName(state.other)))));
}

// slot(name, state): a slot's card: what it is for, and the switch on the one
// that does not run.
function slot(name, state) {
	const title = _('Slot %s').format(slotName(name));

	if (name == state.slot)
		return {
			title,
			label: page.label('good', _('Running')),
			tone: 'good',
			contents: E('p', {}, [ _('The system in use. Nothing writes it while it runs.') ])
		};

	return {
		title,
		label: page.label('', _('Standby')),
		contents: E('p', {}, [ _('The next upgrade writes it. A switch boots what it holds, on trial: for example to go back to the previous version.') ]),
		buttons: [ page.button('negative', _('Switch to slot %s…').format(slotName(name)), () => handleSwitch(state), state.state == 'unknown') ]
	};
}

return view.extend({
	load() {
		return call.slots();
	},

	render(state) {
		const m = new form.Map('orbyt-ab', _('Boot slots'),
			_('The router keeps two systems, in the slots A and B, so that an upgrade never touches the one that runs.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				state.unreadable != null ? E('pre', {}, [ state.unreadable ]) : [
					page.cards([ state.slot, state.other ].sort().map((name) => slot(name, state))),
					page.facts([
						[ _('Last health check'), health(state.health) ],
						[ _('Failed checks'), state.health?.failed?.length ? state.health.failed.join(', ') : null ]
					])
				],
				page.log(state.log)
			]
		});

		page.follow(call.slots, [ shown ], state);

		const time = (section, name, title, description, datatype, placeholder) => {
			const o = section.option(form.Value, name, title, description);

			o.datatype = datatype;
			o.placeholder = placeholder;
			o.rmempty = false;
		};

		const check = m.section(form.NamedSection, 'healthcheck', 'healthcheck', _('Health check'),
			_('How long the health check may take after a boot before it decides, in seconds.'));

		time(check, 'total', _('Total time'), _('The time all checks together may take before the boot counts as failed.'), 'range(30,3600)', '300');
		time(check, 'interval', _('Interval'), _('The time between two rounds of checks.'), 'range(1,300)', '10');
		time(check, 'timeout', _('Time per check'), _('The time one check may take before it counts as failed.'), 'range(1,300)', '30');

		const trial = m.section(form.NamedSection, 'trial', 'trial', _('Trial boot'));

		time(trial, 'deadline', _('Deadline'), _('Seconds from the kernel\'s start by which the health check must have decided a trial boot; a trial still undecided then reboots, and the reboot counts toward going back.'), 'range(60,7200)', '900');

		return m.render();
	}
});
