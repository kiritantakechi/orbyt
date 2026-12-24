# Release flow

How a release gets from upstream to the router (r4s-release-pipeline, board-model). Nothing in it needs a real board: the emulator drills every board's upgrade before it is published, and the router only syncs and installs what passed.

```
Monday: bump.yml ── upstream moved ──> pushes bump/<date> (its build runs), opens its PR (its check runs)
  build: host -> firmware (per board) -> system-test (per board and suite)
         -> sign            (every board's build, with main's code; waits for the maintainer's approval)
         -> drill           (per board: the latest stable release upgraded to this candidate)
         -> upgrade-drill   (the check: the system tests and every board's drill passed)
         -> publish         (a pre-release: the candidate, with every board's assets, attested)
  the PR merges once check and upgrade-drill passed
main: the same pipeline -> sign (approval) -> upgrade-drill -> publish (the stable release)
router: orbyt-sync (daily, through the proxy) -> /mnt/data/repo/current -> apk, orbyt-update
```

The repository, its pipeline and its releases are all on GitHub (github.com/kiritantakechi/orbyt).

## Step by step

1. **The bump.** Every Monday at 03:23 UTC `.github/workflows/bump.yml` compares the heads of the sources in `upstream.lock` with it (`scripts/upstream-bump.sh`). When one moved, it pushes the new lock to `bump/<date>` and opens a pull request that names the old and new commit of each and lists the commits in between, both with the maintainer's token `BUMP_PUSH_TOKEN` (setting it up, below), which only that step gets: the push starts the branch's `build`, and the pull request its `check`. A workflow's own token would start neither, and a run started by hand (`gh workflow run`) counts for no pull request: only the checks of runs started by a push or by the pull request itself do. Without the secret the bump pushes nothing and fails, naming it. A branch of the day that exists already stays as it is, as it may carry the maintainer's commits; a second run that day only opens the pull request it lacks. When GitHub refuses the pull request, the run fails and says so; the branch's build runs regardless. Below the pull request's text, and in the run's summary every week, `just pin-audit` lists the pins the lock does not hold against upstream's (`docs/upstream-lock.md`).

   Every commit pushed to the branch, the maintainer's fixes among them, starts the branch's build anew, and that run decides the pull request. The pull request's own run builds nothing (it cannot sign) and reports its drill job as `upgrade-drill of the branch`, so the required `upgrade-drill` waits for the branch's run. A commit that changes only documents no test reads starts no build, and leaves the pull request waiting on it: record a run in `docs/ci.md` on main after the merge.
2. **The build.** `build.yml` builds the ci profile, the release build, of every board under `boards/`, and tests each board's build in the emulator with keys made for the run. A patch that no longer applies fails the host stage's `toolchain` job and names the patch; a patch whose change upstream has made, so that it applies in reverse, is named as such, to be dropped rather than refreshed.
3. **The signing approval.** `sign` waits for the maintainer: GitHub asks for a review of the `release-signing` deployment in the run's page (Review deployments, then Approve and deploy). Before approving, check that the run is of the branch and commit you expect (the run's page names both), read what that commit changes against main (for a bump, `upstream.lock` and any patch refreshed), and that the system tests passed. `sign` then checks out main's code, whichever branch it signs, and runs the pinned signing tools (`nix run .#sign-tools`) on every board's unsigned artifacts and nothing else, all in this one approval; the keys exist only in that environment, and no branch's scripts, flake or actions run with them. Each artifact is signed as the board it is named after, whose manifest must say so; every file the manifest lists must match it, and only those files are passed on. Each board's package indexes and its upgrade image get signatures of their own, and an upgrade image without the metadata a router asks for stops the signing. The factory image gets none, as nothing on a router would read it: the signed manifest vouches for it, and the attestation below lets you check it before you write it (`docs/install.md`). Every manifest is signed as a release: its channel, `stable` on main and `candidate` elsewhere, and its sequence, the run's number, which grows with every run of `build.yml`. A newer run of the branch cancels one that still waits for its approval, so there is one deployment to approve per branch.
4. **The upgrade drill.** For each board, `drill` boots the board's latest stable release in the emulator (this build itself before the first one), pushes a test configuration with `config-push`, as a router in use has it, syncs the signed candidate with `orbyt-sync --candidate`, upgrades with `orbyt-update` and waits for the health check to confirm the new slot. The configuration must still be there. Then the router is reset to factory, set up again and given the same configuration, and must end as the upgrade did: the same uci options, enabled and running services, listening ports and accounts, apart from the values a first boot generates (`GENERATED` in `tests/orbyt_tests/services/drill.py`). A kept configuration therefore never drifts from what a fresh install of the candidate makes of it. A candidate that is never confirmed is rolled back by U-Boot, and that board's drill fails. The check `upgrade-drill` passes only when the system tests and every board's drill passed. Every run drills its unsigned build too, in the `drill` suite of its system tests, signed with keys the tests make for the run, which the base trusts for the drill: a pull request, which never signs, is held to the same upgrade. A bump's pull request builds nothing, and its check is its branch's run's.
5. **The candidate.** `publish`, with main's code too, makes the drilled candidate a pre-release, as its manifests were signed: routers on the candidate channel get it, the others do not, however the Release is marked later. A release carries each board's set: the factory and upgrade images, whose names carry the board's OpenWrt device (`friendlyarm_nanopi-r4s`, `friendlyarm_nanopi-r6s`), and the package repository, the manifest and its signature named after it (`<device>-repo.tar`, `<device>-manifest.json`, `<device>-manifest.json.sig`). One `SHA256SUMS` covers every asset. Boards built from different sources, or from different commits of this repository, are never published together, and the notes name the lock the builds were made from, read from the commit built. Nor are boards signed as different releases, or a channel from a branch that does not publish it: main publishes stable releases alone. A release is tagged on the commit that was built, and only while that commit is current for its branch: the branch holds it, or has moved past it by commits that change only files `build.yml` does not run for, as documentation commits do, which start no run of their own (`scripts/lib/runs.sh` holds `build.yml`'s `paths` for the scripts). A run its branch has moved past by a change the build reads, a re-run among them, publishes nothing: the newer run does.

   Before the Release exists, the job attests the build provenance of every asset `SHA256SUMS` lists (`actions/attest`: SLSA provenance, signed through Sigstore, kept by GitHub): which workflow run of this repository, at which commit of main's code, made it. `just release-publish` then publishes exactly those assets and `SHA256SUMS`, and nothing if one of them changed since or another one joined them. A published Release is immutable: its assets and tag never change, and GitHub attests the Release itself. A newer run lets a publish that has begun finish. One that failed midway is run again (Re-run failed jobs): it makes the same tag, removes the draft the first try left, and has nothing to do when the Release is there already.
