# firmware/key-exchange Specification

## Purpose
Standardize router cryptographic transports on a single TLS stack (OpenSSL) across the web server and onboard HTTPS clients, with hybrid post-quantum key exchange enabled over both TLS 1.3 and SSH.

## Requirements

### Requirement: One TLS library
All TLS functionality in the firmware image SHALL link against OpenSSL—including `uhttpd` and `uclient-fetch` (via `ustream-ssl-openssl`), `apk`, and `curl`. The image MUST NOT ship `mbedtls` or any package linked against it.

#### Scenario: List the TLS packages
- **WHEN** installed packages in the firmware image are listed
- **THEN** `libopenssl`, `ustream-ssl-openssl`, and OpenSSL-backed `apk` are installed, and zero `mbedtls` packages or dependents exist

### Requirement: Hybrid post-quantum key exchange over TLS
Router TLS endpoints SHALL negotiate hybrid post-quantum `X25519MLKEM768` whenever supported by the peer: `uhttpd` with offering HTTPS clients, and onboard HTTPS clients (`uclient-fetch` and `curl`) against servers requiring `X25519MLKEM768`.

#### Scenario: A browser that offers ML-KEM
- **WHEN** an HTTPS client offering exclusively `X25519MLKEM768` connects to the router's web interface
- **THEN** the TLS 1.3 handshake succeeds using `X25519MLKEM768`

#### Scenario: A server that takes ML-KEM alone
- **WHEN** `uclient-fetch` and `curl` on the router fetch an HTTPS resource from a server accepting strictly `X25519MLKEM768`
- **THEN** both requests succeed over TLS 1.3 with `X25519MLKEM768`

### Requirement: Hybrid post-quantum key exchange over SSH
The router's SSH server SHALL accept both `mlkem768x25519-sha256` and `sntrup761x25519-sha512` hybrid post-quantum key-exchange algorithms from clients offering either algorithm exclusively.

#### Scenario: An SSH client that offers a post-quantum exchange alone
- **WHEN** an SSH client connects offering solely `mlkem768x25519-sha256`, followed by a client offering solely `sntrup761x25519-sha512`
- **THEN** both SSH sessions authenticate and execute remote commands cleanly
