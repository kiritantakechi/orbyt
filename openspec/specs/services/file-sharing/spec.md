# services/file-sharing Specification

## Purpose
Defines the exposure scope, share directories, and access control of the in-kernel SMB server (ksmbd), which provides file sharing on the LAN while using as little memory as possible, and how the shares are announced to the LAN's hosts.

## Requirements

### Requirement: LAN-only service
The SMB service SHALL be offered only on the LAN interface. It MUST NOT be reachable from the WAN, WireGuard, or Tailscale.

#### Scenario: Access from the LAN
- **WHEN** a LAN client connects to `smb://10.0.0.1`
- **THEN** the share list is visible

#### Scenario: Access from the WAN or VPN
- **WHEN** the router's port 445 is connected to from the WAN side, from a WireGuard device, and from a tailnet device in turn
- **THEN** the connection is refused in all three cases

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

### Requirement: Sessions that outlast a reload
A change of the router's configuration that leaves the SMB service's own as it was, and a LAN link lost for a moment, SHALL NOT end a client's session or a copy under way.

#### Scenario: A copy through a change of the router's configuration
- **WHEN** a LAN client copies a file into a share, and the router's system configuration is changed and applied meanwhile
- **THEN** the copy ends well, and the file is whole

### Requirement: Authentication required
Access to shares SHALL require a username and password, and anonymous access MUST NOT be allowed. Credentials for share users MUST NOT be preset in the image.

#### Scenario: Anonymous access
- **WHEN** a client tries to connect to a share anonymously
- **THEN** the connection is refused

### Requirement: Protocol version
The SMB service SHALL offer only the SMB 3 protocol and MUST NOT accept SMB 1.

#### Scenario: Connect with an SMB 1 client
- **WHEN** a client that supports only SMB 1 tries to connect
- **THEN** negotiation fails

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

### Requirement: The announcer without privileges
The router SHALL run the announcer as a user of its own with no capability, and SHALL keep it from gaining one through a program it runs (no_new_privs).

#### Scenario: Inspect the announcer's privileges
- **WHEN** the shares are served
- **THEN** the announcer runs as the user orbyt-discovery with no capability in its effective, permitted and bounding sets, and has no_new_privs set
