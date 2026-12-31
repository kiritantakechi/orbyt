// luci.tailscale.derp: local DERP and STUN relay server status, configuration
// validation, Dual-Mode TLS staging, service lifecycle controls, and dynamic
// WAN firewall reconciliation.
'use strict';

import { readfile } from 'fs';
import { LOG_LINES, answered, logged, parsed, run, running } from 'luci.page';
import { DEFAULTS, DERPER_STATE, build_snippets, effective_hostname, reserved_ports, validate_derp } from 'tailscale.relay';
import { connect } from 'ubus';
import { cursor } from 'uci';

const TAG = 'derper';
const SERVICE = '/etc/init.d/derper';
const PREPARE = '/usr/libexec/orbyt-derper-prepare';
const FIREWALL = '/usr/libexec/orbyt-tailscale-firewall';

// flag(value, fallback): coerce a UCI boolean string or default value to bool.
function flag(value, fallback) {
	if (value == null)
		return fallback === true || fallback == '1';

	return value === true || value == '1';
}

// system_hostname(uci): resolve the router's configured system hostname.
function system_hostname(uci) {
	let found = null;

	uci.foreach('system', 'system', (section) => {
		if (!found && length(section.hostname ?? ''))
			found = section.hostname;
	});

	return found || trim(readfile('/proc/sys/kernel/hostname') ?? '') || 'orbyt';
}

// global_ipv6(address): return whether address is a global unicast IPv6 address,
// excluding unspecified, loopback, link-local (fe80::/10), ULA (fc00::/7), and multicast.
function global_ipv6(address) {
	let bytes = type(address) == 'string' ? iptoarr(address) : null;

	if (length(bytes) != 16)
		return false;

	return bytes[0] != 0 && bytes[0] != 0xff &&
		(bytes[0] & 0xfe) != 0xfc &&
		!(bytes[0] == 0xfe && (bytes[1] & 0xc0) == 0x80);
}

// wan_addresses(): read live WAN IPv4 and global WAN IPv6 addresses via ubus.
function wan_addresses() {
	let connection = connect();
	let wan4 = connection?.call('network.interface.wan', 'status');
	let wan6 = connection?.call('network.interface.wan6', 'status');

	connection?.disconnect();

	let ipv4 = wan4?.['ipv4-address']?.[0]?.address ?? null;
	let candidates = [ ...(wan6?.['ipv6-address'] ?? []), ...(wan4?.['ipv6-address'] ?? []) ];
	let ipv6 = filter(map(candidates, (entry) => entry?.address), global_ipv6)[0] ?? null;

	return { ipv4, ipv6 };
}

// read_config(uci): read normalized DERP configuration from /etc/config/derper.
function read_config(uci) {
	let raw = uci.get_all('derper', 'config') ?? {};
	let configured_hostname = raw.hostname ?? DEFAULTS?.hostname ?? '';
	let sys = system_hostname(uci);

	return {
		enabled: flag(raw.enabled, DEFAULTS?.enabled ?? false),
		hostname: effective_hostname(configured_hostname, sys),
		configured_hostname,
		port: +(raw.port ?? DEFAULTS?.port ?? 8443),
		stun: flag(raw.stun, DEFAULTS?.stun ?? true),
		stun_port: +(raw.stun_port ?? DEFAULTS?.stun_port ?? 3478),
		verify_clients: flag(raw.verify_clients, DEFAULTS?.verify_clients ?? true),
		region_id: +(raw.region_id ?? DEFAULTS?.region_id ?? 900),
		region_code: raw.region_code ?? DEFAULTS?.region_code ?? 'orbyt',
		region_name: raw.region_name ?? DEFAULTS?.region_name ?? 'Orbyt'
	};
}

// write_config(uci, cfg): stage and commit DERP settings to /etc/config/derper.
function write_config(uci, cfg) {
	uci.set('derper', 'config', 'derper');
	uci.set('derper', 'config', 'enabled', cfg.enabled ? '1' : '0');
	uci.set('derper', 'config', 'hostname', cfg.hostname);
	uci.set('derper', 'config', 'port', `${cfg.port}`);
	uci.set('derper', 'config', 'stun', cfg.stun ? '1' : '0');
	uci.set('derper', 'config', 'stun_port', `${cfg.stun_port}`);
	uci.set('derper', 'config', 'verify_clients', cfg.verify_clients ? '1' : '0');
	uci.set('derper', 'config', 'region_id', `${cfg.region_id}`);
	uci.set('derper', 'config', 'region_code', cfg.region_code);
	uci.set('derper', 'config', 'region_name', cfg.region_name);

	return uci.commit('derper') == true;
}

