# Design

## Context

- ddns-scripts 2.8.5 runs one updater per enabled service under procd, an instance named after its section (`dynamic_dns_updater.sh -S <section>`). An updater checks its record as it starts, then sleeps for its check interval (ten minutes by default, five at least) before it reads its record and the interface's address again.
- The package's hotplug script (`/etc/hotplug.d/iface/95-ddns`) is what makes an updater check sooner: on `ifdown` of a service's interface it runs `/etc/init.d/ddns stop <section>`, on `ifup` `start <section>`, and on an `ifupdate` with new addresses it stops, sleeps a second ("give time to shutdown") and starts. A `start` of an instance that runs with an unchanged definition changes nothing: procd leaves the instance as it is (dynamic-dns' design relied on that for the other sections' updaters).
- netifd runs the hotplug scripts for one event at a time and keeps one pending event for an interface (`interface-event.c`, `interface_queue_event`: "An interface can only have one event in the queue and one event waiting for completion"). While another interface's event is handled, a pending `ifdown` is overwritten by an `ifup` queued behind it.
- At a redial the IPv6 interface, an alias on the WAN's device, goes down first; the WAN goes down seconds later, when pppd has ended, and comes up a few seconds after that. The scripts for the IPv6 interface's `ifdown` are the firewall's, the accounting's, the port mapper's and this one, among others.
- The release verification's failure (build 46311665624, `system-test (r4s, services)`): 60 s after the redial the A record held the old address. The job's report showed neither service's log.
- dynamic-dns' design said of the emulated ISP: "its IPv6 address comes from SLAAC on a fixed prefix and stays". The prefix stays. The address does not: its interface identifier is the one pppd negotiates for the session, new at every dial (seen in both runs' logs: the link-local address pppd reports differs from session to session, and the WAN's global address ends in it).

## Goals / Non-Goals

**Goals:**
- A service's record is checked when its interface comes up, whichever of the interface's events reached the hotplug scripts.
- The fix is in ddns-scripts' hotplug script, in a form its upstream could take, with a test that fails without it and does not depend on the emulator's speed.
- A failure of the dynamic DNS tests shows what the updaters logged.

**Non-Goals:**
- Changing netifd's queue: one pending event for an interface is its design, and a script that reads an `ifup` as "the interface is up now" needs no more.
- An updater that follows the interface's address by itself (a ubus subscription in place of the sleep): another updater, not a fix of this one.
- A shorter check interval as a net under the hotplug script: the package's floor is five minutes, and the requirement is that an update does not wait for it.

## Decisions

### D1: An ifup stops the updater before it starts it

In the hotplug script, the `ifup` of a service's interface runs `stop <section>`, sleeps a second and runs `start <section>`: what the script did for an `ifupdate` with new addresses, now for every `ifup`, and the `ifupdate` case calls the `ifup` path alone. An updater that still runs is ended and a new one checks the record at once; where none runs, the stop does nothing.

The second between stop and start is the script's own: an updater that ends removes its section's data and error files in its exit handler, and the one started after it writes the same files.

Alternatives:
- `/etc/init.d/ddns restart <section>`: stop and start with no pause between them, the pause the script already takes where it does both.
- Stopping only an updater that runs (`/etc/init.d/ddns running <section>`), to save the second where none does: one more call to procd for each service at each `ifup`, to save a second at boot.
- The pause once for all of an interface's services, as the `ifupdate` case had it: it would sleep at every `ifup` of every interface, with or without a service on it.

The cost is a second in netifd's hotplug queue for each service at its interface's `ifup`.

### D2: The test hands the script the ifup alone

The scenario's test does what netifd does when it has dropped the `ifdown`: with both updaters waiting for their next check and the A record on another address, it runs the script with `ACTION=ifup INTERFACE=wan` and waits for the record to be written. It holds that the A service's updater is a new process and the AAAA service's the same one. Without the patch the record stays as it is: the test fails when its time is up, whatever the emulator's speed.

Alternative: slowing the hotplug queue until netifd drops the event (a script that sleeps on the IPv6 interface's `ifdown`). It tests the same path through netifd's timing, and passes for the wrong reason whenever the timing differs.

The redial test stays as it is: it holds the path where every event is delivered, and under a loaded runner the other one.

### D3: The waits report the updaters' logs

`Ddns.notes` gives the records, the running updaters and the last lines of each service's log (`/var/log/ddns/<section>.log`), and every wait of the module for a record or an updater reports it when its time is up. The log holds no token (dynamic-dns D4, and its test).

### D4: Two minutes, not one

dynamic-dns gave the record a minute from the WAN's coming up. What the time has to tell apart is an update the hotplug script caused from one the updater's next check made, five minutes later at the earliest. On the emulator a minute is no margin for the first: on four loaded cores (2026-11-30) the scripts of the WAN's `ifup` ran for some twenty seconds before this one, and an updater's round, from its start to its record written, took 56 s (five requests of about six seconds each, and a process or more for every line it logs). Both scenarios say two minutes, the time the module's other waits for a record already have (`UPDATE_TIMEOUT`).

### D5: This change lands on main, and the release verification runs again

The stack's six changes are archived and on main; this change branches from main, is verified locally on both emulated boards, archived and merged, and main's run after it is the release verification of the seven. The failed run stays in `docs/ci.md` with its cause.
