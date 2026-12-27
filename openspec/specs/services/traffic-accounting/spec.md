# services/traffic-accounting Specification

## Purpose

Defines the router's accounting of each LAN device's traffic: what is counted of the connections the router forwards itself, what is not counted of those the transparent proxy takes (a mitigation, until the router counts at the LAN's edge), the counts kept through restarts and upgrades, accounting resumed after its daemon ends, and the counts in the web interface.

## Requirements

### Requirement: Each LAN device's forwarded traffic counted
The router SHALL count, for each device of the LAN's subnets, the bytes it sends and receives over the connections the router forwards itself, over IPv4 and IPv6, offloaded and translated ones among them, with the transparent proxy running or not. A connection SHALL be counted once, for the LAN device at its end, however many there are at the time.

#### Scenario: A download over IPv4
- **WHEN** a LAN device downloads a file of known size from the internet over IPv4 and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add

#### Scenario: A download over IPv6
- **WHEN** a LAN device downloads a file of known size from the internet over IPv6 and the counts are read
- **THEN** the device's received bytes over IPv6 have grown by the file's size and by no more than its packets' headers add

#### Scenario: An upload
- **WHEN** a LAN device uploads data of known size to the internet and the counts are read
- **THEN** the device's sent bytes have grown by that size and by no more than its packets' headers add

#### Scenario: Many connections at once
- **WHEN** a LAN device opens hundreds of connections to the internet at once, over IPv4 and IPv6, sends data of known size over each, and the counts are read
- **THEN** the device's sent bytes over each family have grown by the size of all of its connections' packets

### Requirement: What the proxy takes counted for no other device
A connection sing-box takes SHALL be counted once, for the LAN device at its end. One honk takes is not counted, which makes a device's counts a lower bound of its traffic while honk runs: a mitigation, until the router counts at the LAN's edge, ahead of the proxy, in a change of its own. With either, its bytes SHALL NOT be counted as another device's or as the router's own: the LAN's subnets alone SHALL be counted as devices.

#### Scenario: A download through sing-box
- **WHEN** a LAN device downloads a file of known size through a connection sing-box takes, and the counts are read
- **THEN** the device's received bytes have grown by the file's size and by no more than its packets' headers add, no other entry has grown by it, and the subnets counted are the LAN's alone

#### Scenario: A download through honk
- **WHEN** a LAN device downloads a file of known size through a connection honk takes, and the counts are read once the accounting has refreshed them
- **THEN** no entry has grown by the file's size, the device's own among them, and the subnets counted are the LAN's alone

### Requirement: Counts kept through restarts and upgrades
The counts SHALL be kept on the boot disk's writable layer: a restart of the accounting or of the router SHALL keep what was counted before it, and an upgrade SHALL carry the counts to the new system. The accounting SHALL write them every hour and when it is stopped, so that a power cut loses an hour of them at most.

#### Scenario: After a restart of the router
- **WHEN** a device's traffic has been counted and the router restarts
- **THEN** the counts read after the restart hold what was counted before it

#### Scenario: On the upgrade's list
- **WHEN** the counts have been written and the files an upgrade keeps are listed
- **THEN** the list holds the counts' files, and the accounting writes them to that place every hour

### Requirement: Accounting resumes after its daemon ends
The router SHALL start the accounting again when its daemon ends unexpectedly, without a restart by hand.

#### Scenario: The daemon killed
- **WHEN** the accounting's daemon is killed
- **THEN** a daemon runs again, with what it had counted at its last refresh, and a device's traffic after that is counted

### Requirement: The counts in the web interface
The web interface SHALL offer a page of the counts by device, in Simplified Chinese when that is the interface's language.

#### Scenario: The pages and their data
- **WHEN** a logged-in administrator opens the accounting's pages after a device's traffic was counted
- **THEN** the pages are there, and the page's source gives the device's counts
