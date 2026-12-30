# Tasks

## 1. dnsmasq keeps answering (design D1, D2)

- [x] 1.1 Add openwrt patches 0066 and 0067 with inner `dnsmasq` patches 260 and 270, renumber the series, and document both in `docs/patches.md`.
- [x] 1.2 Cover `@spec("network/dns", "Fall back to upstream DNS without the proxy", "Resolve as an interface comes up")` in `tests/network/test_dns.py`.

  Verify: `just patch` applies the series, and the patched daemon answers every query of the forced trial in a network namespace.

## 2. Foreign names as text in LuCI (design D3)

- [x] 2.1 Add upstream's three fixes as luci patches 0004, 0010 and 0013 and renumber the series.
- [x] 2.2 Cover `@spec("firmware/web-pages", "Foreign names shown as text", "A name with markup")` in `tests/firmware/test_web_pages.py`.

  Verify: the browser test passes with the patches and fails without them.

## 3. The proxy without a writable data disk (design D4, D5)

- [x] 3.1 Add `orbyt_data_writable` to `orbyt-data.sh` and choose the backends' state directory with it.
- [x] 3.2 Restart a running backend in `start_service` when its state directory changes.
- [x] 3.3 Cover `@spec("storage/data-disk", "The proxy's state follows the data disk", "Data disk that takes no writes")` in `tests/storage/data_disk/test_proxy.py`, and update `docs/services.md`.

  Verify: under the real procd, both backends start with their state in RAM on a full and a read-only btrfs disk, and a reload moves them off the disk and back onto it.

## 4. Verification

- [x] 4.1 Pass CI on the pull request branch across `check` and every system-test suite on both boards, and record the passing workflow run number (run 52706103489).

  Verify: `check.yml` and `build.yml` pass every job on `r4s` and `r6s`.
