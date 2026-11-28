# Spec Delta

## Purpose
Defines the router's accounting of each LAN device's traffic: what is counted on the router's forwarding paths, the counts kept through restarts and upgrades, accounting resumed after its daemon ends, and the counts in the web interface.

## ADDED Requirements

### Requirement: Each LAN device's traffic counted
The router SHALL count, for each device of the LAN's subnets, the bytes it sends and receives through the router, over IPv4 and IPv6, on every path the router forwards by: offloaded flows, translated ones, and connections the transparent proxy takes. A connection SHALL be counted once, for the LAN device at its end, and the router's own traffic to the internet SHALL NOT be counted as a device's.

#### Scenario: A download over IPv4
- **WHEN** a LAN device downloads a file of known size from the internet over IPv4 and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add

#### Scenario: A download over IPv6
- **WHEN** a LAN device downloads a file of known size from the internet over IPv6 and the counts are read
- **THEN** the device's received bytes over IPv6 have grown by the file's size and by no more than its packets' headers add

#### Scenario: An upload
- **WHEN** a LAN device uploads data of known size to the internet and the counts are read
- **THEN** the device's sent bytes have grown by that size and by no more than its packets' headers add

#### Scenario: Through the proxy
- **WHEN** a LAN device downloads a file of known size through a connection the transparent proxy takes, and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add, and no other entry has grown by the file's size

### Requirement: Counts kept through restarts and upgrades
The counts SHALL be kept on the boot disk's writable layer: a restart of the accounting or of the router SHALL keep what was counted before it, and an upgrade SHALL carry the counts to the new system. The accounting SHALL write them at most once an hour while nothing asks for more.

#### Scenario: After a restart of the router
- **WHEN** a device's traffic has been counted and the router restarts
- **THEN** the counts read after the restart hold what was counted before it

#### Scenario: On the upgrade's list
- **WHEN** the counts have been written and the files an upgrade keeps are listed
- **THEN** the list holds the counts' files

### Requirement: Accounting resumes after its daemon ends
The router SHALL start the accounting again when its daemon ends unexpectedly, without a restart by hand.

#### Scenario: The daemon killed
- **WHEN** the accounting's daemon is killed
- **THEN** a daemon runs again, and a device's traffic after that is counted

### Requirement: The counts in the web interface
The web interface SHALL offer a page of the counts by device, in Simplified Chinese when that is the interface's language.

#### Scenario: The page and its data
- **WHEN** a logged-in administrator opens the accounting's pages after a device's traffic was counted
- **THEN** the pages are there, and the page's source gives the device's counts
