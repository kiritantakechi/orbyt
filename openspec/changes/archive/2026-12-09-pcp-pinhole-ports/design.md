# Design

## Context

- Port mapping is miniupnpd 2.3.11 (nftables), with `--igd2 --ipv6`; the package's configuration keeps `igdv1`, whose description leaves the IPv6 firewall service out, so PCP is how a host asks for a pinhole. `AddPinhole`, still answered at its control URL, refuses a port below 1024.
- `96-orbyt-port-mapping` writes the IPv4 rules: public ports from 1024 up, outside einat's range. miniupnpd's rules hold IPv4 addresses and masks; `pcpserver.c` says IPv6 permissions would need them rewritten to be family-neutral.
- An IPv6 pinhole opens a port of the host's own address: no address is shared, so einat's range has no meaning there, and the low ports are the one limit that carries over.

## Goals / Non-Goals

**Goals:**
- A host opens the same ports by asking over IPv6 as over IPv4, below einat's range aside.

**Non-Goals:**
- Family-neutral permission rules: a larger change of miniupnpd, for a limit that is one comparison.
- IGD2's pinholes: left out of the description with `igdv1`, and they refuse low ports already.

## Decisions

### D1. The limit where IGD2 has it

The package patch refuses, in `CreatePCPMap_FW()`, an internal port below 1024 with `NOT_AUTHORIZED`, as `PinholeVerification()` refuses it for `AddPinhole`. A wildcard port (0) is below it too. A patch of miniupnpd, meant for upstream, rather than a firewall rule of Orbyt's: the daemon is what answers the host, and a rule would let it answer success for a port that stays closed.

Alternatives considered: matching the IPv4 rules against IPv6 requests with address 0.0.0.0 (it would apply einat's range, meaningless there, and depend on the rules' order); a firewall rule dropping forwarded IPv6 to low ports (the host is told yes).

## Risks / Trade-offs

- [A program that relied on a low IPv6 port by PCP] → it is refused, as it is by UPnP and over IPv4; the administrator opens such a port with a firewall rule.
