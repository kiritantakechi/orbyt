'use strict';
'require form';
'require view';
'require page';

// Services → Containers (web-pages D5, web-redesign D5): the Pods declared on the
// data disk and those podman runs, each with its start, stop and restart, its logs
// and its declaration, which the configuration push writes and the page only shows
// (web-pages D6).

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

// running(state): whether a Pod's or a container's state, as podman names it, is
// that of one that runs.
function running(state) {
	return (state ?? '').toLowerCase() == 'running';
}

// stateLabel(state): such a state in its tone.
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

// handlePod(operation, name, said): start, stop or restart a Pod.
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

// summary(state): how many of the Pods run.
function summary(state) {
	const up = state.pods.filter((pod) => running(pod.state)).length;
	const buttons = [ page.button('action', _('Play the declarations'), handleApply, state.applying) ];

	if (!state.mounted)
		return page.summary('warn', _('No Pod runs'), [
			_('The Pods are on the data disk, which is not mounted.'), ' ',
			E('a', { 'href': L.url('admin/services/orbyt-disk') }, [ _('Data disk') ])
		]);

	if (state.applying)
		return page.summary('busy', _('The declarations are being played'), _('Each that changed since it was last played is played anew, and the Pods of the others start.'), buttons);

	if (!state.pods.length)
		return page.summary(null, _('No Pod is declared'), _('The configuration push writes the declarations to /mnt/data/containers/pods.'), buttons);

	return page.summary(up == state.pods.length ? 'good' : 'warn', _('%d of %d Pods run').format(up, state.pods.length),
		_('The Pods start once the data disk is mounted. A play starts those that do not run and plays anew what changed.'), buttons);
}

// pod(found): a Pod's card: its addresses and its containers, and what podman
// and its declaration allow.
function pod(found) {
	const { name, state } = found;
	const buttons = [];

	if (state)
		buttons.push(running(state)
			? page.button('negative', _('Stop'), () => handlePod(call.pod_stop, name, _('%s is stopping.').format(name)))
			: page.button('positive', _('Start'), () => handlePod(call.pod_start, name, _('%s is starting.').format(name))),
		page.button('action', _('Restart'), () => handlePod(call.pod_restart, name, _('%s is restarting.').format(name))),
		page.button('neutral', _('Logs'), () => handleLogs(name)));

	if (found.declared)
		buttons.push(page.button('neutral', _('Declaration'), () => handleDeclaration(name)));

	return {
		title: name,
		label: stateLabel(state),
		contents: page.facts([
			[ _('Address'), found.addresses.length ? page.list(found.addresses) : null, true ],
			[ _('Containers'), found.containers.length ? page.list(found.containers.map((container) => [
				page.line([ container.name, stateLabel(container.state) ]), E('small', {}, [ container.image ])
			])) : null, true ]
		]),
		buttons
	};
}

return view.extend({
	load() {
		return call.pods();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Containers'),
			_('Apps run as Pods of containers. The configuration push writes their declarations; this page starts and stops them.'));

		const shown = m.section(page.Panel, {
			draw: (state) => [
				summary(state),
				state.pods.length ? page.cards(state.pods.map(pod)) : '',
				page.log(state.log)
			]
		});

		page.follow(call.pods, [ shown ], state);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
