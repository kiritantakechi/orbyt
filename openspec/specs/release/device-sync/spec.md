# release/device-sync Specification

## Purpose
Defines how the router syncs release artifacts through the proxy to a local repository on the data disk, and how apk and upgrades use these local artifacts. This way, updates do not depend on the quality of the router's direct connection to GitHub.

## Requirements

### Requirement: Sync through the proxy
The router SHALL download release artifacts to `/mnt/data/repo` with its own traffic, which the proxy routes according to rules as it routes the LAN's, so the sync does not depend on whether the router can reach GitHub directly. The download SHALL run on the router itself, in no container.

#### Scenario: Router cannot reach GitHub directly
- **WHEN** direct connections from the router to the Releases service are blocked and a sync is triggered
- **THEN** the sync still completes successfully

### Requirement: A release current only when complete and verified
A new release SHALL become the locally available version only after all of its files are downloaded and match the checksums in its signed build manifest, which MUST list the upgrade image and the package indexes. A partially downloaded release, or one whose files do not match its manifest, MUST NOT be visible to apk or the upgrade command. A release SHALL be on the disk in full before it becomes the current one.

#### Scenario: Sync interrupted midway
- **WHEN** a sync is interrupted halfway through
- **THEN** apk and the upgrade command still see the previous complete release

#### Scenario: File that does not match the manifest
- **WHEN** a release's upgrade image differs from the checksum its signed manifest lists, and the device syncs it
- **THEN** the sync fails, and apk and the upgrade command still see the previous complete release

#### Scenario: Power cut right after a sync
- **WHEN** the device loses power as soon as a sync has made a release current, and boots again
- **THEN** every file of the current release matches its manifest

### Requirement: Nothing downloaded beside the manifest's files
Nothing the sync downloads SHALL replace the verified manifest or add an upgrade image beside the one it names, and a release name the release service gives SHALL be refused unless it is a plain file name.

#### Scenario: Package archive that carries more than packages
- **WHEN** a release's package archive also carries a manifest, an upgrade image or a symbolic link, and the device syncs it
- **THEN** the sync fails, and apk and the upgrade command still see the previous complete release

#### Scenario: Release name that is no file name
- **WHEN** the release service names the newest release `..`, or a name holding a slash or a quote, and the device syncs
- **THEN** the sync fails before it writes anything, and apk and the upgrade command still see the previous complete release

### Requirement: apk uses the local repository
apk SHALL install packages and kmods from the local repository, and the index signature MUST be verified with the release public key in the image.

#### Scenario: Install a kmod with WAN down
- **WHEN** with the WAN down, a kmod that is not preinstalled in the image but is present in the local repository is installed
- **THEN** the installation succeeds and the module loads

### Requirement: Upgrade from local files
The upgrade command SHALL write the upgrade image of the current release in the local repository to the inactive slot: the image its signed manifest names, whatever else the release directory holds. An image with an invalid signature or no signature MUST be rejected. The command SHALL report a failure only where the upgrade does not go on, and what the upgrade reads MUST stay until then.

#### Scenario: Tampered image
- **WHEN** one byte of the local upgrade image is modified and an upgrade is then run
- **THEN** the upgrade is rejected and neither slot is written

#### Scenario: Another image beside the release's
- **WHEN** the current release's directory holds a validly signed upgrade image of another release beside its own, under a name that sorts after it, and an upgrade is run
- **THEN** the upgrade writes the image the release's manifest names

#### Scenario: A request that nobody answers
- **WHEN** the upgrade command has asked the system for the upgrade, and its request ends without an answer
- **THEN** the image that the upgrade writes from stays, and the command waits for the device to go down

### Requirement: Candidates require opt-in
The device SHALL sync only stable releases by default. It SHALL sync prerelease candidates only after an administrator explicitly enables the candidate channel. Which channel a release is of SHALL be read from its signed manifest, not from how it is published.

#### Scenario: Default channel
- **WHEN** a newer candidate and an older stable release both exist and the device syncs with the default settings
- **THEN** only the stable release is synced

#### Scenario: Candidate published as a stable release
- **WHEN** a release signed as a candidate is published as the latest stable release
- **THEN** a device on the default channel refuses it and keeps its current release, and one on the candidate channel takes it

