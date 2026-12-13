# Tasks

## 1. The daemons (design D1, D2, D3)

- [x] 1.1 Packages patch 0042: cloudflared as the user `cloudflared`, no capability, `no_new_privs`, through procd's jail.
- [x] 1.2 Packages patch 0043: tailscaled with `CAP_NET_ADMIN`, `CAP_NET_RAW`, `CAP_NET_BIND_SERVICE` alone, `no_new_privs`.
- [x] 1.3 honk: `/etc/capabilities/honk.json`, the jail in its init, `PKG_RELEASE` 8.
- [x] 1.4 `docs/patches.md`: the write-ups of 0042 and 0043; `docs/services.md`: each daemon's privileges.

  Verify: each series applies; ujail built from the pinned procd runs a shell with each capability file as the JSON says (bounding, effective and permitted the set, `NoNewPrivs` 1, the user switched for cloudflared's) and refuses to start without one.

## 2. Tests (design D1, D2, D3)

- [x] 2.1 `orbyt_tests.model.privileges` and its unit tests; `orbyt_tests.device.privileges`.
- [x] 2.2 A test per new scenario, each finding its daemon as its jail's child; the tunnel's tests find the connector so too.

  Verify: `just check` and `just unit-test` pass.

## 3. Verification

- [ ] 3.1 CI on the branch: the check job, and every suite on both boards, the network and services suites with the jailed daemons.

  Verify: every job passes, the run recorded in `docs/ci.md`.
