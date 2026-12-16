# services/cloudflare-tunnel Specification

## Purpose

Defines the router's connector to a Cloudflare Tunnel: its dial out to Cloudflare's edge once a tunnel is configured and after the WAN dials in anew, its restart through an outage, the image starting with no tunnel, the secrecy of the tunnel's token, a changed configuration taking effect, the connector's log, and the tunnel in the web interface.

## Requirements

### Requirement: A tunnel dialed out once configured
With a tunnel's token configured and the tunnel enabled, the router SHALL run Cloudflare's connector, which finds Cloudflare's edge by DNS and dials it outward from the WAN, and SHALL do so again once the WAN has dialed in anew. It SHALL offer no service to the internet for the tunnel. With the tunnel disabled again, the connector SHALL no longer run.

#### Scenario: Dialed once configured
- **WHEN** a tunnel's token is configured, the tunnel enabled, and the configuration reloaded
- **THEN** the connector runs, Cloudflare's edge is dialed from the WAN's address at the address and port its DNS names, and the router accepts no connection from the internet that it refused before

#### Scenario: Dialed again after a redial
- **WHEN** the WAN dials in anew and gets another address while the tunnel is enabled
- **THEN** Cloudflare's edge is dialed from the new address

#### Scenario: Disabled again
- **WHEN** the tunnel is disabled and the configuration reloaded
- **THEN** the connector no longer runs

### Requirement: The connector kept started through an outage
While the tunnel is enabled and the names of Cloudflare's edge cannot be resolved, for however long, the router SHALL keep starting the connector, so that the edge is dialed once they can be again, without a restart by hand.

#### Scenario: Dialed after its names could not be resolved
- **WHEN** the names of Cloudflare's edge cannot be resolved for longer than a service that keeps ending is restarted by default, and then can be again
- **THEN** Cloudflare's edge is dialed, with no restart by hand

### Requirement: No tunnel until configured
The image SHALL start with no tunnel, on a fresh install and after an upgrade that brings the connector: the connector SHALL NOT run and the router SHALL ask Cloudflare's edge for nothing until a tunnel is configured and enabled.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted and dialed in
- **THEN** its tunnel configuration is off and holds no token, no connector runs, and Cloudflare's edge has been dialed by no one

### Requirement: The tunnel token kept secret
The image SHALL carry no tunnel token. On the router every file that holds the token SHALL be readable by root alone, and the token MUST NOT appear in any process's arguments or in a log, with the connector's logging at its most detailed.

#### Scenario: Readable by root alone
- **WHEN** a tunnel has been configured with its token and the connector runs
- **THEN** every file on the router that holds the token is root's and readable by root alone

#### Scenario: No process's arguments
- **WHEN** the connector runs with its token
- **THEN** no process has the token among its arguments, and the connector holds it

#### Scenario: Not in the logs
- **WHEN** the connector has started with its logging at the most detailed level
- **THEN** neither the system log nor any file under the router's log directory holds the token

### Requirement: The connector without privileges
The router SHALL run the connector as a user and group of its own, not root's, with no capability in any of its sets, and SHALL keep it from gaining a privilege through a program it runs (no_new_privs).

#### Scenario: The connector's user
- **WHEN** the connector runs with its token
- **THEN** its process runs as the connector's own user, which is not root, holds no capability, effective, permitted or bounding, and has no_new_privs set

### Requirement: A changed configuration takes effect
A change to the tunnel's configuration SHALL take effect once the configuration is reloaded, without a restart by hand: a connector that runs with another token SHALL be replaced by one that runs with the new one.

#### Scenario: A new token
- **WHEN** the tunnel's token is changed while the connector runs, and the configuration reloaded
- **THEN** the connector that ran is gone and one runs with the new token

### Requirement: The connector's log in the system log
The connector SHALL log to the system log, which is bounded, and as the image configures it SHALL write no log file of its own: nothing the connector writes while it runs SHALL grow without bound in the router's memory.

#### Scenario: Logged to the system log
- **WHEN** the connector has started and dialed Cloudflare's edge
- **THEN** the system log holds the connector's lines, and the router's log directory holds no file of the connector's

### Requirement: The tunnel in the web interface
The web interface SHALL offer a page for the tunnel, in Simplified Chinese when that is the interface's language, with the tunnel's configuration and the connector's log as the system log holds it.

#### Scenario: The page and its log
- **WHEN** a logged-in administrator opens the tunnel's pages while the connector runs
- **THEN** the pages are there, and the log page's source gives the connector's lines of the system log