// derp_status(): report DERP service state, staged TLS certificate metadata,
// live WAN addresses, control-plane configuration snippets, and recent logs.
export function derp_status() {
	let current = read_config(cursor());
	let state = parsed(readfile(DERPER_STATE));

	if (type(state) != 'object' || (state.hostname && state.hostname != current.hostname))
		state = null;

	let wan = wan_addresses();
	let cfg = {
		enabled: current.enabled,
		hostname: current.configured_hostname,
		configured_hostname: current.configured_hostname,
		port: current.port,
		stun: current.stun,
		stun_port: current.stun_port,
		verify_clients: current.verify_clients,
		region_id: current.region_id,
		region_code: current.region_code,
		region_name: current.region_name
	};

	return {
		enabled: current.enabled,
		running: running(TAG),
		hostname: current.hostname,
		configured_hostname: current.configured_hostname,
		port: current.port,
		stun: current.stun,
		stun_port: current.stun_port,
		verify_clients: current.verify_clients,
		region_id: current.region_id,
		region_code: current.region_code,
		region_name: current.region_name,
		mode: state?.mode ?? null,
		cert_name: state?.cert_name ?? null,
		sha256: state?.sha256 ?? null,
		not_after: state?.not_after ?? null,
		wan,
		snippets: build_snippets(cfg, state, wan),
		log: logged(LOG_LINES, TAG)
	};
}

// derp_set(request): validate and commit DERP settings, prepare TLS certificates
// (rolling back UCI on preparation failure), manage derper service state, and
// reconcile dynamic WAN firewall sets.
export function derp_set(request) {
	let args = request?.args ?? {};

	if (('enabled' in args && type(args.enabled) != 'bool') ||
		('hostname' in args && type(args.hostname) != 'string') ||
		('port' in args && type(args.port) != 'int') ||
		('stun' in args && type(args.stun) != 'bool') ||
		('stun_port' in args && type(args.stun_port) != 'int') ||
		('verify_clients' in args && type(args.verify_clients) != 'bool') ||
		('region_id' in args && type(args.region_id) != 'int') ||
		('region_code' in args && type(args.region_code) != 'string') ||
		('region_name' in args && type(args.region_name) != 'string'))
		return { error: 'settings' };

	let uci = cursor();
	let previous = read_config(uci);
	let snapshot = {
		enabled: previous.enabled,
		hostname: previous.configured_hostname,
		port: previous.port,
		stun: previous.stun,
		stun_port: previous.stun_port,
		verify_clients: previous.verify_clients,
		region_id: previous.region_id,
		region_code: previous.region_code,
		region_name: previous.region_name
	};
	let cfg = {
		enabled: args.enabled ?? snapshot.enabled,
		hostname: args.hostname ?? snapshot.hostname,
		port: args.port ?? snapshot.port,
		stun: args.stun ?? snapshot.stun,
		stun_port: args.stun_port ?? snapshot.stun_port,
		verify_clients: args.verify_clients ?? snapshot.verify_clients,
		region_id: args.region_id ?? snapshot.region_id,
		region_code: args.region_code ?? snapshot.region_code,
		region_name: args.region_name ?? snapshot.region_name
	};
	let checked = validate_derp(cfg, reserved_ports({ exclude_derper: true }));

	if (!checked?.ok)
		return { error: checked?.field in [ 'port', 'stun_port' ] ? 'derp_port' : 'settings', output: checked?.error ?? '' };

	if (!write_config(uci, checked.config))
		return { error: 'derp_set' };

	if (checked.config.enabled) {
		let prepared = run(PREPARE);

		if (prepared.status != 0) {
			write_config(cursor(), snapshot);
			run(FIREWALL);

			return { error: 'derp_set', output: prepared.output };
		}

		let started = run(`${SERVICE} enable && ${SERVICE} restart`);

		run(FIREWALL);

		return answered(started, 'derp_set');
	}

	let reloaded = run(`${SERVICE} enable && ${SERVICE} reload`);

	run(FIREWALL);

	return answered(reloaded, 'derp_set');
}

// derp_restart(): restart an enabled DERP server and reconcile dynamic WAN sets.
export function derp_restart() {
	if (!read_config(cursor()).enabled)
		return { error: 'derp_disabled' };

	let restarted = run(`${SERVICE} restart`);

	run(FIREWALL);

	return answered(restarted, 'derp_restart');
}
