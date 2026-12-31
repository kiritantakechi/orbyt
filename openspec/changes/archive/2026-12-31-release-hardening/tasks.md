# Tasks

## 1. The firewall stays in charge (design D1, D4)

- [x] 1.1 Leave the private networks to the kernel ahead of the model's rules in both backends (`ORBYT_PROXY_PRIVATE`), and add honk patch 012 for TCP connections to the router's own addresses.
- [x] 1.2 Cover `@spec("services/containers", "Containers behind the transparent proxy", "A container names a direct domain to a private address")` and `@spec("services/vpn", "Relation to the transparent proxy", "A direct domain named to a private address")`.
- [x] 1.3 Add openwrt patches 0059 and 0060 (`firewall4`), renumber the series, and have `orbyt-healthcheck` ask for the ruleset's `output` chain.
- [x] 1.4 Cover `@spec("network/wan", "No ruleset, no way in", "The firewall's rules fail to load")` and `@spec("firmware/health-check", "Built-in checks", "Firewall on its fallback")`.

  Verify: with a rule by name `direct`, a container's request to the router's WAN address reaches the web server under the unpatched `honk` and is refused under the patched one, on Linux 7.4 in QEMU.

## 2. The proxy's model does what it says (design D2, D3, D7)

- [x] 2.1 Render a rejected DNS name as `predefined` and DNS through a node as TCP under `sing-box`, and leave ALPN out of WebSocket and HTTPUpgrade nodes.
- [x] 2.2 Ship `unfetched.srs` with one rule that matches nothing, checked by `tests/unit/test_unfetched_rule_set.py`.
- [x] 2.3 Run `orbyt-proxy update` from `/etc/hotplug.d/iface` once the WAN comes up.
- [x] 2.4 Cover `@spec("network/dns", "A rejected name stays rejected", "Query a rejected domain")`, `@spec("network/transparent-proxy", "A start that needs nothing from the internet", "A domain beside a list that cannot be fetched")` and `@spec("network/proxy-engine", "Subscriptions fetched when due", "The WAN comes up")`.

  Verify: `cargo test` passes for `orbyt-proxy`, and `sing-box` and `honk` route by the domain beside an unfetched list.

## 3. Disks that fill up or drop out (design D5, D6)

- [x] 3.1 Withhold 4 MiB of the overlay in a preinit hook, and add openwrt patch 0049 (`uci`).
- [x] 3.2 Restart `ksmbd` on an unmount (packages patch 0018), and register the proxy's triggers before its state directory is chosen.
- [x] 3.3 Prune only the snapshots `orbyt-snap now` took.
- [x] 3.4 Cover `@spec("firmware/rootfs", "A full writable layer keeps its settings", "A change and a reboot on a full disk")`, `@spec("services/file-sharing", "Shares follow a disk that drops out", "Data disk gone for a moment")`, `@spec("storage/data-disk", "A starting proxy follows the data disk", "Data disk gone for a moment as the proxy starts")` and `@spec("storage/data-disk", "Pruning leaves other snapshots alone", "A snapshot an administrator took under a name of their own")`.

  Verify: a router whose overlay is filled to the last block boots with its overlay on disk, and a proxy backend under the real `procd` recovers from a removal at each of 16 moments of its start.

## 4. Pages and documents

- [x] 4.1 Add luci patches 0004 and 0006, and cover `@spec("firmware/web-pages", "Foreign names shown as text", "A command line that reads as another process")`.
- [x] 4.2 Add openwrt patch 0042 (`procd`), document every new patch in `docs/patches.md`, and describe the R6S USB loader in `docs/install.md` and `docs/supply-chain/rkbin.md`.

  Verify: `just patch` applies every series, and `just check` passes.

## 5. Verification

- [x] 5.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number (PR #96: `build` run `#52881285149`).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
