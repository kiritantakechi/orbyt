'use strict';
'require form';
'require view';
'require page';

// Services → Containers: declared and live Podman Pods with start, stop,
// restart, log inspection, read-only declaration inspection, and full
// declaration reconciliation. Declarations are managed via config-push.

const call = page.operations('luci.orbyt', {
	pods: [],
	pod_start: [ 'name' ],
	pod_stop: [ 'name' ],
	pod_restart: [ 'name' ],
	pod_logs: [ 'name' ],
	pod_declaration: [ 'name' ],
	pods_apply: []
}, {
	unmounted: _('The data disk is not mounted: the Pods need it.'),
	pod: _('There is no such Pod.'),
	running: _('The declarations are being played already.')
});

// running(state): return whether a Podman status string denotes a running Pod or container.
function running(state) {
	return (state ?? '').toLowerCase() == 'running';
}

// degraded(state): return whether a Podman status string denotes a Pod some of
// whose containers run while others do not.
function degraded(state) {
	return (state ?? '').toLowerCase() == 'degraded';
}

// stateLabel(state): render a localized status badge for a Pod or container state.
function stateLabel(state) {
	switch ((state ?? '').toLowerCase()) {
	case 'running':
		return page.label('good', _('Running'));
	case 'degraded':
		return page.label('warn', _('Degraded'));
	case 'created':
	case 'initialized':
		return page.label('busy', _('Created'));
	case 'exited':
	case 'stopped':
		return page.label('', _('Stopped'));
	case '':
		return page.label('warn', _('Not played'));
	default:
		return page.label('', state);
	}
}

// handlePod(operation, name, said): run a lifecycle operation on Pod name.
function handlePod(operation, name, said) {
	return operation(name).then(() => page.done(said));
}

function handleApply() {
	return call.pods_apply().then(() => page.done(_('The declarations are being played.')));
}

function handleLogs(name) {
	return call.pod_logs(name).then((found) =>
		page.show(_('Logs of %s').format(name), [ E('pre', {}, [ found.logs || _('No output.') ]) ]));
}

function handleDeclaration(name) {
	return call.pod_declaration(name).then((found) =>
		page.show(_('Declaration of %s').format(name), [
			E('p', {}, [ _('The configuration push writes the declarations, from the private configuration repository (pods/%s.yaml); change them there and push.').format(name) ]),
			E('pre', {}, [ found.declaration ?? '' ]),
			found.options ? E('p', {}, [ _('Options of podman kube play:'), ' ', E('code', {}, [ found.options.trim() ]) ]) : ''
		]));
}

// summary(state): summarize overall Pod health and reconciliation state.
function summary(state) {
	const pods = state.pods ?? [];
	const up = pods.filter((item) => running(item.state)).length;
	const buttons = [ page.button('action', _('Play the declarations'), handleApply, state.applying) ];

	if (!state.mounted)
		return page.summary('warn', _('No Pod runs'), [
			_('The Pods are on the data disk, which is not mounted.'), ' ',
			E('a', { 'href': L.url('admin/services/orbyt-disk') }, [ _('Data disk') ])
		]);

	if (state.applying)
		return page.summary('busy', _('The declarations are being played'), _('Each that changed since it was last played is played anew, and the Pods of the others start.'), buttons);

	if (!pods.length)
		return page.summary(null, _('No Pod is declared'), _('The configuration push writes the declarations to /mnt/data/containers/pods.'), buttons);

	return page.summary(up == pods.length ? 'good' : 'warn', _('%d of %d Pods run').format(up, pods.length),
		_('The Pods start once the data disk is mounted. A play starts those that do not run and plays anew what changed.'), buttons);
}

// pod(found, applying): render a Pod card with addresses, containers, and actions.
function pod(found, applying) {
	const { name, state } = found;
	const buttons = [];

	if (state && !running(state))
		buttons.push(page.button('positive', _('Start'), () => handlePod(call.pod_start, name, _('%s is starting.').format(name)), applying));

	if (running(state) || degraded(state))
		buttons.push(page.button('negative', _('Stop'), () => handlePod(call.pod_stop, name, _('%s is stopping.').format(name)), applying));

	if (state)
		buttons.push(page.button('action', _('Restart'), () => handlePod(call.pod_restart, name, _('%s is restarting.').format(name)), applying),
			page.button('neutral', _('Logs'), () => handleLogs(name)));

	if (found.declared)
		buttons.push(page.button('neutral', _('Declaration'), () => handleDeclaration(name)));

	return {
		title: name,
		label: stateLabel(state),
		contents: page.facts([
			[ _('Address'), found.addresses?.length ? page.list(found.addresses) : null, true ],
			[ _('Containers'), found.containers?.length ? page.list(found.containers.map((container) => [
				page.line([ container.name, stateLabel(container.state) ]),
				container.image ? E('small', {}, [ container.image ]) : ''
			])) : null, true ]
		]),
		buttons
	};
}

return view.extend({
	render() {
		const m = new form.JSONMap({}, _('Containers'),
			_('Apps run as Pods of containers. The configuration push writes their declarations; this page starts and stops them.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				state.pods?.length ? page.cards(state.pods.map((item) => pod(item, state.applying))) : '',
				page.log(state.log)
			]
		});

		page.follow(call.pods, [ shown ]);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
