// push.services.network: the network's interfaces, the WAN up before what is
// pushed after it.
'use strict';

import { failed, ubus_call, within } from 'push.shell';
import { uci_service } from 'push.uci';

// Seconds the WAN has to come up in after the network's push.
const WAN_WAIT = 60;

// online(): wait up to WAN_WAIT seconds for WAN connectivity after applying
// network changes so downstream services can reach the internet; logs a warning
// without rolling back if WAN stays down while LAN management remains up.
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
	back: () => ubus_call('network.interface.lan', 'status')?.up == true,
	finished: online
};
