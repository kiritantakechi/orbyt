# Tasks

## 1. The container service (design D1, D2)

- [x] 1.1 `orbyt-containers abandon`; the init script's `abandon` and its unmount trigger; `PKG_RELEASE` 6.

  Verify: on the R4S's image in QEMU, the disk pulled out at 13 moments of the Pod's start, while the Pod runs, and with procd's trigger commands held until it is back: the Pod runs and serves each time, and the old filesystem is let go.

## 2. Tests and documents (design D3)

- [x] 2.1 `tests/storage/test_data_disk.py`: the disk pulled out while the Pod runs, and while podman starts it; every test that asks for the Pod waits until the service has acted on the disk's last removal.
- [x] 2.2 `docs/services.md`.

  Verify: the held start fails without the change and passes with it, on the image in QEMU; `just check` passes.

## 3. Verification

- [x] 3.1 CI on the branch: every suite passes on both boards (run 50944337868, the network suite's jobs and the R6S's storage on their second attempt).
