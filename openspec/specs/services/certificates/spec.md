# services/certificates Specification

## Purpose

Defines the router's certificate from an ACME certificate authority: its issuance by the DNS-01 challenge at Cloudflare and its renewal, the web interface served with it, the secrecy of the API token it is obtained with, the image starting with no certificate configured, and the certificates in the web interface.

## Requirements

### Requirement: A certificate by DNS-01 at Cloudflare
For each enabled certificate, the router SHALL obtain a certificate for the configured names from the configured ACME certificate authority, proving control of each name by the DNS-01 challenge with a TXT record at Cloudflare. It SHALL offer no service to the internet for the challenge, and SHALL remove the challenge's record once the authority has validated it.

#### Scenario: Issued once configured
- **WHEN** a certificate is configured with its name, enabled, and the configuration reloaded
- **THEN** the router holds a certificate for the name with its key and chain, issued by the authority, and the zone holds no challenge record afterwards

### Requirement: Keys on ECDSA P-384
The router's certificates and its ACME account SHALL use ECDSA keys on the P-384 curve: the configuration's certificate names that key type, and a certificate that names none gets it by default. A key made on P-256 before SHALL be replaced by a P-384 key at its certificate's next renewal.

#### Scenario: The keys of an issued certificate
- **WHEN** the certificate has been issued
- **THEN** its private key and the ACME account's key are ECDSA keys on P-384

### Requirement: The web interface over HTTPS
With the web server configured for a certificate, the web interface SHALL be served over HTTPS with that certificate as soon as it is issued, without a restart by hand, to a client that reaches the router by the certificate's name, whatever the web server served over HTTPS before. Until then the web interface SHALL stay reachable over HTTP, and over HTTPS it answers with a certificate the router signed itself.

#### Scenario: Before the certificate is issued
- **WHEN** the web server is configured for a certificate that is not issued yet
- **THEN** the web interface answers over HTTP on the LAN, and what answers over HTTPS holds no certificate of the authority's

#### Scenario: Served once issued
- **WHEN** the certificate is issued while the web server is configured for it
- **THEN** a LAN client that connects to the router by the certificate's name over HTTPS verifies the certificate against the authority's root and gets the web interface's page

### Requirement: Renewed when due
The router SHALL check each certificate nightly and renew one that is due by the authority's renewal information, and the web server SHALL serve the renewed certificate without a restart by hand. While no certificate is due it SHALL order none and ask Cloudflare for nothing.

#### Scenario: A certificate due for renewal
- **WHEN** the nightly check runs with a certificate due for renewal
- **THEN** the router holds a new certificate for the same name, and a LAN client is served the new one

#### Scenario: A certificate not yet due
- **WHEN** the nightly check runs with no certificate due
- **THEN** Cloudflare is asked for nothing and the certificate stays as it is

### Requirement: No certificate until configured
The image SHALL start with no certificate configured, on a fresh install and after an upgrade that brings certificates: the examples its package ships SHALL be gone, a certificate the operator configured SHALL stay, and the router SHALL ask no certificate authority for anything until one is configured.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted
- **THEN** its certificate configuration holds no certificate

#### Scenario: An upgrade that brings certificates
- **WHEN** a router upgrades to the first image with certificates, or to a later one with a certificate of its own configured under an example's name
- **THEN** the package's examples are gone, and the configured certificate is kept

### Requirement: The API token kept secret
The image SHALL carry no Cloudflare API token. On the router every file that holds the token SHALL be readable by root alone, and the token MUST NOT appear in any process's arguments or in the system log, with the certificates' logging at its most detailed.

#### Scenario: Readable by root alone
- **WHEN** a certificate has been issued with the token
- **THEN** every file on the router that holds the token is root's and readable by root alone

#### Scenario: No process's arguments
- **WHEN** a certificate is issued, logging as it is
- **THEN** no process the issuance starts has the token among its arguments, none has it while a request to Cloudflare waits for its answer, and the requests carry it

#### Scenario: Not in the logs
- **WHEN** a certificate has been issued with its logging at the most detailed level
- **THEN** the system log does not hold the token

### Requirement: Certificates in the web interface
The web interface SHALL offer the certificates' configuration under Services, to an administrator, in Simplified Chinese when that is the interface's language.

#### Scenario: The issued certificates
- **WHEN** the page's backend lists the certificates
- **THEN** the issued certificate is among them, and the page is in the administrator's menu under Services, with its Simplified Chinese strings
