# Design

## Context

sing-box-backend gave the proxy a second backend rendered from the same model, and proxy-page a page that serves both. honk stayed the default, every suite but `proxy` ran against it, and the page marked it experimental ahead of the move. This change makes the move.

## Decisions

### D1. sing-box unless the configuration names another

`option backend 'sing-box'` in the shipped `/etc/config/orbyt-proxy`. Where the option is missing, `/lib/functions/orbyt-proxy.sh`, the engine (`Backend::DEFAULT`) and config-push (the first of `BACKENDS`) take the same one; `tests/unit/test_shared_facts.py` binds the three copies to the shipped file. Both backends still ship disabled: the push turns the selected one on (openwrt 0046).

The two have equal standing: the page's backend and view carry no experimental mark, the lists name sing-box first because it is the default, and CI runs the proxy's tests against each.

### D2. The LAN side's redirected connections let in

sing-box's auto_redirect hands sing-box the LAN side's TCP connections by redirecting them to a port of the router. After the translation they are connections to the router, and fw4 judges them in the zone they come from: `lan` accepts input; `podman`, `wg` and `tailscale` reject it, so that their devices do not reach the router's services. sing-box would add an accepting rule of its own to fw4 (`auto_redirect`'s firewall integration), which sing-box-backend turned off, since it reloads the firewall on every start (its D3). The firmware's `fw4-input.nft` had the rule for the TUN alone, and the tests that could tell ran against honk.

The rule accepts, from the devices of `ORBYT_PROXY_LAN`, TCP connections with a destination translated (`ct status dnat`). sing-box's own input chain refuses its ports to a connection it did not redirect, and a connection to the router's own ports has no translated destination, so SSH and LuCI stay closed to those zones, as services/vpn's test of the ports checks. UDP goes through the TUN, whose rule was there. `test_shared_facts` holds the rule's devices to `ORBYT_PROXY_LAN`.

### D3. Every suite against sing-box, the proxy's tests once more against honk

The harness's `Backend` gains what the tests of other capabilities asked honk's constants for: its programs on a bridge, on a device without Ethernet headers and on the WAN (none, for sing-box), and its nftables table. Those tests ask `BACKEND`, and run against either. `ORBYT_PROXY_BACKEND` is sing-box unless a suite names another. Two name honk: `proxy`, the transparent proxy, its DNS and the tc hooks' order (honk alone has programs there), and `proxy-services`, the engine, the proxy's state on the data disk and the tests in which another service meets the proxy, by their node IDs. Against honk the transparent proxy's module took 34 minutes on the emulated R4S, against sing-box 12 (run 50792415313), and on a slow runner 56 (run 50963084081): one suite of all the proxy's tests would have been the longest. A test of one backend alone keeps its `proxy_backend` marker (sing-box-backend D9).

### D4. The traffic accounting, by backend

nlbwmon reads the connection table. honk takes a proxied connection at the tc hook, before the table sees it. sing-box's redirect is a translation in that table, and its TUN is forwarded to: both are connections of the LAN device, counted once, since the proxy's own connection for them has no LAN address. Measured on the emulated router: an 8 MiB download through sing-box added 8,407,012 bytes to the device's count, and none to another. The requirement states both, with one scenario and one test for each backend. Counting honk's share waits for counting at the LAN's edge, as before.

### D5. No code for what never was released

Three paths served a router set up before the engine: a missing model as a state of its own, in which the engine did nothing and succeeded; honk's `option config_file`, from when an administrator could point honk at a file of their own; and the push's check that the router has the engine. The image ships a model, renders to one place, and has the engine; without those, `load` fails with "holds no model", honk's init names its file, and the push calls the engine.

## Risks / Trade-offs

- [sing-box has not run on the maintainer's hardware] → every suite runs against it on both emulated boards before the merge, and `orbyt-proxy use honk` goes back without a new image.
- [CI's emulated routers do not show sing-box's cost: proxied traffic, and direct traffic decided by its name, crosses its user space] → rules by address, port and process keep direct traffic in the kernel (sing-box-backend D3); throughput is measured on the hardware.
- [honk is tested by one suite, no longer by all] → that suite holds every test whose outcome depends on the backend; the others see the proxy as a service among others.
