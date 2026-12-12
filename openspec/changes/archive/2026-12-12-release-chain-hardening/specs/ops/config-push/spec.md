# Spec Delta

## MODIFIED Requirements

### Requirement: Secrets committed encrypted
Secrets in the private config repository (PPPoE credentials, honk's subscriptions, nodes and token, WireGuard keys, the Tailscale auth key, SMB credentials, Cloudflare's tokens) and the Pods' declarations SHALL be committed encrypted, and the repository SHALL ignore every file the push does not read. Plaintext SHALL appear only for a while, in memory or a temporary directory of the workstation that pushes, never on its work volume, and on the device.

#### Scenario: Scan the private repository
- **WHEN** the full history of the private config repository is checked with a secret scanner
- **THEN** no plaintext secrets are found

#### Scenario: A Pod in plain text
- **WHEN** a Pod's declaration is in the private repository unencrypted
- **THEN** the push stops before it changes the device, naming the file to encrypt

### Requirement: Secrets on the device for root alone
On the device, the files a push writes for a secret outside the uci configuration (its upload, honk's configuration) SHALL be readable by root alone, and no secret SHALL appear on a command line. Tailscale's auth key SHALL be gone once its login succeeded, and the push's temporary files once the push ends, however it ends.

#### Scenario: Secrets on the device
- **WHEN** a push with a honk configuration, a Tailscale login, SMB users, a dynamic DNS service, a certificate and a tunnel has ended, successfully or not
- **THEN** the push's temporary files were readable by root alone while they were there and are gone, honk's files are readable by root alone, Tailscale's auth key is gone, no process was started with the Tailscale auth key, an SMB user's password, the Cloudflare API token or the tunnel's token among its arguments, the certificate's issuance and the tunnel's connector included, and each SMB user logs in with the password pushed

## ADDED Requirements

### Requirement: Only the router whose host key is pinned
The push tool SHALL connect to the router only when it presents the SSH host key pinned in the private repository. With another key, or with none pinned, the push MUST stop before it sends anything, and without a pinned key it SHALL name the command that pins one.

#### Scenario: A router whose host key is not the pinned one
- **WHEN** a push runs with a host key pinned other than the router's
- **THEN** it stops before it sends anything, and the device is unchanged

#### Scenario: No host key pinned
- **WHEN** a push runs with no host key pinned
- **THEN** it stops before it connects, naming `just config-trust` with the router's address

### Requirement: Values for a shell or an account in their form
Before it changes the device, the push tool SHALL refuse a value that reaches a shell or an account unless it has its form: Tailscale's login server an `https` URL of letters, digits and `.:/_~-`, a share user's name a system user name, and each password a single non-empty line.

#### Scenario: A value that would reach a shell or an account
- **WHEN** a push names a login server with a shell's characters, a share user whose name is no user name, or a password over two lines
- **THEN** it stops before it changes the device, naming the value's form

### Requirement: Share users are accounts of their own
A share user SHALL be an account of its own, with the shares' user and group ID. A push that names an existing account of the system, such as a service's, as a share user MUST leave that account unchanged and fail, its share configuration restored.

#### Scenario: A share user named as a system account
- **WHEN** a push names a system account, such as `network`, as an SMB user
- **THEN** the account is unchanged, the push fails naming it, and the share configuration is restored
