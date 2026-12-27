# Spec Delta

## REMOVED Requirements

### Requirement: The shares announced on the LAN
**Reason**: It names honk, one of the proxy's two backends, as the proxy (sing-box-default D3).
**Migration**: "The router announced with its shares", below, holds for either backend.

## ADDED Requirements

### Requirement: The router announced with its shares
While the SMB service serves its shares, the router SHALL announce itself on each interface it serves them on, to Windows by WS-Discovery and to Apple devices by mDNS/DNS-SD, under its host name and the service's workgroup. While the service serves no share, nothing SHALL be announced. Announcing SHALL NOT keep the proxy's DNS listener from mDNS's port on the loopback address, whichever of the two starts first.

#### Scenario: Found by Windows
- **WHEN** a LAN host probes by WS-Discovery for devices, and asks the endpoint that answers for its metadata
- **THEN** the router answers, and its metadata names it by its host name and workgroup

#### Scenario: Found by Apple devices
- **WHEN** a LAN host asks by mDNS for the SMB services, then for the router's
- **THEN** the router's service is listed, at the router's name on port 445, and that name resolves to the router's LAN address

#### Scenario: Announced beside the proxy's DNS listener
- **WHEN** the proxy starts while the router is announced, its DNS listener on 127.0.0.1:5353, and the SMB service restarts while the proxy runs
- **THEN** the proxy sets up its datapath, and the router is found by WS-Discovery and mDNS

#### Scenario: Nothing announced without the shares
- **WHEN** the data disk is removed while the shares are served
- **THEN** no WS-Discovery or mDNS answer comes from the router any longer
