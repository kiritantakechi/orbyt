// luci.orbyt.slots: System → Boot slots: orbyt-slot's state and its last
// messages; the switch.
'use strict';

import { LOG_LINES, detached, logged, output, parsed, run } from 'luci.page';

export const methods = {
	slots: {
		call: function() {
			let found = run('orbyt-slot status --json');
			let state = found.status == 0 ? parsed(found.output) : null;

			return state ? { ...state, log: logged(LOG_LINES, 'orbyt-slot') } : { unreadable: found.output };
		}
	},

	slot_switch: {
		call: function() {
			// The switch writes the U-Boot environment: not one that cannot
			// be read.
			if (!(parsed(output('orbyt-slot status --json'))?.state in [ 'confirmed', 'trial' ]))
				return { error: 'unknown' };

			// A moment for the answer to leave before the reboot.
			return detached('sleep 1; orbyt-slot switch', 'orbyt-slot');
		}
	}
};
