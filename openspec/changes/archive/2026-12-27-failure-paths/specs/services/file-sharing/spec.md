# Spec Delta

## MODIFIED Requirements

### Requirement: Shares on the data disk
All shares SHALL be directories of the `shares` subvolume. When the data disk is absent, the SMB service MUST NOT offer any shares: neither when the system boots without it, nor once it is unmounted while the service runs, however long the system takes over the unmount. The service SHALL offer the shares again when the disk is mounted again. A share SHALL count as on a mounted disk only while every mount point that holds its directory is mounted.

#### Scenario: Data disk absent
- **WHEN** the system boots without the data disk
- **THEN** the SMB service is not running, and no shares are accessible

#### Scenario: Data disk removed while sharing
- **WHEN** the data disk is unmounted, as a removal of its device unmounts it, while the SMB service offers its shares
- **THEN** within a few seconds the SMB service no longer runs and no LAN client can connect to it, nothing is written to the boot disk in the disk's place, and once the disk is mounted again the shares are offered again

#### Scenario: Data disk removed while an unmount script runs
- **WHEN** the data disk is removed while the SMB service offers its shares, a script that the system runs before it unmounts a disk takes several seconds, and the SMB service reloads meanwhile
- **THEN** once the disk is unmounted the SMB service no longer runs, and nothing is written to the boot disk in the disk's place

#### Scenario: Share within a disk within another
- **WHEN** a share lies under a mount point that lies under another, and only the outer one is mounted, and the SMB service is reloaded
- **THEN** that share is not offered

## ADDED Requirements

### Requirement: Sessions that outlast a reload
A change of the router's configuration that leaves the SMB service's own as it was, and a LAN link lost for a moment, SHALL NOT end a client's session or a copy under way.

#### Scenario: A copy through a change of the router's configuration
- **WHEN** a LAN client copies a file into a share, and the router's system configuration is changed and applied meanwhile
- **THEN** the copy ends well, and the file is whole

### Requirement: Announced addresses that stay
The router SHALL announce its shares at its LAN's IPv4 and unique local addresses alone, never at an address of the provider's prefix, which the provider may take back and give to another host.

#### Scenario: A provider's prefix on the LAN
- **WHEN** the LAN has an address of the provider's prefix beside its unique local one
- **THEN** the shares are announced at the unique local one, not at the other

### Requirement: An announcement that lasts
While the SMB service serves its shares, the router SHALL stay announced whatever a LAN host sends to the announcer, and SHALL be announced on an interface that is made anew.

#### Scenario: A request of an impossible length
- **WHEN** a LAN host's metadata request says it is longer than any request can be
- **THEN** the request is refused, and the router stays announced

#### Scenario: The LAN's bridge made anew
- **WHEN** the LAN's interface goes down and comes up at once, with a new bridge of the same name and address
- **THEN** a LAN host finds the router by WS-Discovery and mDNS again

### Requirement: The router's name in mDNS
The router SHALL keep its mDNS name unless another host defends it when the router probes it anew, and SHALL then take the next free one. While no name is free, it SHALL wait and try its names again, and its announcement by WS-Discovery SHALL go on.

#### Scenario: Another host leaves the name
- **WHEN** another host says goodbye to the router's mDNS name, or a program answers for it from another port than mDNS's
- **THEN** the router keeps the name

#### Scenario: Another host claims the name
- **WHEN** another host answers for the name the router uses
- **THEN** the router probes the name again, and leaves it for the next one only if the other host answers again

#### Scenario: Every name taken
- **WHEN** other hosts defend every name the router tries
- **THEN** the router waits, then tries its names from the first again
