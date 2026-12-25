# Design

## Context

Seven readings of the repository, each of one area with the upstream sources it stands on, looked for sequences rather than states: what a power cut, a late or missing WAN, a crash, a lost connection or an odd input leaves behind. Each finding was checked against the code, and reproduced where that needed no router. This change repairs what held. Nothing is released, so any structure may change.

## Goals / Non-Goals

**Goals:**
- A failure stays where it happens: it costs its own part and is said, and the next try starts from a known state.
- The LAN keeps its addresses, its names and its way out whatever the proxy, the NAT or the WAN does.
- A check passes only when what it stands for holds.

**Non-Goals:**
- The security survey of 2026-12-13, which the owner decided to leave as it is.
- Behavior the specifications chose: einat's IPv4 alone, IPv4 alone for containers and VPNs.

## Decisions

### D1. The environment names a slot that boots

U-Boot falls back to the other slot when a confirmed slot's kernel does not load, and saves nothing, so the environment goes on naming a slot that did not boot. The running system says so: `orbyt-slot status`, the web page and the log name the slot that U-Boot will try first and that it did not boot. An upgrade then writes that very slot, so before its first write it makes the running slot the confirmed boot slot, whatever the environment says, and stops if it cannot: a write cut short leaves the environment naming a slot that is whole.

The health check does not make the running slot the boot slot by itself. One misread of an SD card would then turn the router back to its older release and the settings of its time for good, where a restart brings the newer ones back.

### D2. An upgrade's configuration is never in one place only

The configuration's backup waits on the boot partition of the new slot. Its first boot copies it to the overlay, has the copy written to the disk, and only then removes the backup, which also stays while the overlay is one in RAM. An overlay that cannot be mounted ends in a RAM overlay, as one that cannot be pivoted to does, so that the router still has its LAN; the health check refuses a trial whose settings live in RAM (D3).

### D3. The health check asks for what a LAN needs

Besides ubus, the LAN's address, SSH and the web server, a slot is confirmed only with an overlay on a disk, a firewall ruleset loaded, and dnsmasq listening on the LAN. Each service is asked for only while it is enabled, at boot and in its configuration, so an administrator's choice never fails an upgrade, and a proxy backend only while it is the proxy's. A service that is enabled with a configuration that cannot be read, or that has none of its sections, fails. None of it needs the WAN.

### D4. A backend starts without the WAN

sing-box ends at its start when it cannot fetch a remote rule-set it has no copy of. Every remote rule-set therefore names an initial copy, an empty rule-set of the package: sing-box starts at once, its rule matches nothing until the list arrives, as honk's does, and the list is fetched in the background. sing-box waits a day after a failed fetch as after a good one, so a patch has it try a failed one again within a minute.

An engine that fetched the lists itself would write them to the boot disk and could not go through the group that `[geodata] via` names, which is how they arrive where GitHub does not.

### D5. What einat translates skips masquerade

The exemption from masquerade was a rule for the zone `wan`, there as long as procd listed einat's instance. It is now a table of einat's wrapper, there while einat runs: a nat chain ahead of the firewall's translates what leaves by einat's device to the address it has, and once one chain has translated, the kernel asks no other. The table goes with einat however einat ends, without a reload of the firewall, and it never held for another device of the zone. A stop of the firewall emptied the whole ruleset, einat's table and podman's with it, which only a restart of einat and of the Pods would have made again: a patch has it take its own table alone, as its restart and its reload do. The rule that accepts what einat marks is still the instance's, and goes with it: procd said nothing of a rule that an instance lost as it restarted, as when einat is configured to mark nothing, and a patch has it say so. einat ends when it cannot attach to a device that is there, instead of running on beside it.

A mark on einat's traffic, for a firewall rule to exempt, would take one of the few bits that the proxy, the VPNs and einat share, and two places to keep in step. A change to procd that hides the data of instances that do not run would reload the whole firewall at every crash and every respawn.

### D6. A server that cannot answer says so

dnsmasq asks the proxy's DNS first and its next server when the first answers REFUSED or SERVFAIL. A port that nothing listens on answers with an ICMP error that dnsmasq reads and drops, so each new name cost the client its own timeout, 5 s with glibc: a patch takes that error for a server that refused. sing-box answered a lookup that failed with silence: a patch has it answer SERVFAIL. When no server is left, the client gets the last one's refusal, where dnsmasq said nothing. A slow answer is still waited for, so no query goes to the ISP's resolver because the proxy took long.

### D7. The proxy converges

