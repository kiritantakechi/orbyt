# Tasks

## 1. The model and the engine (design D1, D2, D3)

- [x] 1.1 `crates/orbyt-proxy`: the command `check | fetch [--all] | render | update` on orbyt-daemon's `Daemon::main`, with `--model`, `--cache`, `--output` and `--syslog`.
- [x] 1.2 The model: every `*.toml` of the directory parsed alone, merged with a value set twice refused, deserialized with unknown keys refused, then checked (names, targets, group cycles, URLs, expressions, addresses, ports, DNS schemes, the API's token).
- [x] 1.3 Nodes: share links read (fragment, `remarks`, VMess's `ps`), own first, then each subscription's, a link given twice once, names cleaned and kept apart from the groups' and one another's; groups' filters by source, name and exclusion.
- [x] 1.4 The workspace: the crate's dependencies in `crates/Cargo.toml` and `Cargo.lock`, `clippy.toml`.

  Verify: `cargo test`, `cargo clippy --all-targets` and `cargo fmt --check` in `crates/` pass; the test model renders the same from one file as from two.

## 2. Subscriptions (design D4)

- [x] 2.1 HTTP/1.1 over TCP or rustls (ring, the system's CA bundle), redirects, timeouts and size limits; sockets with mark 0x100; the host resolved over UDP at `bootstrap_resolver` or the WAN's resolvers.
- [x] 2.2 The copies in `/etc/orbyt-proxy-cache`, root's alone, their time the last good fetch's, written only when the links change; a failed or empty fetch keeps the copy and exits nonzero; copies the model no longer names removed.
- [x] 2.3 The package `orbyt-proxy`: the template model, `83-orbyt-proxy` (cron at minute 17 of every hour), keep.d for the model and the copies.

  Verify: a local HTTPS server under a test CA: a plain, a chunked and a redirected body each fetched, a 404 kept the copy and exited 1, the User-Agent the engine's; `cargo test`.

## 3. honk's configuration rendered (design D5)

- [x] 3.1 The renderer: `dial_mode: domain++`, the address, port and process rules first as `direct(must)`, `domain_suffix` as `full:` and `suffix:`, addresses quoted, the API with its token; links honk cannot dial left out and named.
- [x] 3.2 The write through a temporary file that `/etc/init.d/honk check` passes before the rename; an unchanged rendering not written.
- [x] 3.3 honk's init renders before every start and reload and keeps the last configuration that rendered; `files/config.dae` goes, the Makefile depends on `orbyt-proxy`, `config/datapath.seed` selects it.

  Verify: the test model and the template render, and honk-core check passes both as the service runs it; `just check`.

## 4. config-push (design D6)

- [x] 4.1 config-init writes `proxy/proxy.toml.enc` from the template; the private repository's `.gitignore` takes `proxy/*.toml.enc` in place of honk's files.
- [x] 4.2 config-push decrypts `proxy/*.toml.enc` into the service `proxy`, second after the network; a plain `proxy/*.toml` stops it; the awk checks of honk's API go.
- [x] 4.3 `device.uc`: validation renders on the router into the push's directory; writing replaces `/etc/orbyt-proxy`, fetches every subscription, renders and enables honk; a failed push puts back the model, the copies, `/etc/honk` and honk's rc.d links.
- [x] 4.4 `docs/ops.md`: the model's reference and the push in place of honk's syntax notes; `docs/services.md`; `config/marks.tsv`'s bypass mark names its new user.

  Verify: `just check` (its ucode and shellcheck checks among it).

## 5. Tests (design D7)

- [x] 5.1 `tests/network/test_proxy_engine.py`: a subscription the Releases stand-in serves at a proxied address, fetched direct, once an interval, kept when gone, with a node honk does not dial; a model in two files; an unknown key; a model that does not render.
- [x] 5.2 The harness: `proxy_model`, `proxy_start`, `proxy_rendered`, `proxy_start_raw`; the stand-in's `/subscriptions/<name>`, recording each fetch's address; `write_proxy` in the private repository's stand-in.
- [x] 5.3 The suites on the model: transparent-proxy's configuration and native API, DNS, config-push's validation, refusals, secrets, rollback, order and upgrade, and the release suite's settings.
- [x] 5.4 `tests/verified-elsewhere.toml`: the group selection's scenario, covered by the crate's tests.

  Verify: `just check`, spec-coverage with `--change proxy-engine` among it; `just unit-test`.

## 6. Verification

- [x] 6.1 CI on the branch: every suite passes on both boards, network/proxy-engine's tests among them, and the PR drill's upgraded router equals a fresh install, both on the model.
- [x] 6.2 The run's row in `docs/ci.md`.
