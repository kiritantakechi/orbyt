// push.services.network: the network's interfaces, the WAN up before what is
// pushed after it.
'use strict';

import { failed, run, ubus_call, within } from 'push.shell';
import { uci_service } from 'push.uci';

// Seconds the WAN has to come up in after the network's push.
const WAN_WAIT = 60;

// online(): wait until the WAN is up, for at most WAN_WAIT: a new PPPoE account
// dials once the network's push is in, and the services pushed after it reach
// the internet through it. A WAN that stays down is said, and fails nothing:
// the network came back (first-push D2). A router without a WAN that starts on
// its own has none to wait for.
function online() {
	let up = within(WAN_WAIT, () => {
		let wan = ubus_call('network.interface.wan', 'status');

		return !wan?.autostart || wan.up;
	});

	if (!up)
		failed(`network: the WAN is not up after ${WAN_WAIT} s; a service pushed after it that needs the` +
			' internet may not come back');
}

export default {
	...uci_service('network'),
	reload: () => run('/etc/init.d/network reload'),
	back: () => ubus_call('network.interface.lan', 'status')?.up == true,
	pushed: online
};
