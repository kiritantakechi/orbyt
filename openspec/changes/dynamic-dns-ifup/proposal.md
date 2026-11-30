# Proposal

## Why

The release verification of the stack that brought dynamic DNS failed on the R4S (build 46311665624, main at 811edcf, 2026-11-30): after a redial, the A record did not hold the WAN's new address within a minute (`services/test_dynamic_dns.py`, two tests, the second a consequence of the first). The same tests passed on both emulated boards locally and on the R6S in the same run.

The cause is in ddns-scripts' hotplug script, and it is no matter of the test's time alone:

- The script stops a service's updater on its interface's `ifdown` and starts it on `ifup`, with `/etc/init.d/ddns start <section>`. A start of an instance that runs with an unchanged definition does nothing: procd leaves it as it is.
- netifd keeps one pending hotplug event for an interface (`interface-event.c`: "An interface can only have one event in the queue"). While the scripts of another interface's event run, an `ifdown` of the WAN that is still pending is overwritten by the `ifup` behind it, and the scripts see the `ifup` alone.
- A redial takes a few seconds from the WAN's going down to its coming up. When the scripts for the event before it take longer (the IPv6 interface's `ifdown` comes first; the firewall's, the accounting's and the port mapper's scripts run for each event), the updater is neither stopped nor started: it sleeps on, and the record keeps the old address until the updater's next check, ten minutes by default.

Seen 2026-11-30 on the emulated R4S under a CI runner's load (four cores, loaded): 72 s after the WAN came up, the A service's log ended at the wait it began before the redial, with no stop and no start in it, while the AAAA service's log held both; and with the image as it is, the script run for an `ifup` of the WAN alone left the A service's updater as it was (tasks 1.2).

Any router is exposed once its hotplug scripts take longer than its redial; the stack's later changes added three such scripts.

## What Changes

- **ddns-scripts' hotplug script restarts a service's updater on its interface's `ifup`** instead of starting it (a patch to the packages feed, `Upstream-Status: Pending`, written up in `docs/patches.md`; nothing is submitted upstream): an `ifup` says the interface is up now, whatever reached the script before it.
- **A scenario of services/dynamic-dns** for an `ifup` with no `ifdown` before it, and its test, which runs the script as netifd does then.
- **The dynamic DNS tests report each service's log** when a record does not reach the address they wait for: the release verification's failure showed none of it.
- **dynamic-dns' design said the WAN's IPv6 address stays through a redial.** It does not: the address is formed from the session's interface identifier, which pppd negotiates anew. The record followed it in every run that delivered the IPv6 interface's `ifdown`; this change's design records the correction.

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `services/dynamic-dns`: the requirement "Updates when the address changes" gains the scenario "An ifup with no ifdown before it".

## Impact

- `patches/packages/0035`: ddns-scripts' `files/etc/hotplug.d/iface/ddns` and the package's release; its write-up in `docs/patches.md`.
- Tests: `tests/services/test_dynamic_dns.py` (the new scenario; the log in the waits' reports) and `tests/orbyt_tests/services/ddns.py`.
- The image: ddns-scripts is packed again on both boards; nothing else changes.
- CI: the release verification runs again on main once this change has landed; its run is recorded for this change and for the six of the stack (`docs/ci.md`).
