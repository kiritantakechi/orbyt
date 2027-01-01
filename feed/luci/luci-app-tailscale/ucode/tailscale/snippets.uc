// luci.tailscale.snippets: what an administrator gives the tailnet's control
// server before the peers use the router's relays.
'use strict';

import { UNNAMED_HOSTNAME } from 'tailscale.derp';

// relay_grant(self): render the policy that lets every peer relay through the
// node self, or return null for a node without an address.
export function relay_grant(self) {
	let address = self?.addresses?.[0];

	return address
		? join('\n', [
			'{',
			'  "grants": [',
			'    {',
			'      "src": ["*"],',
			`      "dst": ["${address}"],`,
			'      "app": { "tailscale.com/cap/relay": [] }',
			'    }',
			'  ]',
			'}'
		])
		: null;
}

// fields(object): render object's scalars as YAML in Headscale's spelling, the
// keys in lower case; a JSON scalar is one of YAML's too.
function fields(object) {
	return map(keys(object), (key) => `${lc(key)}: ${sprintf('%J', object[key])}`);
}

// derp_map(config, served, wan): render the DERP server's region for Tailscale's
// policy file (JSON) and for Headscale's DERP map (YAML), or return null while
// nothing is served or nobody could dial it. A server without a hostname goes by
// the WAN's addresses, none telling clients not to look one up.
export function derp_map(config, served, wan) {
	let unnamed = served?.hostname == UNNAMED_HOSTNAME;

	if (!served || (unnamed && !wan.ipv4 && !wan.ipv6))
		return null;

	let id = config.region_id;
	let region = { RegionID: id, RegionCode: config.region_code, RegionName: config.region_name };
	let node = {
		Name: `${id}a`,
		RegionID: id,
		HostName: served.hostname,
		...(unnamed ? { IPv4: wan.ipv4 ?? 'none', IPv6: wan.ipv6 ?? 'none' } : {}),
		STUNPort: served.stun_port ?? -1,
		DERPPort: served.port,
		...(served.pinned ? { CertName: `sha256-raw:${served.sha256}` } : {})
	};

	return {
		tailscale: sprintf('%.2J', { derpMap: { Regions: { [`${id}`]: { ...region, Nodes: [ node ] } } } }),
		headscale: join('\n', [
			'regions:',
			`  ${id}:`,
			...map(fields(region), (field) => `    ${field}`),
			'    nodes:',
			...map(fields(node), (field, i) => `      ${i ? ' ' : '-'} ${field}`)
		])
	};
}
