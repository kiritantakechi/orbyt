# Tasks

## 1. The package (design D1, D3, D4, D5, D10)

- [x] 1.1 `feed/net/sing-box`: 1.14.10 from GitHub's tarball with the tags `with_quic`, `with_utls` and the link names of sing-box's releases; the user `sing-box` (5566); the dependencies on the TUN, NFQUEUE and inet-diag modules, `orbyt-data`, `orbyt-proxy` and `sing-box-dashboard`; `config/datapath.seed` selects it, disabled.
- [x] 1.2 The init: render, the service's directory made anew and checked under a lock, `check`, `holds`, `move_state`, the refusal when not selected; procd's jail with the user, its capabilities (`capabilities.json`) and `no_new_privs`; respawn without end.
- [x] 1.3 `sing-box-firmware`: `00-firmware.json` (the TUN, its marks and queue, `include_interface`, `exclude_uid`, the DNS inbound, the lifelines' rules, the private set), refusing a configuration with listeners of its own but the API, whose dashboard it points at the firmware's copy.
- [x] 1.4 `sing-box-start` and `sing-box.sh`: signals passed on, a kill after 25 s, the table and routing rules removed once sing-box has exited; fw4's rules for the TUN in `chain-pre`; the health check `50-sing-box`; keep.d for the rc.d links.
- [x] 1.5 `feed/net/sing-box-dashboard`: the dashboard's commit and its submodule's colour schemes, hash-verified, built with the pnpm its `packageManager` names, into `/usr/share/sing-box-dashboard`; `scripts/pin-audit.sh` reads pins to a commit, a submodule's pin and each package's pnpm.

  Verify: in network namespaces, sing-box 1.14.10 run by the wrapper with the firmware's part: the LAN's and the router's traffic split by rule, the lifelines' users and tailscaled direct, a SIGTERM and a SIGKILL each leave only fw4's table and the main rules; sing-box's API with the firmware's part: a call without the token refused, the dashboard served as it is from its directory, a preflight from an unlisted origin unanswered; the sources' hashes as GitHub's archives of the commits; `just check` (shellcheck, ucode); `just pin-audit`.

## 2. One backend at a time (design D2)

- [x] 2.1 `/etc/config/orbyt-proxy` (`option backend`, honk) and `/lib/functions/orbyt-proxy.sh`: `orbyt_proxy_backend`, `orbyt_proxy_enabled`, `orbyt_proxy_holds`, `ORBYT_PROXY_BYPASS_MARK`, `ORBYT_PROXY_LAN`.
- [x] 2.2 `orbyt-proxy use <backend>` and `--backend`; each backend's default output; a backend not installed refused.
- [x] 2.3 honk's init refuses to start when not selected and has `holds`; orbyt-sync waits on the selected backend; `92-orbyt-services` takes the bypass mark from `orbyt-proxy.sh`; config-push validates and writes for the selected backend, disables the other and puts both back on failure; `config/marks.tsv`; `scripts/image-audit.sh`.

  Verify: `cargo test`; `just check`.

## 3. sing-box's configuration (design D6, D7)

- [x] 3.1 Outbounds from share links: ss, vmess, vless, trojan, hysteria2, hysteria, tuic, anytls, socks, with TLS, uTLS, REALITY and the transports sing-box has; every other link left out and named.
- [x] 3.2 Groups, rules (default and logical rules, `bypass` before the first rule that needs a name, `sniff`, the final), rule-sets of meta-rules-dat through the geodata group, DNS servers and rules, the bootstrap resolver, sing-box's own API; the allowed hosts' HTTPS origins for both backends.
- [x] 3.3 The model's DNS addresses parsed at load; honk's renderer writes them back in honk's syntax.

  Verify: `cargo test`, `cargo clippy --all-targets` and `cargo fmt --check` in `crates/`; the test model and the template render, and `sing-box check` passes them with the firmware's part.

## 4. Tests (design D9)

- [x] 4.1 The harness: `Backend` (honk, sing-box), `ORBYT_PROXY_BACKEND`, the marker `proxy_backend`; the lifelines run as their users; ambient capabilities read.
- [x] 4.2 transparent-proxy, DNS and the engine's tests for either backend; honk's own datapath marked for honk; sing-box's datapath, redial, crash, firewall, sockets, privileges, API and dashboard; a page under an allowed host for each backend; the switch.
- [x] 4.3 The proxy's state on the data disk, in `test_data_disk.py`, for either backend; the `proxy` suite runs its three tests by their node IDs.
- [x] 4.4 build.yml's `proxy` suite and the job's `ORBYT_PROXY_BACKEND`; `tests/build/test_ci.py`.

  Verify: `just check`, spec-coverage with `--change sing-box-backend` among it; `just unit-test`, pin-audit's tests among them.

## 5. Documents

- [x] 5.1 `docs/ops.md`: the backend and the switch; `docs/services.md`: sing-box's service and health check.
- [x] 5.2 proxy-engine and internal-domain archived, their runs' rows in `docs/ci.md`.

## 6. Verification

- [x] 6.1 CI on the branch: every suite passes on both boards, the `proxy` suite against sing-box among them, and the PR drill's upgraded router equals a fresh install.
- [x] 6.2 The run's row in `docs/ci.md`.
