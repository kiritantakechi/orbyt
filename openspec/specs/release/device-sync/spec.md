# release/device-sync Specification

## Purpose
Define how the router synchronizes signed release artifacts over its own (optionally proxied) outbound connection into a local repository on the data disk, and how `apk` package installations and A/B firmware upgrades consume those verified local artifacts without depending on direct GitHub reachability.

## Requirements

### Requirement: Sync through the proxy
`orbyt-sync` SHALL download release assets into `/mnt/data/repo` directly from router userspace (outside any container) using standard router-originated sockets subject to transparent-proxy split routing so sync succeeds even when direct GitHub connections are blocked.

#### Scenario: Router cannot reach GitHub directly
- **WHEN** direct WAN access to GitHub Releases is blocked while proxied routing works and `orbyt-sync` runs
- **THEN** release synchronization completes cleanly through the proxy

### Requirement: A release current only when complete and verified
A downloaded release SHALL become the active local release strictly after every file listed in its `usign`-verified build manifest—which MUST include the upgrade image and `apk` package indexes—is fully downloaded, checksum-verified, and flushed (`fsync`) to disk. Incomplete or checksum-mismatched downloads MUST never become visible to `apk` or `orbyt-update`.

#### Scenario: Sync interrupted midway
- **WHEN** `orbyt-sync` is interrupted mid-download
- **THEN** `apk` and `orbyt-update` continue pointing at the previous complete verified release

#### Scenario: File that does not match the manifest
- **WHEN** a release's upgrade image fails the SHA-256 checksum recorded in its signed manifest
- **THEN** `orbyt-sync` aborts with an error and preserves the previous verified local release

#### Scenario: Power cut right after a sync
- **WHEN** power is cut immediately after `orbyt-sync` flips the active release pointer and the router reboots
- **THEN** every file in the newly active local release exists intact on disk matching its signed manifest

### Requirement: Nothing downloaded beside the manifest's files
`orbyt-sync` SHALL download a release's manifest and signature first, and the files that the manifest lists only once its signature, board, channel, and sequence are accepted. Of the package archive it SHALL unpack those files alone, so that no other manifest, upgrade image, or link reaches the repository. It MUST reject any upstream release tag that is not a safe single-component filename.

#### Scenario: Package archive that carries more than packages
- **WHEN** a release's package tarball unexpectedly embeds a manifest file, an upgrade image, or a symbolic link
- **THEN** the release becomes current with the upgrade image and the packages that its signed manifest lists, and nothing else of the tarball

#### Scenario: Release name that is no file name
- **WHEN** the upstream release endpoint returns a release identifier such as `..` or one containing `/` or quotes
- **THEN** `orbyt-sync` rejects it before writing to disk and leaves the previous release active

### Requirement: apk uses the local repository
`apk` SHALL install packages and `kmod-*` modules from the active local data-disk repository, verifying repository index signatures against the firmware's embedded release public keyring.

#### Scenario: Install a kmod with WAN down
- **WHEN** WAN is disconnected and an administrator installs an unbundled `kmod-*` present in `/mnt/data/repo`
- **THEN** `apk` verifies and installs the package offline and the kernel module loads cleanly

### Requirement: Upgrade from local files
`orbyt-update` SHALL flash the inactive slot strictly from the exact upgrade image path recorded in the active local release's signed manifest—ignoring any extraneous files in that directory—and MUST reject unsigned or invalidly signed images. If the final RPC/reboot trigger drops without a reply while flashing/rebooting proceeds, the staged image MUST remain intact while the client awaits shutdown.

#### Scenario: Tampered image
- **WHEN** a single byte of the local upgrade image on the data disk is altered and `orbyt-update` runs
- **THEN** signature/checksum verification rejects the image without writing either slot

#### Scenario: Another image beside the release's
- **WHEN** a validly signed upgrade image from a different release is placed alongside the active release's image under a later lexical filename and `orbyt-update` runs
- **THEN** `orbyt-update` flashes strictly the upgrade image named in the active release's signed manifest

#### Scenario: A request that nobody answers
- **WHEN** `orbyt-update` dispatches the upgrade request and the RPC connection closes before returning a response
- **THEN** the source upgrade image remains intact until flashing completes and the client waits for the router to reboot

### Requirement: Candidates require opt-in
By default, `orbyt-sync` SHALL synchronize exclusively `stable`-channel releases, accepting `candidate` prereleases only after an administrator explicitly opts into the candidate channel. Release channel membership SHALL be authenticated strictly from the signed build manifest rather than mutable GitHub Release flags.

#### Scenario: Default channel
- **WHEN** both a newer `candidate` release and an older `stable` release exist upstream under default settings
- **THEN** `orbyt-sync` downloads and activates the `stable` release

#### Scenario: Candidate published as a stable release
- **WHEN** a build whose signed manifest declares channel `candidate` is marked as the latest non-prerelease on GitHub
- **THEN** a router on the default `stable` channel rejects it and retains its current release, while a router opted into `candidate` accepts it

