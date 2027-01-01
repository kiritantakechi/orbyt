'use strict';
'require form';
'require page';
'require tailscale.backend as backend';
'require tailscale.node as node';
'require tailscale.relays as relays';
'require tailscale.settings as settings';
'require view';

// VPN → Tailscale: the router's node with its login, logout and connection, the
// tailnet's peers, what the router relays for them, and the settings of it all.

return view.extend({
	render() {
		const m = new form.JSONMap({}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet, a private network of your devices; the router can be their way into the LAN and out to the internet.'));

		const panels = [ ...node.sections(m), relays.section(m) ];
		const configured = settings.form();

		page.follow(backend.status, [ ...panels, configured ]);

		return Promise.all([ m.render(), configured.node ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
