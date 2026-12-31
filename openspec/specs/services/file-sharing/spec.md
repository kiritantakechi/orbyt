# services/file-sharing Specification

## Purpose
Define low-memory in-kernel SMB 3 file sharing (`ksmbd`) restricted strictly to the LAN, backed exclusively by mounted `shares` data-disk directories, authenticated per user, resilient across unrelated config reloads, and advertised automatically to Windows and Apple LAN clients by unprivileged `orbyt-discovery`.

## Requirements

### Requirement: LAN-only service
The `ksmbd` SMB server SHALL bind and accept connections strictly on the LAN interface and MUST be unreachable from WAN, WireGuard (`wg0`), and Tailscale (`tailscale0`).

#### Scenario: Access from the LAN
- **WHEN** a LAN client connects to `smb://10.0.0.1`
- **THEN** configured SMB shares are accessible

#### Scenario: Access from the WAN or VPN
- **WHEN** TCP port `445` on the router is probed sequentially from WAN, a WireGuard peer, and a tailnet peer
- **THEN** all three connection attempts are refused or blocked

### Requirement: Shares on the data disk
Every SMB share SHALL point inside the data disk's `shares` subvolume. Whenever the data disk is absent—either at boot or following a runtime unmount regardless of unmount-hook duration—`ksmbd` MUST stop serving shares immediately so zero writes spill onto the boot disk, resuming automatically once remounted. A share directory nested beneath multiple mount points SHALL be served strictly while every enclosing mount point is mounted.

#### Scenario: Data disk absent
- **WHEN** the router boots with no data disk attached
- **THEN** `ksmbd` remains inactive and zero SMB shares are exported

#### Scenario: Data disk removed while sharing
- **WHEN** the data disk is hot-unplugged while `ksmbd` is actively serving shares
- **THEN** `ksmbd` stops accepting LAN connections within seconds, zero files land on the boot disk, and shares return automatically once the data disk remounts

#### Scenario: Data disk removed while an unmount script runs
- **WHEN** the data disk is unplugged while a slow pre-unmount hook runs for several seconds and an SMB service reload fires concurrently
- **THEN** `ksmbd` remains stopped once unmount completes with zero fallback writes to the boot disk

#### Scenario: Share within a disk within another
- **WHEN** a configured share path sits beneath an inner sub-mount that is unmounted while the outer mount remains active, and `ksmbd` reloads
- **THEN** that unmounted nested share is omitted from exported shares

### Requirement: Shares follow a disk that drops out
An unmount of the data disk SHALL restart `ksmbd`, also when the disk is mounted again before the service has reacted, so no client goes on writing to the mount that is gone. Open SMB sessions end with that restart.

#### Scenario: Data disk gone for a moment
- **WHEN** the data disk drops out and remounts at once while a LAN client keeps its SMB connection open, and a client then writes to the share
- **THEN** the write lands on the mounted data disk

### Requirement: Sessions that outlast a reload
Applying unrelated router UCI changes (leaving SMB configuration untouched) or experiencing brief LAN link flaps SHALL NOT drop established SMB sessions or abort in-flight file transfers.

#### Scenario: A copy through a change of the router's configuration
- **WHEN** a LAN client streams a large file upload to an SMB share while unrelated system UCI settings are modified and reloaded
- **THEN** the file transfer completes uninterrupted and the uploaded file verifies intact

### Requirement: Authentication required
All SMB share access SHALL require valid per-user credentials; anonymous/guest SMB sessions MUST be rejected, and shipped firmware images MUST NOT contain preset SMB user passwords.

#### Scenario: Anonymous access
- **WHEN** a LAN client attempts an anonymous/guest SMB share connection
- **THEN** `ksmbd` rejects the unauthenticated session

### Requirement: Protocol version
`ksmbd` SHALL negotiate strictly SMB 3 dialects and MUST reject legacy SMB 1 connections.

#### Scenario: Connect with an SMB 1 client
- **WHEN** a client offering solely SMB 1 attempts to negotiate a session
- **THEN** protocol negotiation fails

### Requirement: The router announced with its shares
While `ksmbd` is actively exporting shares, `orbyt-discovery` SHALL advertise the router on each served LAN interface via WS-Discovery (for Windows) and mDNS/DNS-SD `_smb._tcp` (for Apple/macOS) using the router's hostname and SMB workgroup, silencing announcements immediately whenever zero shares are active. Binding mDNS MUST coexist cleanly with the proxy's loopback DNS listener (`127.0.0.1:5353`) regardless of startup order.

