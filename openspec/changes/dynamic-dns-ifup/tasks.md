# Tasks

## 1. The mechanism, pinned (design D2, D3, D4)

- [x] 1.1 The waits of the dynamic DNS tests report each service's log (`Ddns.notes`).

  Verify: a wait whose time is up shows the records, the updaters and the logs' last lines.

  Seen 2026-11-30, in the two runs below: each failed wait showed both records, both updaters' process ids and thirty lines of each service's log, the password masked.

- [x] 1.2 The scenario's test in `tests/services/test_dynamic_dns.py`: the hotplug script run for the WAN's `ifup` alone.

  Verify: on the stack's image, without the patch, it fails: the A record is not written in its time and the A service's log shows no stop and no start.

  Seen 2026-11-30, on the emulated R4S with the image of 811edcf (the Mac's load mean 6.2, max 9.1): 10 passed, the redial's test among them, and this test failed: 60 s after the script ran for `ifup` of `wan`, the A record still held 198.51.100.1, the address the test gave it, and the A service's log ended where it had before, at "Waiting 600 seconds (Check Interval)", with no stop and no start after it.

  Seen the same day on four loaded cores, as a slow CI runner has them, in the redial's test of the release verification's failure: the WAN came up at 03:10:50; 72 s later the A record held the old address, and the A service's log ended at the wait it began at 03:10:31, before the redial. The AAAA service's log held its stop at 03:10:56, sixteen seconds after the IPv6 interface went down, and its start at 03:11:38: its interface's `ifdown` was the event being handled, and the WAN's, queued behind it, was overwritten by the WAN's `ifup`.

- [x] 1.3 Both scenarios' time is two minutes (design D4): the redial's test and this one wait `UPDATE_TIMEOUT`.

## 2. The patch (design D1)

- [ ] 2.1 `patches/packages/0035`: the hotplug script stops a service's updater before it starts it on `ifup`; `ifupdate` takes the same path; the package's release moves.

  Verify: the series applies; the image's `/etc/hotplug.d/iface/95-ddns` is the patched script.

- [ ] 2.2 The write-up in `docs/patches.md`, its verification log completed with 3.1 and 3.2; the failed run and its cause in `docs/ci.md`.

## 3. Verification (design D5)

- [ ] 3.1 The R4S image with 0035: the services suite on the emulator, the Mac's load gated and sampled, and the dynamic DNS module once more on four loaded cores, as the run of 2026-11-30 that showed the failure.

  Verify: every test passes unloaded; on the loaded cores the A service's log shows its stop and start after the redial.

- [ ] 3.2 The R6S image with 0035: the dynamic DNS module and the register's tests on the emulator.

  Verify: every test passes; the build's warnings of the register's kinds are unchanged.

- [ ] 3.3 `just check`.

- [ ] 3.4 CI's release verification: main's run after this change builds and tests both boards with it and with the six changes of the stack before it.

  Verify: every job passes; the run is recorded in `docs/ci.md` for this change and in the CI task of each of the six.

## Workflow follow-up

- The change branches from main at 811edcf, where the stack's six changes are archived; it is archived and merged when 3.1 to 3.3 hold, and main is pushed, Codeberg first, then GitHub, whose run on main is the release verification.
- Nothing is submitted to openwrt/packages without the maintainer's consent; the patch is `Upstream-Status: Pending`.
