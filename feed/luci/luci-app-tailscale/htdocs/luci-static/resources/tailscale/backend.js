'use strict';
'require baseclass';
'require page';

// tailscale.backend: the operations of the luci.tailscale rpcd backend, and what
// the page says when one is refused. set and derp_set take the settings to
// change; the others stay as they are.

return baseclass.extend(page.operations('luci.tailscale', {
	status: [],
	login: [ 'server', 'key' ],
	logout: [],
	up: [],
	down: [],
	set: [ 'settings' ],
	derp_set: [ 'settings' ],
	derp_restart: []
}, {
	stopped: _('tailscaled is not running.'),
	logged_in: _('The node is logged in already.'),
	logged_out: _('The node is not logged in.'),
	running: _('The node is logging out.'),
	login: _('The control server or the auth key is not valid.'),
	settings: _('The settings are not valid.'),
	relay_port: _('The port of Peer Relay is not available.'),
	set: _('Tailscale refused the settings.'),
	up: _('The node did not connect.'),
	down: _('The node did not disconnect.'),
	derp_settings: _('The DERP server cannot use these settings.'),
	derp_set: _('The settings are saved, but the DERP server does not run with them.'),
	derp_restart: _('The DERP server did not restart.')
}));