### Requirement: No release older than the current one
To prevent downgrade attacks, `orbyt-sync` SHALL accept a target release—including releases already cached on the data disk—only when its signed manifest carries a monotonic release sequence number greater than or equal to the currently active local release's sequence. Manifests lacking signed channel and sequence fields MUST be rejected.

#### Scenario: Older release published
- **WHEN** the latest upstream release carries a signed sequence number lower than the device's active local release
- **THEN** `orbyt-sync` rejects the downgrade naming both sequence numbers, downloads nothing but the manifest and its signature, and retains the active release

#### Scenario: Manifest that names no release
- **WHEN** the latest upstream release carries a signed manifest missing channel or sequence metadata
- **THEN** `orbyt-sync` rejects it and retains the active release

#### Scenario: Older release kept on the disk
- **WHEN** a previously synced older release still cached on `/mnt/data/repo` is re-advertised upstream as latest
- **THEN** `orbyt-sync` rejects the downgrade immediately without re-downloading files and retains the active release

### Requirement: Keep the most recent releases
`/mnt/data/repo` SHALL retain the currently active release plus the most recently activated prior releases—3 releases total by default (configurable in UCI)—and automatically prune older ones. Activation history SHALL track monotonic activation order rather than wall-clock timestamps so past clock skew never causes the newly activated release to be pruned.

#### Scenario: Sync a fourth release
- **WHEN** a fourth distinct release completes synchronization under the default retention limit of `3`
- **THEN** the earliest-activated release is pruned leaving the `3` most recently activated releases

#### Scenario: Releases kept from a clock that ran ahead
- **WHEN** a new release activates alongside `3` cached releases whose activation timestamps were recorded while the system clock was skewed into the future
- **THEN** pruning retains `3` releases total with the newly activated release guaranteed among them

### Requirement: Missing data disk does not affect operation
When no data disk is mounted, `orbyt-sync` and offline `apk` installations SHALL report the local repository unavailable while core routing, firewall, NAT, DNS, and proxy services continue operating normally.

#### Scenario: No data disk attached
- **WHEN** `apk` package installation runs on a router with no mounted data disk
- **THEN** the command reports the local repository unavailable while routing and core network services remain unaffected

### Requirement: Sync the device's own board
`orbyt-sync` SHALL fetch, verify, and activate exclusively the release asset set matching the running board's OpenWrt device ID—requiring both asset filenames and the signed manifest's embedded device field to match—and `apk` plus `orbyt-update` SHALL consume strictly that board's assets.

#### Scenario: Release with several boards
- **WHEN** a multi-board GitHub Release is synced by a router
- **THEN** only the running board's asset set is downloaded and verified, and `orbyt-update` flashes that board's upgrade image

#### Scenario: Another board's manifest
- **WHEN** assets named after the running board carry a validly signed manifest belonging to a different board
- **THEN** `orbyt-sync` fails verification and preserves the previous verified release

### Requirement: The sync waits for its datapath
Whenever the transparent proxy is enabled, `orbyt-sync` SHALL wait until the active proxy backend's kernel datapath is attached before issuing its first network request—aborting with zero requests if the datapath fails to come up within 120 seconds. Transient download errors SHALL retry a bounded number of times before failing cleanly without activating partial state.

#### Scenario: The sync starts before the proxy
- **WHEN** `orbyt-sync` starts while the transparent proxy is enabled at boot but has not yet finished attaching its datapath
- **THEN** `orbyt-sync` holds outbound requests until the proxy datapath is ready and then syncs over the proxy

### Requirement: A sync every day
`cron` SHALL run `orbyt-sync` once daily at an administrator-configurable schedule preserved across A/B upgrades, logging sync progress and outcomes to syslog for inspection in LuCI.

#### Scenario: The sync's time across an upgrade
- **WHEN** an administrator customizes the daily sync schedule in `root`'s crontab and performs a config-preserving A/B upgrade
- **THEN** the upgraded slot retains a single daily sync cron entry at the custom time logging to syslog

### Requirement: The local repository in the web interface
LuCI's Release updates page SHALL display the running firmware version, active and retained local repository releases, in-progress sync/upgrade state, and latest outcome, or clearly state when no data disk is mounted. It SHALL expose manual sync and upgrade actions (mutually locked while either runs) plus release-channel and retention-count settings.

#### Scenario: The releases' page
- **WHEN** an authenticated administrator opens the LuCI Release updates page after a completed sync
- **THEN** it displays the active local release and retained cached releases matching `/mnt/data/repo`

#### Scenario: Sync from the page
- **WHEN** an administrator triggers a manual sync from the LuCI Release updates page
- **THEN** `orbyt-sync` runs identically to the scheduled daily job and the page displays its completion status

#### Scenario: Upgrade from the page
- **WHEN** an administrator triggers and confirms an upgrade from the LuCI Release updates page
- **THEN** the active local release's upgrade image flashes to the inactive slot and reboots into trial mode

#### Scenario: An upgrade that runs
- **WHEN** sync and upgrade actions are requested concurrently while an upgrade is already running
- **THEN** LuCI shows the active operation and rejects both requests, and CLI `orbyt-update` likewise rejects a concurrent invocation