Both backends and einat are respawned without end, since procd's default gives a daemon up for good after six short runs. A backend's stop returns once its instance is gone, so that the next backend finds the ports and the tables free. A reload hands a running backend its configuration only when its files differ, by procd's own comparison, so that whoever may have changed something asks for a reload without looking: sing-box's ends the proxied connections. A backend that procd waits to start again counts as running, so a reload in that pause reaches it too. A configuration the backend refuses leaves it running. A switch of the backend is a state to reach, not steps to take: whatever backend is not the proxy's ends stopped and disabled, and the proxy's is as on as the proxy was, so a switch cut short is finished by the next.

No rendering waits for another. An update has the backend's init script check what it rendered, for which procd's lock on the service is taken, and a reload renders while it holds that lock: with a lock on the configuration's directory as well, an update and a reload at the same moment waited for each other for good, and every later start with them. Each rendering is therefore written to a temporary file of its own, checked, and renamed. An older one may land last, and does not stay: whoever changes the model asks for a reload, an update and a switch do so at their end, and a reload renders anew. A run that is killed leaves its temporary file, which holds credentials; the next removes it. honk's service made its directory of all that lay beside the configuration, where such files come and go: it takes the configuration alone, which includes no other.

### D8. An MPTCP client is not made to wait

sing-box's redirect drops the SYN of a connection that asks for MPTCP, and the client falls back to TCP after 3 s. The option is taken off the LAN's SYNs before sing-box sees them, which is what a server without MPTCP amounts to.

### D9. The engine reads with one deadline

The engine is a command, not a daemon: it runs without the asynchronous runtime, whose probe of io_uring interrupted the first blocking read of every run. A fetch has one deadline from its first lookup to the last byte, from which every read takes its time; an interrupted read goes on; a resolver's late answer to the first query is still an answer. A truncated answer is asked for again over TCP, and both address families are tried.

### D10. A node is parsed or left out

What a backend refuses its whole configuration for is parsed into a type as the node is rendered: a REALITY key and short ID, a UUID, a key of the cipher's length, a closed list of options, a path that decodes. A node that has none of the kind is left out with its reason, and one that only spells it otherwise is written the backend's way. What links commonly ask for and honk drops with a line in its own log, or dials as another protocol, is left out by the engine too, so that the log and the page name it with the others. A share link is one of a closed list of schemes, so an answer that lists none keeps the last good copy.

honk knows a node by what it dials and refused a list with two alike: a patch has it keep the first and say so. The engine gives it one node for links that differ in their names alone, by the last name: a provider's notes, such as the traffic left, copy a node's link and come before the nodes.

The rendered configuration does not go through an upgrade, since it is derived from the model and the subscriptions' copies, which do. With nodes left out one by one, all that keeps a kept model from rendering is a key the new release no longer takes. Its trial then fails the health check and the router goes back, which a configuration of the old release, run by the new one's backend, would hide.

### D11. A push the router finishes by itself

The router's half of a push runs apart from the SSH session that started it, holds a lock, writes what it says to a file and owns its directory. The workstation follows it over connections of their own. A service that came back waits for the workstation's confirmation, which arrives over a new connection and so proves that the router can be reached; without it within a minute the service's files are put back and the push ends. What a service had is recorded with what it did not have, so nothing is removed because a copy is missing.

The record is on the router's disk, in `/etc/orbyt-push`, before the service changes and until the workstation has confirmed it: in RAM it would go with a power cut or a restart, which would leave the router for good with a configuration that nobody could reach it with. Beside it is the push's program, which `/etc/rc.d/S01orbyt-push`, there as long as the record, has put the files back before any service starts. The Pods' declarations lie on the data disk, which is mounted later: their record stays, and the next push puts them back, as it does after a push that was killed.

A connection that is lost is tried again for twenty minutes, longer than the router needs to put back a push that cut it off, and a push to another LAN address goes on at the one `--new-host` names. A push is named by the checksum of its upload, which every command that follows or ends it repeats, so none reaches the push of another workstation. The workstation confirms by reading: each new connection says how much of the router's log has arrived.

### D12. What leaves the repository leaves the router

The push records the share users and the Pods it made and removes those that are no longer in the repository, the last one included. A service that a template switches off may stop. A uci template is a batch of commands, from which no removal can be derived, so docs/ops.md says how a section goes.

### D13. A Pod is recorded once it runs

`orbyt-containers` pulls the images of a changed declaration first, while the old Pod runs, forgets what it had recorded, replaces the Pod, and records it once it was made. A push applies the Pods in the foreground and leaves unchanged ones running. A Pod that could not be made, as at a boot before the WAN, is tried again with a growing pause while the disk is mounted. A stop of the service ends that run first, between two of podman's commands, and then stops the Pods: the other way round, the run would start one behind the stop, or leave one half started.

