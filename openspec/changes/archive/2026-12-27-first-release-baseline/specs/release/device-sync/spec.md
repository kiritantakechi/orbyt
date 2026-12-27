# Spec Delta

## ADDED Requirements

### Requirement: The local repository in the web interface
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

### Requirement: A sync every day
The router SHALL sync once a day, at a time the administrator may change in its crontab and an upgrade keeps, and what the sync says SHALL go to the system log, where the web interface shows how the last one ended.

#### Scenario: The sync's time across an upgrade
- **WHEN** an administrator has moved the daily sync to another time and a new slot boots for the first time with the configuration kept
- **THEN** the crontab holds one sync, at the administrator's time, its messages going to the system log

## REMOVED Requirements

### Requirement: Releases in the web interface
**Reason**: Its scenario of the daily sync's messages repaired the crontab of a release before the page; none was published.
**Migration**: "The local repository in the web interface" keeps the page, and "A sync every day" the crontab.
