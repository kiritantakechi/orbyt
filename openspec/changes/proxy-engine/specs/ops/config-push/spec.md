# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: The network and honk pushed first`
- TO: `### Requirement: The network and the proxy pushed first`

## MODIFIED Requirements

### Requirement: Secrets committed encrypted
Secrets in the private config repository (PPPoE credentials, the proxy's model with its subscriptions, nodes and API token, WireGuard keys, the Tailscale auth key, SMB credentials, Cloudflare's tokens) and the Pods' declarations SHALL be committed encrypted, and the repository SHALL ignore every file the push does not read. Plaintext SHALL appear only for a while, in memory or a temporary directory of the workstation that pushes, never on its work volume, and on the device.

#### Scenario: Scan the private repository
- **WHEN** the full history of the private config repository is checked with a secret scanner
- **THEN** no plaintext secrets are found

#### Scenario: A Pod in plain text
- **WHEN** a Pod's declaration is in the private repository unencrypted
- **THEN** the push stops before it changes the device, naming the file to encrypt

#### Scenario: The proxy's model in plain text
- **WHEN** a file of the proxy's model is in the private repository unencrypted
- **THEN** the push stops before it changes the device, naming the file to encrypt

### Requirement: Secrets on the device for root alone
On the device, the files a push writes for a secret outside the uci configuration (its upload, the proxy's model, honk's configuration) SHALL be readable by root alone, and no secret SHALL appear on a command line. Tailscale's auth key SHALL be gone once its login succeeded, and the push's temporary files once the push ends, however it ends.

#### Scenario: Secrets on the device
- **WHEN** a push with a proxy model, a Tailscale login, SMB users, a dynamic DNS service, a certificate and a tunnel has ended, successfully or not
- **THEN** the push's temporary files were readable by root alone while they were there and are gone, the proxy's model and honk's files are readable by root alone, Tailscale's auth key is gone, no process was started with the Tailscale auth key, an SMB user's password, the Cloudflare API token or the tunnel's token among its arguments, the certificate's issuance and the tunnel's connector included, and each SMB user logs in with the password pushed

### Requirement: A failed service's configuration restored
After the configuration is written, if a service's files cannot all be written or the service fails to reload, the push tool SHALL restore that service's pre-push configuration, reload it again, and then report the failure. The restored configuration SHALL include every file the push changed for that service, its login state and its start-at-boot switch among them, and a service the switch had off SHALL be stopped again.

#### Scenario: Service reload fails
- **WHEN** the new configuration passes validation but the corresponding service fails to reload
- **THEN** the service is restored to its pre-push configuration and runs normally, and the push tool exits nonzero and states the reason

#### Scenario: Tailscale login fails
- **WHEN** Tailscale is logged in, and a push with a Tailscale login that the control server refuses is made
- **THEN** Tailscale is logged in again as before the push, and the push tool exits nonzero and states the reason

#### Scenario: honk off before a failed push
- **WHEN** honk is off, neither running nor starting at boot, and a push with a proxy model after which honk does not come back is made
- **THEN** the proxy's previous model and honk's previous configuration are back, honk is off again, and the push tool exits nonzero and states the reason

### Requirement: Every reloaded service checked
Every service the push reloads SHALL be checked for having come back, and staying back, including that no service that ran before the push stopped. One that has not SHALL be handled as a service that failed to reload. A daemon that stops, starts or restarts by itself in the seconds before the push changes anything SHALL be named, and SHALL NOT count against any service.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push changes a configuration other than the network's, the proxy's or Tailscale's, and a service that ran before the push no longer runs once the configuration is applied, however long the system takes to apply it
- **THEN** that configuration is restored, the service runs again, and the push tool exits nonzero and states the reason

#### Scenario: A daemon that restarts by itself
- **WHEN** a daemon keeps ending and being started again, and a push changes the proxy's model
- **THEN** the proxy's new model stays, the push tool names the daemon and exits zero

### Requirement: Configuration persists across A/B upgrades
Configuration and secrets pushed to the device SHALL be included in the configuration backup taken during an upgrade, and SHALL still be present after the slot switch.

#### Scenario: Upgrade to the other slot
- **WHEN** a config-preserving upgrade is performed after a configuration push
- **THEN** the PPPoE configuration, the proxy's model, and the WireGuard, Tailscale and SMB configuration are all still present in the new slot

### Requirement: Proxy user config cannot set the firmware's settings
The push tool MUST reject a proxy model that sets the firmware's settings, such as honk's `lan_interface`, `wan_interface` or `data_dir`: the interfaces honk binds, and the directory of honk's state, which follows the data disk. The model has no key for them, and refuses each as a key it does not know.

#### Scenario: User config sets lan_interface
- **WHEN** a proxy model that sets `lan_interface` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: User config sets data_dir
- **WHEN** a proxy model that sets `data_dir` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

### Requirement: The proxy's native API only with a token
The push tool MUST reject a proxy model whose API takes a password login or configuration writes, which the model has no key for, and one that sets a blank token: the API runs in static-token mode alone.

#### Scenario: Native API with password login
- **WHEN** a proxy model whose API sets password login is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: Native API with configuration writes
- **WHEN** a proxy model whose API sets configuration writes is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: Native API with a blank token
- **WHEN** a proxy model whose API token is blank is pushed
- **THEN** the push fails during validation and reports the blank token

### Requirement: Validate before changing the device
The push tool SHALL validate all configuration to be pushed, the proxy's model with the engine's check and with honk's own check of what it renders, as honk would load it, and the UCI configuration syntax, before it modifies the device. Validation itself MUST NOT change the device, whether the configuration passes or not: it MUST leave no uncommitted UCI change behind. When validation fails, the device MUST NOT be changed in any way.

#### Scenario: Syntax error in the proxy config
- **WHEN** a proxy model with a syntax error is pushed
- **THEN** the push aborts before modifying the device, naming the file, and the device's existing configuration and services remain unchanged

#### Scenario: Configuration the proxy would refuse
- **WHEN** a proxy model that parses but that the engine refuses to render, such as one routing to a group that does not exist, is pushed
- **THEN** the push aborts before modifying the device and reports the engine's reason

#### Scenario: A configuration that validates
- **WHEN** a configuration with UCI changes, its secrets among them, validates, and the push finds every service unchanged
- **THEN** the device holds no uncommitted UCI change, and none of the pushed secrets is in a file of the device's UCI change directory

### Requirement: The network and the proxy pushed first
A push SHALL apply the network's configuration before any other service's, and the proxy's next, then the others; after the network's, it SHALL wait up to a minute for the WAN to come up, so that every service after them reaches the internet over the WAN and through the proxy, as it will after the push. A WAN that does not come up SHALL be reported, and SHALL NOT fail the push.

#### Scenario: A push of every service
- **WHEN** a configuration is pushed to a router that has had none pushed, so that every service's is applied, a certificate's among them
- **THEN** the network's configuration is applied first and the proxy's second, the others after them, the WAN is up for them, and the certificate is issued