### D14. The daemons outlive their input

A message that cannot be decoded costs the call or the packet that carried it, never the daemon. The announced addresses are those that stay: IPv4 and the ULA, never an address of the provider's prefix, for whose change netifd sends no event. The instance names its device, so a bridge made anew starts it anew. The router keeps its mDNS name unless another host defends it, and waits instead of ending when no name is free.

### D15. The terminal's flow is acknowledged by position

`ping` carries the position the terminal's output has reached, and a page acknowledges it once it has drawn what came before, so output lost with a connection does not hold the window. Input is sent as base64 of its bytes, as output is, so a NUL and a legacy mouse report arrive.

### D16. The web interface never waits for a command

rpcd serves one call at a time and the web server waits for rpcd, so a backend's command that takes a second stops every page. `luci.page` therefore runs each call in a process beside rpcd and answers when it ends. A call for what runs already takes that run's answer, so a command that hangs does so once, however often a page asks. rpcd's own 30 seconds are the limit: what may take longer runs detached, and the page follows its state.

An upgrade holds a lock until the router goes down, so `orbyt-update` ends by itself only where the upgrade failed. `sysupgrade`'s status tells that only where it is 1, its own refusal: procd gives its place to the upgrade without an answer, so a request to it ends when `ubus` has waited 30 seconds or when the upgrade kills it, and the image in memory stays. The page shows an upgrade that runs, refuses a sync and a second upgrade meanwhile, and says at once when one ended without a reboot. The upgrade checks the image itself, so the page has no check of its own before it, and `orbyt-update -T` reads the image where it lies instead of copying it into memory.

A page is drawn without its state and then follows it, so one whose first reading fails says so and reads again. After a reboot, the router no longer knows the page's session, which lived in its memory: that alone tells the page to load again, as a slow answer during an upgrade says nothing.

### D17. The carried patches hold in sequences

A mapping on the UPnP page is named by protocol and external port, which is how miniupnpd keeps it, and miniupnpd takes the lease of that port alone out of its file. ksmbd's service resets the server only when its configuration changed, and stops it through procd. miniupnpd's firewall include leaves the restart to procd, since fw4 holds its lock while the include runs. A service that waits for a mount sets its triggers before it looks, so a mount in between is not missed. uhttpd looks again once it has made its self-signed pair, and keeps a certificate that came meanwhile.

### D18. On ingress, what redirects comes last

qosify's ingress classifier ends the chain with a redirect while the ingress is shaped. It is then a filter under `clsact`, which the kernel runs after every tcx program, and hides no packet from einat's or honk's programs, whichever of the three starts or restarts last. honk attaching its WAN ingress program first in the chain would hold for honk alone, and put it before einat's.

### D19. An oops after boot restarts the router

A kernel oops in process context kills a task with the locks it holds, and the router goes on half dead with procd feeding the watchdog. `kernel.panic_on_oops` is set with the other sysctls at boot, and `kernel.panic`, which base-files sets there to 3 s, then restarts the router. Built into the kernel, a driver's oops at probe that is survivable today would keep a board from booting at all.

### D20. The build refuses what it passed over

An upgrade image without metadata stops the signing. The factory image, in which nothing on a router reads a signature, is vouched for by the signed manifest, and the installation guide verifies it. A kernel module package in the image whose kernel symbols are all off stops the build, and the release's repository leaves such modules out. The release is signed by the apk that indexed it: the signing tools' pins are held to the packages of them in the tree. Every pin is in the weekly report or Dependabot's. A publish that has begun is not cancelled, and a release's tag comes from its build, not from the day it is published. What the tests take that no binary cache holds, their signing tools beside the emulator, is built once per run: every system test job fetched the ten sources of these tools before, so that one refused download ended a suite before its first test.

The tests are held to what they claim. Every suite runs in both orders, first to last in a build's run and last to first in the weekly one, so a test that needs what another left fails in one of them; a run of each test alone would take a boot for each. Every file that a document, a spec or the register of scenarios verified elsewhere names has to exist.

## Risks / Trade-offs

- More patches to upstream programs (dnsmasq, einat, fstools, honk, miniupnpd, sing-box) → each is small, says in `docs/patches.md` how it was seen to work, and is written for upstream.
- The confirmation puts back a push that moves the router's LAN address unless the workstation follows it there → `config-push --new-host` names the new address, and docs/ops.md says what the workstation needs to reach it.
- The system tests of this change run only in CI → what can run without a router runs in unit tests.
