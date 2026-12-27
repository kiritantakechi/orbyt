# services/certificates Specification

## Purpose
Define automated ACME TLS certificate issuance and renewal via Cloudflare DNS-01 challenges, ECDSA P-384 key enforcement, zero-downtime `uhttpd` HTTPS certificate activation, strict API token confidentiality, empty factory defaults, and LuCI management.

## Requirements

### Requirement: A certificate by DNS-01 at Cloudflare
For each enabled certificate entry, the router SHALL obtain a TLS certificate covering the configured domain names from the configured ACME CA by completing DNS-01 validation via temporary TXT records at Cloudflare, exposing zero inbound internet listeners and deleting each challenge TXT record once validation finishes.

#### Scenario: Issued once configured
- **WHEN** an ACME certificate entry is configured, enabled, and reloaded
- **THEN** the router obtains the signed certificate, private key, and chain from the CA and removes the temporary DNS-01 challenge TXT record from Cloudflare

### Requirement: Keys on ECDSA P-384
Both ACME account keys and issued certificate private keys SHALL use ECDSA on the NIST `P-384` curve—defaulting omitted key-type settings to `ec-384` (`P-384`) and automatically replacing any preexisting `P-256` certificate key with a fresh `P-384` key upon its next renewal.

#### Scenario: The keys of an issued certificate
- **WHEN** an ACME certificate completes issuance
- **THEN** both the certificate's private key and the ACME account key use ECDSA `P-384`

### Requirement: The web interface over HTTPS
When `uhttpd` is configured to use an ACME certificate, LuCI SHALL begin serving that certificate over HTTPS automatically upon issuance—without requiring a manual `uhttpd` restart—to clients connecting via the certificate's hostname, replacing any prior certificate. Prior to issuance, LuCI SHALL remain reachable over HTTP while serving a local self-signed fallback certificate over HTTPS.

#### Scenario: Before the certificate is issued
- **WHEN** `uhttpd` references a configured ACME certificate that has not yet been issued
- **THEN** LuCI responds over HTTP on LAN and serves its local self-signed certificate rather than a CA-issued certificate over HTTPS

#### Scenario: Served once issued
- **WHEN** ACME issuance completes for `uhttpd`'s configured certificate
- **THEN** a LAN client connecting to LuCI over HTTPS by the certificate's domain name verifies the chain against the CA root and loads the web interface

### Requirement: Renewed when due
A nightly scheduled job SHALL evaluate configured certificates and renew any certificate due according to ACME renewal metadata, hot-reloading `uhttpd` automatically to serve the renewed certificate. When no certificate is due for renewal, the nightly check SHALL place zero ACME orders and issue zero Cloudflare API calls.

#### Scenario: A certificate due for renewal
- **WHEN** the nightly renewal check runs with an active certificate inside its renewal window
- **THEN** the router obtains a renewed certificate for that hostname and `uhttpd` serves the new certificate to HTTPS clients

#### Scenario: A certificate not yet due
- **WHEN** the nightly renewal check runs while no certificate is due for renewal
- **THEN** zero requests are sent to Cloudflare and existing certificate files remain unchanged

### Requirement: No certificate asked for until configured
Firmware images SHALL ship with zero configured ACME certificates—stripping upstream package sample sections—and MUST contact no ACME authority until an administrator configures and enables a certificate.

#### Scenario: A fresh install
- **WHEN** a freshly flashed router finishes booting
- **THEN** UCI ACME configuration contains zero certificate entries

### Requirement: The API token kept secret
Firmware images MUST NOT embed any Cloudflare API token. On a configured router, every file storing the API token SHALL have root-only permissions, and the token MUST NOT appear in process command-line arguments (`argv`) or in syslog output even at maximum ACME debug verbosity.

#### Scenario: Readable by root alone
- **WHEN** a certificate has been issued using a pushed Cloudflare API token
- **THEN** every on-disk file containing that token is owned and readable exclusively by `root`

#### Scenario: No process's arguments
- **WHEN** ACME issuance executes and sends authenticated HTTPS requests to Cloudflare
- **THEN** zero spawned processes carry the API token in `argv` at any point during execution while HTTPS requests still authenticate properly

#### Scenario: Not in the logs
- **WHEN** ACME certificate issuance runs with maximum debug logging enabled
- **THEN** the Cloudflare API token does not appear anywhere in syslog

### Requirement: Certificates in the web interface
LuCI SHALL expose ACME certificate configuration and issued-certificate status under the `Services` menu for authenticated administrators, complete with Simplified Chinese (`zh-cn`) translations.

#### Scenario: The issued certificates
- **WHEN** the LuCI certificates backend queries current certificates after issuance
- **THEN** the issued certificate is listed and the page appears under `Services` with complete Simplified Chinese strings
