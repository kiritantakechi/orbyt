'use strict';
'require form';
'require page';
'require tailscale.derp as derp';
'require tailscale.node as node';
'require tailscale.settings as settings';
'require view';

// VPN → Tailscale: local node status, interactive link or auth-key login,
// logout, connect/disconnect actions, tailnet peer directory, native DERP
// relay status and copyable configuration snippets, and tabbed node, peer-relay,
// and DERP server settings.

const call = page.operations('luci.tailscale', {
	status: [],
	login: [ 'server', 'key' ],
	logout: [],
	up: [],
	down: [],
	set: [ 'hostname', 'routes', 'exit_node', 'accept_routes', 'relay_port', 'relay_endpoints' ],
	derp_set: [ 'enabled', 'hostname', 'port', 'stun', 'stun_port', 'verify_clients', 'region_id', 'region_code', 'region_name' ],
	derp_restart: []
}, {
	stopped: _('tailscaled is not running.'),
	logged_in: _('The node is logged in already.'),
	logged_out: _('The node is not logged in.'),
	running: _('The node is logging out.'),
	login: _('The control server or the auth key is not valid.'),
	settings: _('The settings are not valid.'),
	relay_port: _('The peer-relay UDP port is not available.'),
	set: _('Tailscale refused the settings.'),
	up: _('The node did not connect.'),
	down: _('The node did not disconnect.'),
	derp_port: _('The DERP or STUN port is not available.'),
	derp_set: _('The DERP server settings could not be applied.'),
	derp_disabled: _('The DERP server is disabled.'),
	derp_restart: _('The DERP server did not restart.')
});

return view.extend({
	render() {
		const m = new form.JSONMap({}, _('Tailscale'),
			_('Tailscale connects the router to a tailnet, a private network of your devices; the router can be their way into the LAN and out to the internet.'));

		const [ shown, peers ] = node.sections(m, call);
		const relay = derp.section(m, call);
		const configured = settings.build(call);

		// Reload when daemon availability or authentication state transitions so
		// the settings form reflects the post-transition preferences.
		const reload = {
			update(state) {
				this.first ??= state;

				if (state.running != this.first.running || state.logged_in != this.first.logged_in)
					window.location.reload();
			}
		};

		page.follow(call.status, [ shown, peers, relay, reload, configured ]);

		return Promise.all([ m.render(), configured.node ]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