#### Scenario: Found by Windows
- **WHEN** a LAN client sends a WS-Discovery multicast probe and fetches device metadata from the responding endpoint
- **THEN** `orbyt-discovery` responds advertising the router's hostname and configured SMB workgroup

#### Scenario: Found by Apple devices
- **WHEN** a LAN client queries mDNS for `_smb._tcp.local` services and resolves the advertised target host
- **THEN** the router appears on port `445` and its `.local` hostname resolves to the router's LAN IP

#### Scenario: Announced beside the proxy's DNS listener
- **WHEN** the proxy starts binding `127.0.0.1:5353` while `orbyt-discovery` is running, followed by an SMB restart while the proxy stays active
- **THEN** the proxy datapath initializes cleanly and both WS-Discovery and mDNS continue advertising the router

#### Scenario: Nothing announced without the shares
- **WHEN** the data disk is unplugged while SMB shares were previously advertised
- **THEN** `orbyt-discovery` ceases answering WS-Discovery and mDNS queries immediately

### Requirement: Announced addresses that stay
mDNS address records advertised for SMB discovery SHALL include strictly the router's LAN IPv4 address and IPv6 Unique Local Addresses (ULA), omitting delegated ISP GUA prefixes that can change or renumber across WAN redials.

#### Scenario: A provider's prefix on the LAN
- **WHEN** `br-lan` holds both a delegated ISP global IPv6 address and a local IPv6 ULA
- **THEN** `orbyt-discovery` advertises strictly the ULA (alongside IPv4) and omits the ISP-delegated address

### Requirement: An announcement that lasts
While shares remain active, `orbyt-discovery` SHALL withstand malformed or oversized client packets without crashing and SHALL automatically rebind multicast listeners whenever `br-lan` is torn down and recreated.

#### Scenario: A request of an impossible length
- **WHEN** a LAN host sends an HTTP/SOAP WS-Discovery request declaring an invalid oversized `Content-Length`
- **THEN** `orbyt-discovery` rejects the malformed request and continues answering subsequent discovery probes

#### Scenario: The LAN's bridge made anew
- **WHEN** `br-lan` bounces down and is recreated under the same interface name and IP address
- **THEN** `orbyt-discovery` reattaches automatically and answers WS-Discovery and mDNS queries on the new bridge

### Requirement: The router's name in mDNS
`orbyt-discovery` SHALL answer each probe for its `.local` mDNS hostname that comes 250 ms or more after its last answer, and SHALL retain that name unless a peer explicitly defends it on standard mDNS port `5353` during probing, in which case it SHALL advance to the next numbered candidate (`<host>-2`, etc.). If every candidate name is defended simultaneously, it SHALL back off and retry from the base name while keeping WS-Discovery active uninterrupted.

#### Scenario: Another host leaves the name
- **WHEN** a LAN peer sends an mDNS goodbye packet for the router's `.local` name or sends spoofed replies from a non-`5353` source port
- **THEN** `orbyt-discovery` retains its current `.local` hostname

#### Scenario: Another host claims the name
- **WHEN** another LAN host answers on port `5353` claiming the router's active `.local` hostname
- **THEN** `orbyt-discovery` re-probes the name and switches to the next numbered fallback strictly if the peer defends it again

#### Scenario: Every name taken
- **WHEN** LAN peers defend every numbered fallback hostname tried by `orbyt-discovery`
- **THEN** `orbyt-discovery` pauses before retrying the sequence from the base name while keeping WS-Discovery active

#### Scenario: Another host probes for the name
- **WHEN** a LAN host probes for the router's active `.local` hostname less than a second after `orbyt-discovery` last multicast it
- **THEN** `orbyt-discovery` defends the name before the host's third probe has gone unanswered

### Requirement: The announcer without privileges
`orbyt-discovery` SHALL execute under the dedicated non-root `orbyt-discovery` account holding zero Linux capabilities across effective, permitted, and bounding sets, with `no_new_privs` enforced.

#### Scenario: Inspect the announcer's privileges
- **WHEN** `/proc/<pid>/status` of `orbyt-discovery` is inspected while shares are active
- **THEN** it runs as user `orbyt-discovery` with empty effective, permitted, and bounding capability sets and `NoNewPrivs` equal to `1`
