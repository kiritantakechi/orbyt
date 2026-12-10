# Tasks

## 1. Image (design D1, D2)

- [x] 1.1 `99-orbyt-vpn-containers` and `keep.d/orbyt-vpn-containers`: `wg_podman` and `tailscale_podman` once, each where its zone exists.

  Verify: run against a scratch uci configuration with both zones, twice: two forwardings, and the second run changes nothing; shellcheck passes.

- [x] 1.2 `50-orbyt.conf`: UDP 5349-5350 in the voice tin.

## 2. Documents and tests

- [x] 2.1 `docs/services.md`, `docs/conventions.md`, 92's comment.
- [x] 2.2 `tests/services/test_containers.py`: a WireGuard peer fetches the app's page at its address; a tailnet device does, through 10.0.10.0/24 as a subnet route of the router (`Tailnet.serving`; the exit node keeps the router's own networks out). The `wireguard` fixture routes the app's address.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the services suites pass in CI.
