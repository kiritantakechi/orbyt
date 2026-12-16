# Design

## Context

- dnsmasq's package ships `option domain 'lan'` and `option local '/lan/'` in `/etc/config/dhcp`. Its init passes them as `--domain` and `--local`: the domain of the names it gives its DHCP hosts and of the router's own name (`expandhosts`), the domain it hands DHCP clients, the search domain of the router's own `resolv.conf`, and the one it answers from its own data alone, NXDOMAIN for any name there it does not hold.
- `lan` is not reserved. ICANN's Board reserved `internal` for private use on 2024-07-29 (resolution 2024.07.29.06, SAC113's recommendation); RFC 8375's `home.arpa` is the IETF's special-use domain for home networks.
- A uci-defaults script runs at each slot's first boot, over a configuration an upgrade carried over too. `docs/conventions.md`: a default for one option applies while the option holds its package's value, as the hostname in `89-orbyt-name` does; a batch applies once, behind a marker. general-tests D1 requires an upgraded router to end as a fresh install of the same release does, which the PR drill checks against main's build.

## Goals / Non-Goals

**Goals:**
- The LAN's names under `internal`, on a fresh router and on an upgraded one.
- A name under `internal` answered by dnsmasq alone, never asked abroad.

**Non-Goals:**
- mDNS's `.local`, under which `orbyt-discovery` announces the shares, and the hostname.
- Names outside the LAN (the certificates', the tunnel's), which the private repository holds.
- Answering the old `lan` names: a host's name under `lan` now goes to honk and fails there as any name that does not exist.

## Decisions

### D1. `internal`, while dnsmasq holds its package's `lan`

`89-orbyt-name` sets `dhcp.@dnsmasq[0].domain` to `internal` and `dhcp.@dnsmasq[0].local` to `/internal/` when the two hold `lan` and `/lan/`, and leaves both otherwise: a configuration in which either was changed holds a domain someone chose. As for the hostname, there is no marker: every slot's first boot moves a configuration still on the package's default, so an upgraded router ends on `internal` as a fresh one does (general-tests D1), and an administrator's domain survives every upgrade. The init needs nothing more: uci-defaults run before dnsmasq starts.

Alternatives considered: `home.arpa` (RFC 8375), a standard name as well, which the maintainer did not choose; a batch with a marker (the rule for one option already keeps an administrator's domain, and a marker in keep.d would add a file for no case the rule misses); a patch to dnsmasq's `dhcp.conf` (it reaches fresh configurations alone, and the options are there to set); keeping `/lan/` answered locally beside `/internal/`, so that an old name fails at the router rather than at honk (it keeps the unreserved name in the configuration, which the change takes out).

### D2. The domain's tests

The network suite names the LAN's hosts and the router under `DEFAULT_DOMAIN` (`tests/orbyt_tests/model/image.py`, beside the hostname), as services/vpn's tests do for the names a WireGuard peer and a tailnet device resolve. A name under `internal` that no host holds gets NXDOMAIN, and honk's DNS cache does not hold it. The upgrade is shown as dynamic DNS's tests show theirs: dnsmasq's file as its package ships it (`/rom/etc/config/dhcp`, `lan`), the defaults run over it, then the same with a domain an administrator set, and the router's own file put back.

## Risks / Trade-offs

- [A device that cached `lan` names, a bookmark to `orbyt.lan`, a tailnet's split DNS for `lan`] → the names fail until the device renews its lease or the name is changed; `docs/services.md` names `internal` for the tailnet. A bare host name resolves before and after, through the search domain.
- [An application that treats `internal` as its own, such as `host.docker.internal` inside Docker Desktop's containers] → those resolve in the application's own resolver, never at the router; one that asks the router gets NXDOMAIN, as it did under `lan` for a name the router did not hold.
