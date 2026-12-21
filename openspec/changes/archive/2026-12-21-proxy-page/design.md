# Design

## Context

- proxy-engine and sing-box-backend gave the proxy one model (`/etc/orbyt-proxy/*.toml`), an engine (`orbyt-proxy`) that fetches its subscriptions and renders the selected backend's configuration, and a switch (`orbyt-proxy use`). The model comes from the configuration push (ops/config-push); the router keeps the subscriptions' copies in `/etc/orbyt-proxy-cache` and the selection in `/etc/config/orbyt-proxy`.
- The only page the proxy has is daeuniverse's luci-app-honk, from daeuniverse's OpenWrt feed (`upstream.lock`'s one `reviewed` source), with four patches of ours (`patches/daeuniverse`): it edits honk's configuration, which the engine now renders over at the next reload, and knows nothing of sing-box, the model or the switch. The feed brings nothing else the image takes: honk, doona and bpf-linker are packages of Orbyt's own feed.
- Each backend serves a web UI of its own beside its API, honk doona at `/ui/` and sing-box SagerNet's dashboard at `/dashboard/`, with the model's token.
- The image's pages follow luci-apps (firmware/web-pages): one app for each software, every part named after it, a backend in ucode under rpcd, views in LuCI's widgets, state, operations, settings in that order, every granted operation called by a test. rpcd runs a ucode backend's calls one at a time, and a page waits for an answer only so long.
- The engine's runs that write, a push's `fetch --all` and render, cron's hourly `update`, and a switch, could run at once: nothing kept them apart.

## Goals / Non-Goals

**Goals:**
- One page for the proxy, whichever backend runs it, showing what the engine knows and doing what an administrator needs on the router itself: start, stop, restart, start at boot, update now, switch.
- honk marked experimental wherever the page names it.
- Nothing secret on the page: subscriptions' addresses and share links are credentials.
- luci-app-honk and its feed gone, with their patches and the lock's `reviewed` source.

**Non-Goals:**
- Editing the model on the router: the push stays its only writer, as orbyt-config is its canonical copy.
- Choosing a group's node or testing latency: each backend's own web UI does that, and the page links it.
- Flipping the default to sing-box (after it has run on the maintainer's router).

## Decisions

### D1. One app for the proxy, in place of honk's

`feed/luci/luci-app-orbyt-proxy`, named after the engine it drives, as every app is named after its software: the menu entry `admin/services/orbyt-proxy`, titled Proxy (what it does, as qosify's is QoS), at order 60, where honk's was; the grant `luci-app-orbyt-proxy`; the backend `luci.orbyt-proxy`; the view `orbyt-proxy/orbyt-proxy`; the catalogue `orbyt-proxy`. It depends on `orbyt-proxy`, not on a backend: the engine tells it which are installed.

luci-app-honk goes, and with it daeuniverse's feed, the lock's last `reviewed` source, and `patches/daeuniverse` (0001 to 0004). The `reviewed` mark stays a feature of the lock and of the weekly bump, with no source marked so now. honk's web UI, doona, stays in honk-core.

Alternatives: the page in `luci-app-orbyt`, as Orbyt's own tools' are (the proxy drives software from outside, two of them, and its page is the size of an app; the defaults the maintainer was told give it an app of its own); keeping luci-app-honk beside it until the default flips (two pages for one proxy, one of them writing a file the engine overwrites).

### D2. `orbyt-proxy status`

`orbyt-proxy status` prints one line of JSON: the selected backend; the model, if its directory holds one, with each subscription (its name, the nodes its last good copy gives, when it was last fetched, its interval, whether the next update fetches it), the count of the model's own nodes and of all nodes, and the nodes each backend leaves out with the reason; the API, if the model has one, where it listens, the names a TLS proxy serves it under, and the selected backend's web UI path if `ui` is on. It reads the model and the cache as `render` does, so the page shows what the next rendering takes. Nothing secret: no subscription's URL, no share link, no node's address, no token; a model that does not load is said by its first error alone, since a cause below it may quote a line of a file. It takes no lock and writes nothing.

### D3. The page's backend

`luci.orbyt-proxy` reads `status`: the engine's status, and beside it each backend's service (installed, enabled, running under procd, experimental), whether the selected backend holds the proxy's traffic (`/etc/init.d/<backend> holds`), whether a run it would wait for goes on (D4), and the system log's last ten lines of the proxy: orbyt-proxy's, and each backend's service's and process's, by the tags procd and the wrappers give them. Which backends are experimental is the backend's constant (`EXPERIMENTAL`, honk), so the page draws the mark from what it reads.

It acts through operations named after the command they run: `start`, `stop`, `restart`, `enable` and `disable` on the selected backend's init script, `update` as `orbyt-proxy update --all`, and `use` as `orbyt-proxy use <backend>`, its one argument checked against the firmware's two backends and refused for one this router lacks. None takes a command, a path or a file's contents. An operation that waits on the network or on a service runs detached, its output in the system log under the engine's or the backend's name, and answers at once: rpcd serves no other call while one runs, and a fetch or a switch can take longer than LuCI waits. `enable` and `disable` only move rc.d links, and answer with their result.

### D4. One run of the engine at a time

`fetch`, `update` and `use` take an exclusive lock on `/var/lock/orbyt-proxy` (flock, as std's `File::lock` takes it) and wait for it, logging that they wait: the hourly update, a push's fetch, the page's update and a switch never interleave their writes of the cache, the rendering and the selection. `render` and `check` take none, since the backends' init scripts render at start and reload, which `use` and `update` run while they hold it; a rendering's write still takes its turn on its directory (proxy-engine). The page's backend refuses `start`, `stop`, `restart`, `update` and `use` with `busy` while such a run, or an action of a backend's init script, goes on, as `/proc` shows, and the page shows the proxy busy; `enable` and `disable` are not refused.

`update --all` fetches every subscription, due or not, as `fetch --all` does, then renders and reloads: the page's Update now.

### D5. The page

State, kept current every 5 s: the proxy (proxying, starting, not running, off with the traffic direct, or working while a run goes on), the backend with honk marked Experimental, the model as counts or why there is none, the nodes the backend leaves out, the backend's web UI, the subscriptions as a table (its nodes, when it was fetched, when it is fetched next), and the recent messages. Operations: the service's Start, Stop and Restart; Update now; Switch to the other backend, its button saying "(experimental)" for honk, which asks first, saying what happens to the proxy's connections, that honk is the experimental backend when it is the target, and which nodes the other backend leaves out. Settings: Start at boot, applied by Save & Apply as `enable` or `disable`. The page edits nothing of the model.

### D6. The web UI's link

Through the first of the API's allowed hosts over HTTPS when it has one, as a TLS proxy such as a tunnel's public hostname serves it; at the router's address as the browser reached it when the API listens on every address; at the API's own address otherwise; and for a listener on the loopback, which the LAN cannot reach, the SSH tunnel's command beside a link to its local end. The path is the selected backend's, from `status`.

### D7. Tests

The page's backend is tested as LuCI's pages call it, in an administrator's session (web-pages D4): the state with a subscription fetched and the API on, nothing secret in what the engine gives it; Update now fetching a fresh subscription again; the switch and back, and a backend the firmware lacks refused; restart, stop, start and the start at boot; and every waiting operation refused while a run of the engine waits for the lock a test holds (busybox's flock on a fifo, as the data disk's test holds its lock). The operations run detached, so a test waits for what they do. The engine's lock is unit-tested in the crate, `status` too: no secret in its output, a subscription never fetched due, no model told apart from a broken one. `tests/firmware/test_web_pages.py` matches names whole, since `luci.orbyt` is the start of `luci.orbyt-proxy`.

## Risks / Trade-offs

- [A detached operation's failure reaches the page only through the log] → the page's recent messages show the engine's and the backend's lines, and its state follows what the router does.
- [`busy` reads `/proc` and may miss a run that starts right after it looked] → the engine's lock still orders the runs; the page's refusal only spares a click that would wait.
- [The page shows a model it cannot change] → the model's canonical copy is orbyt-config's, which the push writes; a second writer on the router would be overwritten by the next push.
