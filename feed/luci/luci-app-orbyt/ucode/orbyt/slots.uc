// luci.orbyt.slots: System → Boot slots backend: A/B slot status, recent
// orbyt-slot syslog lines, and manual standby slot switch.
'use strict';

import { LOG_LINES, detached, logged, output, parsed, run } from 'luci.page';

export const methods = {
	slots: {
		call: function() {
			let state = parsed(output('orbyt-slot status --json'));

			return type(state) == 'object' ? { ...state, log: logged(LOG_LINES, 'orbyt-slot') }
				: { unreadable: run('orbyt-slot status').output };
		}
	},

	slot_switch: {
		call: function() {
			// Switching updates the U-Boot environment; refuse if it cannot be read.
			if ((parsed(output('orbyt-slot status --json'))?.state ?? 'unknown') == 'unknown')
				return { error: 'unknown' };

			// Delay briefly so rpcd delivers the reply before the system reboots.
			return detached('sleep 1; orbyt-slot switch', 'orbyt-slot');
		}
	}
};