6. **The merge.** main's rules let the pull request merge only after `check` and `upgrade-drill` passed.
7. **The stable release.** The push to main runs the pipeline again: another approval, another drill, and `publish` makes it the latest stable release, tagged `r<date>-<openwrt commit>-<sequence>`, the date being that of the commit built. Its notes name the upstream commits, the patch queue's hash and the kernel.
8. **The router.** At 04:43 every day, in the router's time zone, `orbyt-sync` fetches its board's set of the newest stable release into the data disk, through the proxy, whose rules route the router's own traffic as they do the LAN's; `orbyt-update` upgrades to it when you choose.

## Verifying a release

Anyone can check where an asset came from with `gh` (the quality shell's, `nix develop`), without the router's keys:

```sh
gh attestation verify orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-sysupgrade.tar.gz \
    --repo kiritantakechi/orbyt --signer-workflow kiritantakechi/orbyt/.github/workflows/build.yml
gh release verify r20261220-0123456-300 --repo kiritantakechi/orbyt
gh release verify-asset r20261220-0123456-300 friendlyarm_nanopi-r4s-repo.tar --repo kiritantakechi/orbyt
```

The first checks the asset's build provenance: it was made by `build.yml` of this repository, and the attestation names the run and the commit. The others check the Release's own attestation, which GitHub makes for an immutable release, and that a downloaded file is one of its assets.

## On the router

The router's first release is a flash of the stable release's factory image (`docs/install.md`). It trusts the release keys only: the image's `/etc/apk/keys` and `/etc/usign/keys` hold nothing else (`orbyt-keyring`).

```sh
orbyt-sync                   # fetch the newest stable release; prints "<tag> is current"
apk add kmod-dummy         # packages and kmods come from the local repository
orbyt-update                 # upgrade to the current release (the other slot, on trial)
orbyt-update -n              # the same, starting from the image's own settings
orbyt-update -T              # only check the current release's upgrade image
```

- **The local repository** is `/mnt/data/repo`: `releases/<tag>` for the three latest releases and `current` for the newest. apk reads `current`, so packages install with the WAN down; without the data disk apk finds no repository, and the router goes on routing.
- **Nothing unverified becomes current.** The sync fetches the router's own board's set into `.incoming`, once the proxy holds the router's traffic if it is enabled: the manifest and its signature and the package repository named after the device its board name gives (`friendlyarm,nanopi-r6s` is `friendlyarm_nanopi-r6s`), and the upgrade image the manifest names. The router makes it current only once the manifest's signature verifies with the release keys, the manifest lists the upgrade image and the package indexes, and each of them matches it. An interrupted sync, or a file that differs from the manifest, leaves the previous release current, and what a sync downloaded goes when it ends, whether its release became current or not. `current` changes by one rename over the link, flushed to the disk before the sync reports it, so a power cut leaves one release current or the other.
- **Nothing unsigned is installed.** sysupgrade refuses an upgrade image without a valid signature of a release key (`REQUIRE_IMAGE_SIGNATURE`), also when forced: `sysupgrade -F` and the web interface's "Force upgrade" do not write it, as the A/B image check reports such an image as broken. The signature's certificate is valid from the moment of signing, so the router's clock must be right: NTP sets it once the WAN is up.
- **One upgrade at a time.** `orbyt-update` holds a lock until the router goes down, and ends by itself only where the upgrade failed, with the reason on its standard error; the web interface shows an upgrade that runs, and starts neither a sync nor another upgrade meanwhile.
- **Candidates** come only on request: `uci set orbyt-sync.main.channel=candidate && uci commit orbyt-sync`, or once with `orbyt-sync --candidate`. Which channel a release is of comes from its signed manifest: a candidate marked as the latest stable Release is refused on the stable channel.
- **Never backwards.** A release is taken only when its signed sequence is no lower than the current release's, so an older signed release published again, or one kept on the disk, is refused, and so is a manifest that names no release.
- **An older release** of the three kept upgrades like the current one: `sysupgrade /mnt/data/repo/releases/<tag>/targets/*-sysupgrade.tar.gz`. Going back to the other slot needs no upgrade at all: `orbyt-slot switch`.

A dev image (`just build <board> dev`) requires signed upgrades as well; it trusts the key its build made, `${ORBYT_WORKDIR}/openwrt/key-build.pub`, and signs its upgrade image with it. To put a dev image onto a router of your own that runs a release, trust that key there first, under the name ucert looks it up by, then upgrade; or write the dev build's factory image:

```sh
ssh root@10.0.0.1 'cat >/tmp/dev.pub && cp /tmp/dev.pub "/etc/usign/keys/$(usign -F -p /tmp/dev.pub)"' \
    <"${ORBYT_WORKDIR}/openwrt/key-build.pub"
```

## Setting it up

Once, in this order. Each step is the maintainer's; `just github-audit` reads back what GitHub holds.

1. **GitHub.** The `release-signing` environment with the maintainer as required reviewer, which administrators may not bypass, and `main` and `bump/*` as its only deployment branches; a ruleset on main that requires the checks `check` and `upgrade-drill` and restricts deletions and blocks force pushes, which administrators bypass for pull requests alone, never for a push; a tag ruleset for `refs/tags/r*` that restricts updates and deletions, with no bypass; release immutability (Settings, General, Releases: Enable release immutability), so that a published Release's assets never change; and the repository secret `BUMP_PUSH_TOKEN`, a fine-grained personal access token of the maintainer for this repository only, with read and write access to Contents and Pull requests and nothing else (no Workflows, no Administration). Note its expiry date and renew it before then: an expired token makes the bump's push fail, and `just github-audit` sees only that the secret exists. Workflows need not be allowed to create pull requests (Settings, Actions, General); the bump no longer opens its own with the workflow's token. On the same page: the workflows' token read-only by default (each workflow asks for what it needs), approval required for workflows of outside contributors, and, once every workflow on main names its actions by commit, actions required to be pinned to a full-length commit SHA. `just github-audit` reads the rulesets back, and with the maintainer's token the immutability too; the bypass lists and the Actions settings only the maintainer can read.
2. **The release keys**, on the maintainer's own machine, Linux or macOS, in the quality shell (`nix develop`), signed in to GitHub with `gh`:

   ```sh
   just release-keys ~/Projects/orbyt-release-keys --upload
   ```

   It makes the apk key (EC P-256) and the firmware key (usign's format) in that new directory, with OpenSSL alone, puts their public halves into `feed/utils/orbyt-keyring/files`, and with `--upload` stores the private halves as the environment's secrets `RELEASE_APK_KEY` and `RELEASE_FW_KEY`, replacing any there. Back the directory up offline, then delete it; commit the public keys, and remove any key no router needs (keys that never signed a release a router runs).
3. **Signing on.** The repository variable `RELEASE_SIGNING` set to `enabled` (Settings, Secrets and variables, Actions, Variables). Until then `sign` and what follows are skipped.
4. **The first stable release** is the first run of main after that: approve it, and it is drilled from this build and published.

### Withdrawing a release

Delete the Release on GitHub, not its tag: the tag ruleset keeps `r*` tags, so a tag never comes to name another commit, and an immutable Release's tag name stays taken once it is deleted. Its assets cannot be replaced. Routers that took the release keep it until a newer one comes; withdrawing rolls none back, and publishing an older release again does not either, since routers refuse it. To leave a bad release, publish a fixed one: it has a higher sequence.

### Rotating a key

1. Make the new pair with `just release-keys` (without `--upload`); keep both public keys in `orbyt-keyring` and publish a release signed with the old key: routers now trust both.
2. Once the routers run it, upload the new private keys (`gh secret set RELEASE_APK_KEY --env release-signing` and the same for `RELEASE_FW_KEY`). The next release is signed with the new keys.
3. When no router needs the old key, remove its public half from `orbyt-keyring`.
