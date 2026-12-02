# Spec Delta

## ADDED Requirements

### Requirement: Releases in the web interface
The web interface SHALL show the running system, the local repository's current release and the releases it keeps, whether a sync runs and how the last ended. It SHALL offer a sync and an upgrade to the current release, which behave as the sync and upgrade commands do, and the channel and the number of releases kept as settings. Without the data disk it SHALL say that there is no local repository.

#### Scenario: The releases' page
- **WHEN** a logged-in administrator opens the releases' page after a sync
- **THEN** it shows the current release and the releases kept, as the local repository holds them

#### Scenario: Sync from the page
- **WHEN** the administrator starts a sync from the page
- **THEN** the sync runs as the daily one does, and the page shows how it ended

#### Scenario: Upgrade from the page
- **WHEN** the administrator upgrades from the page and confirms it
- **THEN** the current release's upgrade image is written to the inactive slot, which the device boots in the trial boot state

#### Scenario: The daily sync's messages after an upgrade
- **WHEN** a router whose crontab runs the daily sync without logging it, as a release before the page wrote it, starts a new slot with its settings kept
- **THEN** the daily sync's messages go to the system log, at the time the crontab gave, where the page shows how the last sync ended
