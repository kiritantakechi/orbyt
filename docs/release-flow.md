# Release flow

Every release progresses from pinned upstream commits to router installation without requiring physical hardware in the loop: QEMU drills every board's upgrade from the latest stable release before publication, and routers sync and install only verified, signed releases.

```
Monday: bump.yml ── upstream moved ──> pushes bump/<date> (starts build.yml) and opens PR (starts check.yml)
  build: host -> firmware (per board) -> system-test (per board and suite)
         -> sign            (all boards, running main's code after maintainer approval)
         -> drill           (per board: latest stable release upgraded to signed candidate)
         -> upgrade-drill   (required gate: all system tests and signed drills passed)
         -> publish         (attested pre-release candidate carrying all boards' assets)
  PR merges once check and upgrade-drill pass
main: identical pipeline -> sign (approval) -> drill -> upgrade-drill -> publish (immutable stable release)
router: orbyt-sync (daily via proxy) -> /mnt/data/repo/current -> apk, orbyt-update
```

Source code, CI pipelines, and releases are hosted at [github.com/kiritantakechi/orbyt](https://github.com/kiritantakechi/orbyt).

## Pipeline stages

1. **Weekly upstream bump.** Every Monday at 03:23 UTC, `.github/workflows/bump.yml` runs `scripts/upstream-bump.sh` to compare `upstream.lock` against upstream default branches. When updates exist, it pushes `bump/<date>` and opens a pull request summarizing the SHA range and commit log for each repository, authenticating only the push/PR step with `BUMP_PUSH_TOKEN` so GitHub triggers `build.yml` on the branch push and `check.yml` on the pull request (`GITHUB_TOKEN` pushes do not trigger workflows). If `bump/<date>` already exists, re-running preserves any maintainer commits on the branch and opens only a missing pull request. Every run also executes `just pin-audit` ([upstream-lock.md](upstream-lock.md)), writing the dependency report to the workflow summary and appending it to bump pull requests.

   Pushes to `bump/<date>` run the full signing-capable `build.yml` pipeline on the branch. The pull_request-triggered `build.yml` run cannot access signing secrets, so it skips building and delegates status via `upgrade-drill of the branch` while branch protection awaits the branch run's `upgrade-drill` check.
2. **Build and unsigned emulation tests.** `build.yml` builds the `ci` profile for every board in `boards/` and runs all system-test suites in QEMU using ephemeral per-run test keys. Any patch conflict fails `toolchain` immediately, naming the conflicting patch (and noting explicitly when a patch applies in reverse because upstream already merged the fix).
3. **Maintainer signing approval.** The `sign` job pauses on the protected `release-signing` GitHub environment for manual maintainer review. After verifying the target branch, commit diff, and green system-test results, approval runs `main`'s checkout of the pinned signing tools (`nix run .#sign-tools`) against the downloaded unsigned build artifacts—never executing scripts, Nix expressions, or actions from an unmerged branch with signing keys. For each board, `release-sign.sh` verifies every file digest against `manifest.json`, confirms upgrade-image device metadata, signs `apk` package indexes and the single-slot upgrade image, passes the factory image unchanged under the manifest's digest, and signs `manifest.json` with the release channel (`stable` on `main`, `candidate` on `bump/*`) and monotonic workflow run sequence number.
4. **Signed upgrade drill.** For each board, `drill` boots the factory image of the latest published stable release in QEMU (falling back to the current build before a board's first stable release), applies a realistic router configuration via `config-push`, syncs the signed candidate with `orbyt-sync --candidate`, upgrades the inactive slot via `orbyt-update`, and verifies health-check slot confirmation and full configuration preservation. It then performs a factory reset, re-applies the same `config-push` configuration cleanly, and asserts state equivalence across UCI options, enabled/running services, listening ports, and system accounts (excluding first-boot generated identifiers listed in `GENERATED` in `tests/orbyt_tests/services/drill.py`). Pull requests also run this drill in `system-test` using ephemeral run keys so every code change is tested against real slot upgrades before merge.
5. **Provenance attestation and candidate publication.** Running `main`'s tooling, `publish` stages all boards' signed artifacts and `SHA256SUMS` (`just release-assemble`), attests SLSA build provenance for every asset in `SHA256SUMS` via `actions/attest` (signed through Sigstore), and invokes `just release-publish`. Publication aborts if boards come from mismatched commits, locks, or signing sequences, if channel and branch disagree, if any asset diverges from `SHA256SUMS`, or if the branch has advanced past the built commit on any build-triggering path (`scripts/lib/runs.sh`). Published Releases are immutable, tagged `r<date>-<openwrt-sha>-<sequence>` on the built commit, and marked as pre-releases on `bump/*`.
6. **Merge gate.** Branch rules on `main` require `check` and `upgrade-drill` to pass before merging.
7. **Stable release.** Merging into `main` triggers the pipeline on `main`; following maintainer signing approval and passing signed upgrade drills, `publish` creates the immutable latest stable Release.
8. **Device synchronization.** At 04:43 local router time each day, `orbyt-sync` downloads and verifies the board's latest stable release onto `/mnt/data/repo` (routed through the transparent proxy when enabled), staging it for offline `apk` installs and on-demand `orbyt-update` slot upgrades.

## Verifying a release externally

Verify any downloaded release asset's SLSA build provenance and immutable Release membership with `gh` (`nix develop .#quality`) without needing the router's public keys:

```sh
gh attestation verify orbyt-rockchip-armv8-friendlyarm_nanopi-r4s-erofs-sysupgrade.tar.gz \
  --repo kiritantakechi/orbyt --signer-workflow kiritantakechi/orbyt/.github/workflows/build.yml
gh release verify r20261220-0123456-300 --repo kiritantakechi/orbyt
gh release verify-asset r20261220-0123456-300 friendlyarm_nanopi-r4s-repo.tar --repo kiritantakechi/orbyt
```

`gh attestation verify` confirms that `.github/workflows/build.yml` in `kiritantakechi/orbyt` produced the file; `gh release verify` and `gh release verify-asset` verify GitHub's immutable release attestation and asset digest.

## Router-side sync and upgrades

Production images trust exclusively the project's release public keys installed in `/etc/apk/keys` and `/etc/usign/keys` (`feed/utils/orbyt-keyring`).

```sh
orbyt-sync                   # sync newest stable release; prints "<tag> is current"
apk add kmod-dummy           # install packages and kmods from the local data-disk repo
orbyt-update                 # write current release to inactive slot and reboot on trial
orbyt-update -n              # upgrade inactive slot without preserving current settings
orbyt-update -T              # validate the current release's upgrade image without flashing
```

- **Local repository layout (`/mnt/data/repo`)**: retains up to three verified releases under `releases/<tag>` with `current` symlinked to the active release. `apk` installs directly from `current` even when WAN is offline; without a mounted data disk, `apk` and `orbyt-sync` are unavailable while core routing continues unaffected.
- **Atomic verification before activation**: `orbyt-sync` waits up to 120 seconds for the proxy datapath when the proxy is enabled, then downloads the manifest into `.incoming` first. Once its signature verifies against `/etc/usign/keys` and its channel and sequence are accepted, the upgrade image and the package archive follow. Only the files that the manifest lists are unpacked, and each must match its SHA-256 digest. The release is flushed to disk before `current` is atomically renamed; an interrupted or mismatched download leaves the prior release active and cleans up `.incoming`.
- **Mandatory image signatures**: `sysupgrade` enforces `REQUIRE_IMAGE_SIGNATURE` unconditionally—even `sysupgrade -F` and LuCI forced upgrades reject unsigned or untrusted images. Accurate system time (via NTP) is required for `ucert` validity-time checks.
- **Exclusive upgrade lock**: `orbyt-update` holds a lock until reboot, preventing concurrent syncs or duplicate upgrades from CLI or LuCI.
- **Channel and rollback protection**: routers sync `stable` releases by default (opt in via `uci set orbyt-sync.main.channel=candidate && uci commit orbyt-sync` or one-shot `orbyt-sync --candidate`), validating the channel and monotonic sequence number inside the signed manifest rather than trusting mutable GitHub metadata. Any release with a sequence number below the current local release is rejected.
- **Reverting to a previous build**: switch back to the other boot slot instantaneously with `orbyt-slot switch`, or flash one of the retained local releases via `sysupgrade /mnt/data/repo/releases/<tag>/targets/*-sysupgrade.tar.gz`.

Local `dev` builds (`just build <board> dev`) also enforce signed upgrades using the per-build key `${ORBYT_WORKDIR}/openwrt/key-build.pub`. To upgrade a release-keyed test router to a local `dev` image without reflashing the factory image, register `key-build.pub` on the router first:

```sh
ssh root@10.0.0.1 'cat >/tmp/dev.pub && cp /tmp/dev.pub "/etc/usign/keys/$(usign -F -p /tmp/dev.pub)"' \
  <"${ORBYT_WORKDIR}/openwrt/key-build.pub"
```

## Repository and signing setup

Perform one-time repository setup in order; `just github-audit` verifies the resulting GitHub configuration:

1. **GitHub protections and secrets:**
   - Create the `release-signing` environment requiring maintainer review (with administrator bypass disabled) and restricting deployment branches to `main` and `bump/*`.
   - Create a branch ruleset on `main` requiring `check` and `upgrade-drill`, blocking deletions and force-pushes.
   - Create a tag ruleset on `refs/tags/r*` blocking updates and deletions with zero bypass actors.
   - Enable **Release immutability** under **Settings → General → Releases**.
   - Store a fine-grained maintainer PAT scoped exclusively to this repository (`Contents: Read and write`, `Pull requests: Read and write`) in repository secret `BUMP_PUSH_TOKEN`, and rotate it before expiration.
   - Under **Settings → Actions → General**, set default `GITHUB_TOKEN` permissions to read-only, require approval for outside-contributor workflows, and require actions to be pinned to full commit SHAs.
2. **Generate and upload release signing keys** from a trusted workstation inside `nix develop .#quality`:

   ```sh
   just release-keys ~/Projects/orbyt-release-keys --upload
   ```

   This generates an ECDSA P-256 `apk` keypair and an Ed25519 `usign` firmware keypair using OpenSSL, writes the public keys into `feed/utils/orbyt-keyring/files`, and uploads the private keys to `release-signing` environment secrets `RELEASE_APK_KEY` and `RELEASE_FW_KEY`. Back up the private key directory offline, remove it from the workstation, and commit the public keys.
3. **Enable signing** by setting repository variable `RELEASE_SIGNING=enabled`.
4. **Publish the baseline stable release** by pushing to `main`, approving `release-signing`, and letting the drill and publish stages complete.

### Withdrawing a release

Delete the GitHub Release entry while leaving its `r*` tag intact (both the tag ruleset and GitHub immutable releases prevent tag reuse or asset replacement). Routers never downgrade automatically; supersede a faulty release by merging a fix and publishing a newer sequence number.

### Rotating release keys

1. Generate a new keypair with `just release-keys <dir>` (without `--upload`), commit the new public keys alongside the existing ones in `feed/utils/orbyt-keyring/files`, and publish a transition release signed with the old private keys so active routers trust both sets.
2. Once routers have upgraded to the transition release, upload the new private keys to `RELEASE_APK_KEY` and `RELEASE_FW_KEY` in the `release-signing` environment.
3. After no active router relies on the old keys, remove the retired public keys from `feed/utils/orbyt-keyring/files`.
