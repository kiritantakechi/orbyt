# Tasks

## 1. Health check (design D1)

- [x] 1.1 `orbyt-healthcheck`: the SSH and web ports from dropbear's and uhttpd's configuration; orbyt-ab `PKG_RELEASE` 8.
- [x] 1.2 `tests/firmware/test_health_check.py`: the web server moved to 20080 and 20443, nothing on port 80, passes; `docs/ab-layout.md`.

  Verify: the program compiles with ucode against stand-ins of its modules; the parsing of listen entries gives each entry's port; the boot suite passes in CI.

## 2. WireGuard by its mark (design D2)

- [x] 2.1 `honk.sh`: `HONK_BYPASS_MARK`; `92-orbyt-services`: `network.wg0.fwmark`.
- [x] 2.2 honk's init: the port rule, `wireguard_ports` and the network trigger removed; honk `PKG_RELEASE` 6. `device.uc`: the network's reload alone.
- [x] 2.3 `tests/network/test_transparent_proxy.py`: a changed port goes direct without honk's reload; a LAN host's UDP from WireGuard's port to a proxied target is not sent direct. `docs/ops.md`, `docs/services.md`.

  Verify: `just check` (the marks check among it) passes; the network suite passes in CI.

## 3. Files root writes (design D3, D4)

- [x] 3.1 zshrc: the dump in `${XDG_CACHE_HOME:-~/.cache}/zsh`, mode 700; zsh-plugins `PKG_RELEASE` 2.
- [x] 3.2 config-push: the router's copy in `/var/run/orbyt-push`; `tests/ops/test_config_push.py` checks its directory; `docs/ops.md`.

  Verify: an interactive zsh with the file makes the directory 700 and the dump in it; the ops suite passes in CI.

## 4. Signatures and the data disk (design D5, D6)

- [x] 4.1 `orbyt_ab_check_image`: 74 for an image without a valid signature; `orbyt-release.sh`'s comment; `docs/release-flow.md` (a dev image by its key).
- [x] 4.2 `tests/firmware/test_ab_upgrade.py`: `sysupgrade -F` refuses the upgrade image with its signature removed.
- [x] 4.3 `ORBYT_DATA_OPTIONS` with `nosuid,nodev`; orbyt-data `PKG_RELEASE` 5; `tests/storage/test_data_disk.py`; `docs/services.md`.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the upgrade and services suites pass in CI.
