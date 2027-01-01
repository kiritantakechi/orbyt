// tailscale.flag: UCI options that are on or off.
'use strict';

const ON = [ '1', 'on', 'true', 'yes', 'enabled' ];
const OFF = [ '0', 'off', 'false', 'no', 'disabled' ];

// flag(value): read a UCI option as config_get_bool does; return null for what
// says neither.
export function flag(value) {
	return value in ON ? true : value in OFF ? false : null;
}
