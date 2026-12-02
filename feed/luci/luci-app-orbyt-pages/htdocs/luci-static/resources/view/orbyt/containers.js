'use strict';
'require form';
'require ui';
'require view';
'require orbyt.page as page';

// Services → Containers (web-pages D5): the Pods declared on the data disk and
// those podman runs, started, stopped and restarted, their logs and their
// declarations, which the configuration push writes and the page only shows
// (web-pages D6).

const pods = page.operation('pods');
const pod = page.operation('pod', [ 'name', 'action' ]);
const podLogs = page.operation('pod_logs', [ 'name' ]);
const declaration = page.operation('pod_declaration', [ 'name' ]);
const apply = page.operation('pods_apply');

const FAILURES = {
	unmounted: _('The data disk is not mounted: the Pods need it.'),
	pod: _('There is no such Pod.'),
	running: _('The declarations are being played already.')
};

// The tone of a Pod's or a container's state, as podman names it.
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

function handleAction(name, action, said) {
	return pod(name, action).then((result) => page.done(result, said, FAILURES));
}

function handleApply() {
	return apply().then((result) => page.done(result, _('The declarations are being played.'), FAILURES));
}

function handleLogs(name) {
	return podLogs(name).then((result) => {
		if (!page.done(result, null, FAILURES))
			return;

		ui.showModal(_('Logs of %s').format(name), [
			E('pre', {}, [ result.logs || _('No output.') ]),
			E('div', { 'class': 'right' }, [ E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Close') ]) ])
		]);
	});
}

function handleDeclaration(name) {
	return declaration(name).then((result) => {
		if (!page.done(result, null, FAILURES))
			return;

		ui.showModal(_('Declaration of %s').format(name), [
			E('p', {}, [ _('The configuration push writes the declarations, from the private configuration repository (pods/%s.yaml); change them there and push.').format(name) ]),
			E('pre', {}, [ result.declaration ?? '' ]),
			result.options ? E('p', {}, [ _('Options of podman kube play:'), ' ', E('code', {}, [ result.options.trim() ]) ]) : '',
			E('div', { 'class': 'right' }, [ E('button', { 'class': 'cbi-button', 'click': ui.hideModal }, [ _('Close') ]) ])
		]);
	});
}

function podRow(found) {
	const running = (found.state ?? '').toLowerCase() == 'running';
	const buttons = [];

	if (found.state) {
		buttons.push(running
			? page.button('negative', _('Stop'), () => handleAction(found.name, 'stop', _('%s is stopping.').format(found.name)))
			: page.button('positive', _('Start'), () => handleAction(found.name, 'start', _('%s is starting.').format(found.name))));
		buttons.push(page.button('action', _('Restart'), () => handleAction(found.name, 'restart', _('%s is restarting.').format(found.name))));
		buttons.push(page.button('neutral', _('Logs'), () => handleLogs(found.name)));
	}

	if (found.declared)
		buttons.push(page.button('neutral', _('Declaration'), () => handleDeclaration(found.name)));

	return [
		E('strong', {}, [ found.name ]),
		stateLabel(found.state),
		page.list(found.containers.map((container) => E('span', {}, [
			container.name, ' ', stateLabel(container.state), E('br'), E('small', {}, [ container.image ])
		]))),
		page.list(found.addresses),
		E('span', {}, buttons.flatMap((button) => [ button, ' ' ]))
	];
}

return view.extend({
	load() {
		return pods();
	},

	render(state) {
		const m = new form.JSONMap({}, _('Containers'),
			_('Apps run as Pods of containers, each declared on the data disk in /mnt/data/containers/pods and played once the disk is mounted. The configuration push writes the declarations; this page starts and stops the Pods and shows them.'));

		const shown = m.section(page.Panel, _('Pods'), null, (state) => state.mounted ? [
			page.table([ _('Pod'), _('State'), _('Containers'), _('Address'), '' ], state.pods.map(podRow), _('No Pod is declared.')),
			state.log?.length ? page.rows([ [ _('Recent messages'), page.log(state.log) ] ]) : ''
		] : [
			page.label('warn', _('The data disk is not mounted: the Pods need it.'))
		]);

		const operations = m.section(page.Panel, _('Operations'), null, (state) => [
			page.action(_('Declarations'), [
				page.button('action', state.applying ? _('Playing…') : _('Play the declarations'), handleApply, !state.mounted || state.applying)
			], _('Plays each declaration that changed since it was last played, and starts the Pods of the others, as the data disk\'s mount does.'))
		]);

		shown.update(state);
		operations.update(state);
		page.follow(pods, [ shown, operations ]);

		return m.render();
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
