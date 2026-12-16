# Spec Delta

## ADDED Requirements

### Requirement: The shares announced on the LAN
While the SMB service serves its shares, the router SHALL announce itself on each interface it serves them on, to Windows by WS-Discovery and to Apple devices by mDNS/DNS-SD, under its host name and the service's workgroup. While the service serves no share, nothing SHALL be announced. Announcing SHALL NOT keep honk's DNS listener from mDNS's port on the loopback address, whichever of the two starts first.

#### Scenario: Found by Windows
- **WHEN** a LAN host probes by WS-Discovery for devices, and asks the endpoint that answers for its metadata
- **THEN** the router answers, and its metadata names it by its host name and workgroup

#### Scenario: Found by Apple devices
- **WHEN** a LAN host asks by mDNS for the SMB services, then for the router's
- **THEN** the router's service is listed, at the router's name on port 445, and that name resolves to the router's LAN address

#### Scenario: Announced beside honk's DNS listener
- **WHEN** honk starts while the router is announced, its DNS listener on 127.0.0.1:5353, and the SMB service restarts while honk runs
- **THEN** honk sets up its datapath, and the router is found by WS-Discovery and mDNS

#### Scenario: Nothing announced without the shares
- **WHEN** the data disk is removed while the shares are served
- **THEN** no WS-Discovery or mDNS answer comes from the router any longer

### Requirement: The announcer without privileges
The router SHALL run the announcer as a user of its own with no capability, and SHALL keep it from gaining one through a program it runs (no_new_privs).

#### Scenario: Inspect the announcer's privileges
- **WHEN** the shares are served
- **THEN** the announcer runs as the user orbyt-discovery with no capability in its effective, permitted and bounding sets, and has no_new_privs set
