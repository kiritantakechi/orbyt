# network/qos Specification

## Purpose
Shape WAN upload traffic on `pppoe-wan` with `cake` and `qosify` DSCP classification while leaving WAN ingress unshaped by default so kernel software flowtable acceleration remains active.

## Requirements

### Requirement: Shape upload only
Under default firmware configuration, `pppoe-wan` egress SHALL be shaped by `cake` at the configured upload rate with PPPoE framing-overhead compensation. WAN ingress MUST remain unshaped by default with zero `ifb` devices created, since `qosify` learns DNS classifications without requiring an `ifb` redirect.

#### Scenario: Inspect queueing disciplines
- **WHEN** active qdiscs on `pppoe-wan` and system network interfaces are inspected
- **THEN** `pppoe-wan`'s root egress qdisc is `cake` running at the configured bandwidth and zero `ifb` interfaces exist

### Requirement: Fair sharing across internal hosts
Even with `einat` performing WAN SNAT, `cake` SHALL enforce per-internal-host upload fairness across LAN clients.

#### Scenario: Two hosts upload at full speed
- **WHEN** two LAN hosts saturate WAN upload concurrently for 60 seconds
- **THEN** their sustained average upload throughputs differ by no more than `20%`

### Requirement: DSCP classification
`qosify` SHALL classify outbound flows into `cake`'s `diffserv4` priority tins based on port rules, learned DNS domain patterns, and bulk-flow heuristics.

#### Scenario: Classify into the voice tin
- **WHEN** an outbound flow matches a `qosify` rule targeting the `voice` class
- **THEN** `cake` tin statistics record that flow's packets entering the `Voice` tin

#### Scenario: Classify by DNS name
- **WHEN** a rule maps a DNS pattern to `voice`, a LAN client resolves a matching hostname via the router, and opens a connection to the returned IP
- **THEN** `cake` tin statistics record the resulting flow entering the `Voice` tin

### Requirement: Recovery after redial
Following a PPPoE redial or WAN interface recreation, `cake` shaping and `qosify` eBPF classification SHALL reattach automatically within 60 seconds.

#### Scenario: PPPoE redial
- **WHEN** the PPPoE WAN session disconnects and reconnects
- **THEN** both `cake` and the `qosify` classifier reappear on `pppoe-wan` within 60 seconds

### Requirement: Ingress shaping when configured
Whenever `qosify` UCI configuration explicitly enables ingress shaping on an interface, `qosify` SHALL create a dedicated `ifb` device, redirect ingress packets to it, and attach `cake` there. The `ifb` name SHALL derive deterministically from the target device name alone, stay within Linux's `IFNAMSIZ` limit regardless of source name length, match `qosify` status output, and be deleted automatically when ingress shaping is disabled.

#### Scenario: Enable ingress shaping
- **WHEN** WAN ingress shaping is enabled with a download bandwidth limit, a LAN client downloads data, and default configuration is subsequently restored
- **THEN** `cake` on the WAN `ifb` device meters downloaded packets while enabled, and the `ifb` device disappears once ingress shaping is disabled

#### Scenario: Ingress shaping on a device with a long name
- **WHEN** ingress shaping is enabled on a 14-character network device name and subsequently removed
- **THEN** `qosify` status reports an active `cake`-backed `ifb` device whose truncated name combines the first 2 and last 9 characters of the source device, and removing the config deletes that `ifb`

### Requirement: Configured whenever the daemon comes up
`qosify` SHALL push its active UCI configuration into the daemon immediately on every startup—at system boot, manual service start, and `procd` crash respawn—without blocking boot scripts while waiting for `ubus` readiness. Read-only service-status queries MUST NOT push or reload daemon configuration.

#### Scenario: A boot with no configuration change
- **WHEN** the router boots with persisted `qosify` settings and no post-boot UCI edits occur
- **THEN** `pppoe-wan` receives `cake` upload shaping at the configured bandwidth as soon as `qosify` initializes

#### Scenario: The daemon exits and comes back
- **WHEN** the `qosify` daemon is terminated and respawned by `procd`
- **THEN** `cake` shaping on `pppoe-wan` is restored at the configured upload rate within the recovery window

#### Scenario: A status query
- **WHEN** service status is polled via `/etc/init.d/qosify running` and `rpcd`'s service list
- **THEN** neither status check re-sends configuration to the running `qosify` daemon

### Requirement: QoS in the web interface
LuCI SHALL provide a QoS page displaying live `qosify` shaping status and per-tin traffic counters alongside UCI settings, rendering each traffic priority tin in a distinct palette color across both light and dark theme modes.

#### Scenario: The QoS page
- **WHEN** an authenticated administrator opens the LuCI QoS page while WAN upload shaping is active
- **THEN** the page reports `cake` egress shaping active on WAN matching CLI status output

#### Scenario: Classes told apart
- **WHEN** traffic-tin colors assigned by Orbyt's theme on the QoS page are compared in both light and dark modes
- **THEN** every priority class renders with a distinct color
