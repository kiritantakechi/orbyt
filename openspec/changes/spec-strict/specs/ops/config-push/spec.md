# Spec Delta

## REMOVED Requirements

### Requirement: Secrets stored encrypted
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "Secrets committed encrypted" and "Secrets on the device for root alone", below, hold its text and its scenarios between them.

### Requirement: Roll back on service failure
**Reason**: It states several behaviors in one text, longer than strict validation takes (spec-strict D1). A modified requirement keeps every scenario it had, so the requirement is replaced whole.
**Migration**: "A failed service's configuration restored" and "Every reloaded service checked", below, hold its text and its scenarios between them.

## ADDED Requirements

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
Every service the push reloads SHALL be checked for having come back, and staying back, including that no service that ran before the push stopped. One that has not SHALL be handled as a service that failed to reload.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push changes a configuration other than the network's, honk's or Tailscale's, and a service that ran before the push no longer runs once the configuration is applied, however long the system takes to apply it
- **THEN** that configuration is restored, the service runs again, and the push tool exits nonzero and states the reason
