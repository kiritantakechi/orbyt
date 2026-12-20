# Design

## Context

- honk (beta.7) reads dae's syntax: nodes and subscriptions, groups that filter nodes by name with regular expressions, routing rules, DNS, and its native API. Its init writes an entry around the configuration with the router's lifelines first and the firmware's settings last (honk-datapath D4, honk-router-traffic D2), and `/etc/init.d/honk check` runs `honk-core check` on that entry. config-push decrypted `honk/*.dae.enc` into `/etc/honk`, refused `lan_interface`, `wan_interface` and `data_dir` with grep, and the native API's password login and configuration writes with awk.
- sing-box (1.14.10, 2026-12-18) has no subscriptions, no groups that select by regular expression (only `selector` and `urltest`, each naming its members), and default rules that OR their domain and address categories together. The two backends share no syntax: a description both can carry out names its nodes one by one and decides subscriptions and selection itself.
- The router's own sockets that carry mark 0x100 leave before honk's rules (`HONK_BYPASS_MARK`, wg0's fwmark); sing-box's auto_redirect compares the same mark, masked, as its own sockets' (spike of 2026-12-20).
- The workspace in `crates/` builds the firmware's Rust daemons (rust-daemons) with orbyt-daemon's command line, logging and exit codes; Rust 2024, unsafe forbidden, panics denied.
- Nothing is released: no router carries a configuration a migration must keep.

## Goals / Non-Goals

**Goals:**
- One model of the proxy that names nothing of a backend's, and an engine that renders it into honk's configuration with honk's behavior as before.
- Subscriptions fetched by the engine, direct, each with its last good copy kept.
- One configuration path: the model, pushed; honk's own template and push path gone.

**Non-Goals:**
- sing-box, the switch between backends and the front end, which later changes add.
- What honk alone does: its kernel datapath, its lifelines and its firmware's settings stay as they are.

## Decisions

### D1. orbyt-proxy, a command

The engine is a command, `orbyt-proxy check | fetch [--all] | render | update`, in the workspace beside the daemons and built by the same package: it starts, does its one thing with blocking I/O inside orbyt-daemon's `Daemon::main` (its logging, `--syslog` and exit codes: 0 done, 1 failed, 2 usage), and ends. cron runs `update` at minute 17 of every hour (`83-orbyt-proxy`), honk's init runs `render` before every start and reload, and config-push runs all four. Nothing waits on it between runs: until a front end asks the engine questions, a daemon would hold memory for nothing.

Alternatives considered: honk's own subscriptions (honk alone has them, so the backends would select nodes differently); a ucode script (OpenWrt's TLS client is a separate program, no regular expressions of one dialect across backends, and little to test it with); Go, as sing-box is (a second toolchain's runtime in a command the size of the Rust daemons).

### D2. The model: TOML files, merged, with no key of a backend's

Every `*.toml` in `/etc/orbyt-proxy`, in name order, but hidden files: each is parsed alone, so that an error names its file and line, then the files are merged, tables key by key and lists one after the other, and a value two files set is refused, naming the second. A rules file and a secrets file make one model, and a secret cannot override a rule by being read later. The merged model is deserialized with every unknown key refused, then checked: names (a letter, then letters, digits, `-` and `_`, at most 64, none of the reserved `direct`, `block`, `reject`, `own`, `final`, `fallback`, `default`, `must`), targets that exist, groups that do not reach themselves through members and fallbacks, URLs, regular expressions, addresses, ports, DNS schemes, and an API token of 16 or more graphic characters without quotes or backslashes.

A rule matches when each category it names matches, a category when any of its values does, and not when anything in `unless` matches: one meaning for every backend, which sing-box carries with logical rules and honk with `&&` and `!`. `domain_suffix` is the name and every name below it, on a dot boundary; `geosite` and `geoip` are the codes of MetaCubeX's meta-rules-dat, which publishes both backends' formats.

The firmware's settings have no key: the interfaces honk binds, its data directory, its DNS listener and the API's login mode, which config-push refused by grep and awk before, are refused as any unknown key is.

Alternatives considered: YAML (indentation that a secret's line can break, and Norway's `no`); JSON (no comments, which the template's examples are); one file (rules and secrets could not be kept apart).

### D3. The engine selects the nodes

A group's `nodes` are filters: the nodes `from` the subscriptions and `own` it names, all of them unless set, whose name matches `name` and not `exclude`, Rust's regular expressions (no backtracking: a filter that needs look-around fails the check rather than matching differently in another backend). The engine assembles the nodes, own first, then each subscription in the model's order, drops a node whose link is an earlier one's, and names each as its link names it (the fragment, else `remarks`, else VMess's `ps`, else scheme and host), quotes, backslashes and control characters taken out, a name taken already, by a group or another node, ignoring case, getting ` 2`, ` 3`. Each group then names its members one by one: every backend gets the same nodes in the same group, whatever its own filters could do.

### D4. Subscriptions fetched direct, their last good copy kept

The engine fetches over HTTP/1.1, with rustls on ring and the system's CA bundle, following up to five redirects, with a 10 s connect and 30 s read timeout and an 8 MiB body. Its sockets carry mark 0x100, so that they leave before any backend's rules, and it resolves the subscription's host itself over UDP from a socket with the same mark, at `bootstrap_resolver` or else the WAN's resolvers (`/tmp/resolv.conf.d/resolv.conf.auto`): dnsmasq, the router's resolver, asks the proxy first. A body is share links, one per line, base64-encoded or not; one in another client's format lists none.

Each subscription's links are kept in `/etc/orbyt-proxy-cache/<name>.links`, root's alone, its modification time the time of its last good fetch, which `interval` (a day unless set, a minute at least) is counted from. A failed fetch, or one that lists no link, keeps the file and is logged, naming the subscription; cron tries again within the hour, as the file is due. The file is written only when its links change, so the boot disk sees a write at most once an interval. A fetch removes the copies of subscriptions the model no longer names. A push fetches every subscription (`fetch --all`): a URL may have changed under the same name.

ring has no post-quantum key exchange; aws-lc-rs, which has, builds C with cmake for every target, a build dependency of its own for one client. The bodies are node credentials a provider rotates, and the router's other TLS is post-quantum (key-exchange). When ring or a pure-Rust provider gains ML-KEM, the provider changes in one line.

### D5. honk's configuration, rendered

The renderer writes one file, honk's `config_file` (`/etc/honk/config.dae`), through a temporary file beside it that `/etc/init.d/honk check` must pass, as the service would run it, before the rename; an unchanged rendering is not written. Writes into one directory take turns, on the directory's lock from the comparison to the rename: cron's update and a service's render may come together (a jump of the clock runs the jobs it skipped), and the second compares with what the first wrote instead of sharing its temporary file. It keeps what honk's template had: `dial_mode: domain++`, so rules see the sniffed name, as sing-box's do after its sniff action, and the first rules that send direct by address, port or process alone, before any rule needs a name, as `direct(must)`, which keeps those flows in the kernel, unsniffed. A link honk would refuse the whole configuration for is left out and named in the log: a scheme honk does not dial (`hy2` is renamed `hysteria2`, which it is), or `->`, after which honk reads no further. Addresses are quoted, as honk reads an IPv6 address's colons otherwise; the model's `domain_suffix` becomes honk's `full:` and `suffix:` with a dot, as honk's routing `suffix` compares raw text. The API, when the model has one, is honk's native API with its token; the firmware's settings still turn password login, loopback access and writes off.

honk's init renders before every start and reload. A model that does not render, or that honk's check refuses, leaves the last configuration that did, which honk then runs: the router keeps its proxy through a bad model, at boot as well. A directory without a model renders nothing, and honk runs the file it finds.

### D6. config-push pushes the model

The private repository's `proxy/*.toml.enc` are decrypted into the push's service `proxy`, which takes `honk`'s place second in the order, after the network. Validation renders the model on the router, with the subscriptions as last fetched, into the push's own directory, where honk's check passes or refuses it. Writing replaces `/etc/orbyt-proxy` (root's alone), fetches every subscription, a failure only reported, renders honk's configuration, which must succeed, and enables honk; reloading restarts honk while it is enabled and stops it otherwise, as before. What a failed push puts back is the model, the subscriptions' copies, `/etc/honk` and honk's rc.d links. A subscription new to the push has no copy at validation, so its nodes are first checked when written: a rendering that fails then puts everything back. A plain `proxy/*.toml` stops the push, as a plain Pod does.

### D7. Tests

The engine's own logic is unit-tested in its crate (model merging and checks, filters, naming, rendering, links, base64, the HTTP framing, the DNS answers), which `just unit-test` runs first. The system tests drive it on the emulated router: `tests/network/test_proxy_engine.py` fetches a subscription the Releases stand-in serves at `/subscriptions/<name>`, recording the address each fetch came from, at an address the test model sends through the proxy; the other suites run honk on the test model, which `proxy_start` writes and renders.

## Risks / Trade-offs

- [luci-app-honk's editor writes honk's file, which the reload a save brings renders anew] → the model is edited in the private repository, as it is canonical there; the page goes with the front end.
- [orbyt-proxy runs as root and parses what a provider serves] → it writes root's files and marks its sockets (CAP_NET_ADMIN); its parsing is safe Rust, unsafe forbidden and panics denied, and every body and header has a size limit.
- [honk's check takes links it cannot dial and skips them when it runs] → the engine leaves out what honk refuses the configuration for; a malformed link of a supported scheme is honk's to skip, as with its own subscriptions.
- [Every hourly render warns again of the nodes it leaves out] → the warning names them until the subscription or the backend changes; it is what the front end will show.
- [A provider that serves only another client's format] → the fetch keeps the last good copy and says so; a `user_agent` the provider answers with links helps.
