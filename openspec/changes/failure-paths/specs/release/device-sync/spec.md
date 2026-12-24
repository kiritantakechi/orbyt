# Spec Delta

## MODIFIED Requirements

### Requirement: Keep the most recent releases
The local repository SHALL keep the current release and of the others those that became current last, 3 in all unless its setting says another number, and delete the rest automatically. The clock, which may have run ahead when an older release became current, MUST NOT cost it the current one.

#### Scenario: Sync a fourth release
- **WHEN** another sync completes while 3 releases are already present locally
- **THEN** the oldest release is deleted and 3 releases remain locally

#### Scenario: Releases kept from a clock that ran ahead
- **WHEN** a sync makes a release current beside 3 others that became current at a later time by the clock of then
- **THEN** 3 releases remain locally, the current one among them

### Requirement: The sync waits for its datapath
When the transparent proxy is enabled, the sync SHALL send its first request only once the proxy holds the router's traffic, so that no request leaves before the datapath that routes it, and SHALL fail without a request if the proxy does not hold it within 120 seconds. A request that fails in transit SHALL be retried a bounded number of times, and the sync SHALL report a release it could not download as failed, without activating anything.

#### Scenario: The sync starts before the proxy
- **WHEN** a sync starts while the transparent proxy is enabled but does not hold the router's traffic yet
- **THEN** the sync sends no request until the proxy holds it, and then downloads the release through the proxy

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
