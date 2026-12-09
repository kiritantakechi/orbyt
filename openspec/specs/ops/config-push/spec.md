# ops/config-push Specification

## Purpose
Defines how runtime configuration and secrets are stored, and how they are pushed to the device and applied: secrets are kept encrypted in a private repository, configuration is validated before a push, a failure rolls back, and configuration persists across A/B upgrades.

## Requirements

### Requirement: Secrets committed encrypted
Secrets in the private config repository (PPPoE credentials, honk's subscriptions, nodes and native API token, WireGuard private keys, the Tailscale auth key, SMB user credentials, the Cloudflare API token, the Cloudflare Tunnel token) SHALL be committed in encrypted form. Plaintext SHALL appear only temporarily, in memory or in a temporary directory on the workstation performing the push, and on the device.

#### Scenario: Scan the private repository
- **WHEN** the full history of the private config repository is checked with a secret scanner
- **THEN** no plaintext secrets are found

### Requirement: Secrets on the device for root alone
On the device, the files a push writes for a secret outside the uci configuration (its upload, honk's configuration, Tailscale's auth key) SHALL be readable by root alone, and no secret SHALL appear on a command line; the push's temporary files SHALL be gone once the push ends, however it ends.

#### Scenario: Secrets on the device
- **WHEN** a push with a honk configuration, a Tailscale login, SMB users, a dynamic DNS service, a certificate and a tunnel has ended, successfully or not
- **THEN** the push's temporary files were readable by root alone while they were there and are gone, honk's files and Tailscale's auth key are readable by root alone, no process was started with the Tailscale auth key, an SMB user's password, the Cloudflare API token or the tunnel's token among its arguments, the certificate's issuance and the tunnel's connector included, and each SMB user logs in with the password pushed

### Requirement: Repeatable push results
Pushing the same configuration repeatedly SHALL produce the same result, and MUST NOT restart services whose configuration has not changed.

#### Scenario: Repeated push
- **WHEN** the same configuration is pushed twice in a row
- **THEN** the second push restarts no services

### Requirement: A failed service's configuration restored
After the configuration is written, if a service's files cannot all be written or the service fails to reload, the push tool SHALL restore that service's pre-push configuration, reload it again, and then report the failure. The restored configuration SHALL include every file the push changed for that service, its login state and its start-at-boot switch among them, and a service the switch had off SHALL be stopped again.

#### Scenario: Service reload fails
- **WHEN** the new configuration passes validation but the corresponding service fails to reload
- **THEN** the service is restored to its pre-push configuration and runs normally, and the push tool exits nonzero and states the reason

#### Scenario: Tailscale login fails
- **WHEN** Tailscale is logged in, and a push with a Tailscale login that the control server refuses is made
- **THEN** Tailscale is logged in again as before the push, and the push tool exits nonzero and states the reason

#### Scenario: honk off before a failed push
- **WHEN** honk is off, neither running nor starting at boot, and a push with a honk configuration after which honk does not come back is made
- **THEN** honk's previous configuration is back, honk is off again, and the push tool exits nonzero and states the reason

### Requirement: Every reloaded service checked
Every service the push reloads SHALL be checked for having come back, and staying back, including that no service that ran before the push stopped. One that has not SHALL be handled as a service that failed to reload. A daemon that stops, starts or restarts by itself in the seconds before the push changes anything SHALL be named, and SHALL NOT count against any service.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push changes a configuration other than the network's, honk's or Tailscale's, and a service that ran before the push no longer runs once the configuration is applied, however long the system takes to apply it
- **THEN** that configuration is restored, the service runs again, and the push tool exits nonzero and states the reason

#### Scenario: A daemon that restarts by itself
- **WHEN** a daemon keeps ending and being started again, and a push changes honk's configuration
- **THEN** honk's new configuration stays, the push tool names the daemon and exits zero

### Requirement: Configuration persists across A/B upgrades
Configuration and secrets pushed to the device SHALL be included in the configuration backup taken during an upgrade, and SHALL still be present after the slot switch.

#### Scenario: Upgrade to the other slot
- **WHEN** a config-preserving upgrade is performed after a configuration push
- **THEN** the PPPoE, honk, WireGuard, Tailscale, and SMB configuration is all still present in the new slot

### Requirement: Proxy user config cannot set the firmware's settings
The push tool MUST reject honk user configuration that contains `lan_interface`, `wan_interface` or `data_dir`, because the firmware sets them: the interfaces honk binds, and the directory of honk's state, which follows the data disk.

#### Scenario: User config sets lan_interface
- **WHEN** a honk configuration whose user config sets `lan_interface` is pushed
- **THEN** the push fails during validation and reports that this field is managed by the firmware

#### Scenario: User config sets data_dir
- **WHEN** a honk configuration whose user config sets `data_dir` is pushed
- **THEN** the push fails during validation and reports that this field is managed by the firmware

### Requirement: SSH key authentication only
Pushes SHALL connect to the device with SSH key authentication and MUST NOT use password authentication.

#### Scenario: No SSH key configured
- **WHEN** a push is attempted while the push public key is not deployed on the device
- **THEN** the push aborts on the authentication failure and does not fall back to password login

#### Scenario: A push that restarts the SSH server
- **WHEN** a push changes a setting of the device's SSH server that restarts it, while another SSH session to the device is open
- **THEN** the push goes on in its own session and pushes every service after the SSH server's, and the other session stays open

### Requirement: The proxy's native API only with a token
The push tool MUST reject a honk configuration that enables the native API in any mode other than static-token mode, or that allows configuration writes through it, in every spelling honk takes a setting in, and one that sets a blank token.

#### Scenario: Native API with password login
- **WHEN** a honk configuration that enables the native API with password login is pushed, its value spelled in any way honk reads as true
- **THEN** the push fails during validation and reports that the native API needs a token

#### Scenario: Native API with configuration writes
- **WHEN** a honk configuration that enables the native API with a token and configuration writes is pushed, its value spelled in any way honk reads as true
- **THEN** the push fails during validation and reports that configuration writes stay off

#### Scenario: Native API with a blank token
- **WHEN** a honk configuration whose native API token is blank, even after another file's token, is pushed
- **THEN** the push fails during validation and reports the blank token

### Requirement: A push commits only its own changes
A push SHALL commit only the UCI packages its batches change, and of them only its own changes. When the device holds uncommitted changes to such a package, as LuCI holds them until they are saved, the push MUST refuse before it modifies the device, and name the package. Uncommitted changes to any other package SHALL stay as they are, uncommitted. However the push ends, it MUST leave no change of its own uncommitted.

#### Scenario: Uncommitted change to a pushed package
- **WHEN** the device holds an uncommitted change to a UCI package the push's batches change, and a push is made
- **THEN** the push aborts before modifying the device, names the package, and the change is still uncommitted

#### Scenario: Uncommitted change to another package
- **WHEN** the device holds an uncommitted change to a UCI package no batch changes, and a push applies a changed batch
- **THEN** that change is still uncommitted and its package's committed configuration is as before, and no change of the push is left uncommitted

### Requirement: Validate before changing the device
The push tool SHALL validate all configuration to be pushed, including the honk configuration, with honk's own check as honk would load it, and the UCI configuration syntax, before it modifies the device. Validation itself MUST NOT change the device, whether the configuration passes or not: it MUST leave no uncommitted UCI change behind. When validation fails, the device MUST NOT be changed in any way.

#### Scenario: Syntax error in the proxy config
- **WHEN** a honk configuration with a syntax error is pushed
- **THEN** the push aborts before modifying the device, and the device's existing configuration and services remain unchanged

#### Scenario: Configuration the proxy would refuse
- **WHEN** a honk configuration that parses but that honk refuses to load, such as one routing to a group that does not exist, is pushed
- **THEN** the push aborts before modifying the device and reports honk's reason

#### Scenario: A configuration that validates
- **WHEN** a configuration with UCI changes, its secrets among them, validates, and the push finds every service unchanged
- **THEN** the device holds no uncommitted UCI change, and none of the pushed secrets is in a file of the device's UCI change directory

### Requirement: The network and honk pushed first
A push SHALL apply the network's configuration before any other service's, and honk's next, then the others; after the network's, it SHALL wait up to a minute for the WAN to come up, so that every service after them reaches the internet over the WAN and through honk, as it will after the push. A WAN that does not come up SHALL be reported, and SHALL NOT fail the push.

#### Scenario: A push of every service
- **WHEN** a configuration is pushed to a router that has had none pushed, so that every service's is applied, a certificate's among them
- **THEN** the network's configuration is applied first and honk's second, the others after them, the WAN is up for them, and the certificate is issued