### Requirement: No release older than the current one
The device SHALL take a release only when its signed manifest names a sequence no lower than the current release's, so that no one able to change the published Releases can roll it back to an older signed release. A manifest that names no release MUST be refused. A release kept on the data disk SHALL be checked alike before it is current again.

#### Scenario: Older release published
- **WHEN** the latest release is signed with a lower sequence than the device's current release
- **THEN** the device refuses it, naming both sequences, and keeps its current release

#### Scenario: Manifest that names no release
- **WHEN** the latest release's manifest is signed without a channel and a sequence
- **THEN** the device refuses it and keeps its current release

#### Scenario: Older release kept on the disk
- **WHEN** a release kept on the data disk, older than the current one, is published as the latest again
- **THEN** the device refuses it without downloading anything, and keeps its current release

### Requirement: Keep the most recent releases
The local repository SHALL keep the current release and of the others those that became current last, 3 in all unless its setting says another number, and delete the rest automatically. The clock, which may have run ahead when an older release became current, MUST NOT cost it the current one.

#### Scenario: Sync a fourth release
- **WHEN** another sync completes while 3 releases are already present locally
- **THEN** the oldest release is deleted and 3 releases remain locally

#### Scenario: Releases kept from a clock that ran ahead
- **WHEN** a sync makes a release current beside 3 others that became current at a later time by the clock of then
- **THEN** 3 releases remain locally, the current one among them

### Requirement: Missing data disk does not affect operation
When the data disk is absent, sync and local apk installation SHALL be unavailable, but the installed system MUST keep running normally.

#### Scenario: No data disk attached
- **WHEN** a package installation is run with no data disk attached
- **THEN** the command reports that the local repository is unavailable, and routing and other core functions are unaffected

### Requirement: Sync the device's own board
A device SHALL download, verify and activate only the asset set of its own board: the assets named after the OpenWrt device of its board name, whose signed manifest names that device. apk and the upgrade command SHALL use only that set.

#### Scenario: Release with several boards
- **WHEN** the current release carries the asset sets of several boards, and the device syncs it
- **THEN** only its own board's set is downloaded and verified, and the upgrade command writes its own board's upgrade image

#### Scenario: Another board's manifest
- **WHEN** the set named after the device carries a validly signed manifest of another board's build, and the device syncs it
- **THEN** the sync fails, and apk and the upgrade command still see the previous complete release

### Requirement: The sync waits for its datapath
When the transparent proxy is enabled, the sync SHALL send its first request only once the proxy holds the router's traffic, so that no request leaves before the datapath that routes it, and SHALL fail without a request if the proxy does not hold it within 120 seconds. A request that fails in transit SHALL be retried a bounded number of times, and the sync SHALL report a release it could not download as failed, without activating anything.

#### Scenario: The sync starts before the proxy
- **WHEN** a sync starts while the transparent proxy is enabled but does not hold the router's traffic yet
- **THEN** the sync sends no request until the proxy holds it, and then downloads the release through the proxy

### Requirement: A sync every day
The router SHALL sync once a day, at a time the administrator may change in its crontab and an upgrade keeps, and what the sync says SHALL go to the system log, where the web interface shows how the last one ended.

#### Scenario: The sync's time across an upgrade
- **WHEN** an administrator has moved the daily sync to another time and a new slot boots for the first time with the configuration kept
- **THEN** the crontab holds one sync, at the administrator's time, its messages going to the system log

### Requirement: The local repository in the web interface
The web interface SHALL show the running system, the local repository's current release and the releases it keeps, whether a sync or an upgrade runs and how the last ended. It SHALL offer a sync and an upgrade to the current release, which behave as the commands do, and refuse either while one runs. It SHALL offer the channel and the number of releases kept as settings. Without the data disk it SHALL say that there is no local repository.

#### Scenario: The releases' page
- **WHEN** a logged-in administrator opens the releases' page after a sync
- **THEN** it shows the current release and the releases kept, as the local repository holds them

#### Scenario: Sync from the page
- **WHEN** the administrator starts a sync from the page
- **THEN** the sync runs as the daily one does, and the page shows how it ended

#### Scenario: Upgrade from the page
- **WHEN** the administrator upgrades from the page and confirms it
- **THEN** the current release's upgrade image is written to the inactive slot, which the device boots in the trial boot state

#### Scenario: An upgrade that runs
- **WHEN** a sync and an upgrade are asked for while an upgrade runs
- **THEN** the page shows that one runs and refuses both, and the upgrade command refuses a second one
