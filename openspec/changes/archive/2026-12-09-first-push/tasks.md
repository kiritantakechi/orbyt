# Tasks

## 1. config-push (design D1–D3)

- [x] 1.1 `scripts/config-push.sh`: the changed services in order, the network's first and honk's next; `unsteady` before the first.
- [x] 1.2 `scripts/config-push.d/device.uc`: `unsteady`, its daemons left out of `apply`'s; the WAN waited for after the network's push.

  Verify: `device.uc` compiles with ucode and stand-in `ubus` and `uci` modules; `unsteady` names a stand-in daemon that restarts, and `apply`'s daemons leave it out; the WAN wait returns at once for a WAN up, absent or not started on its own, and warns after 60 s for one that stays down.

## 2. Documents and tests

- [x] 2.1 `docs/ops.md`: the push's steps.
- [x] 2.2 `tests/ops/test_config_push.py`: the first push's order and its WAN; a push of honk's configuration beside a daemon that keeps ending.

  Verify: `just check` passes; `openspec validate --all --strict` passes; the ops suites pass in CI.
