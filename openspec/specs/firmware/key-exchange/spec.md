# firmware/key-exchange Specification

## Purpose

Defines how the router agrees on keys with its peers: one TLS library, OpenSSL, for its web server and its own HTTPS clients, and a hybrid post-quantum key exchange over TLS and SSH with a peer that offers one.

## Requirements

### Requirement: One TLS library
The image's TLS SHALL be OpenSSL's: the web server and uclient-fetch through ustream-ssl, apk and curl SHALL use it. The image MUST NOT contain mbedTLS.

#### Scenario: List the TLS packages
- **WHEN** the image's installed packages are listed
- **THEN** none is mbedTLS or built on it, and ustream-ssl, apk and OpenSSL's library are installed in their OpenSSL builds

### Requirement: Hybrid post-quantum key exchange over TLS
The router SHALL agree on X25519MLKEM768 with a TLS peer that offers or accepts it: its web server with a client that offers it, and its own HTTPS clients, uclient-fetch and curl, with a server that takes nothing else.

#### Scenario: A browser that offers ML-KEM
- **WHEN** a client that offers X25519MLKEM768 alone opens the web interface over HTTPS
- **THEN** the handshake completes over TLS 1.3 with X25519MLKEM768

#### Scenario: A server that takes ML-KEM alone
- **WHEN** the router fetches a page with uclient-fetch, and with curl, from a server that takes X25519MLKEM768 and no other group
- **THEN** both fetches get the page, and the server agreed on X25519MLKEM768

### Requirement: Hybrid post-quantum key exchange over SSH
The router's SSH server SHALL accept mlkem768x25519-sha256 and sntrup761x25519-sha512, each from a client that offers it alone.

#### Scenario: An SSH client that offers a post-quantum exchange alone
- **WHEN** an SSH client offering only mlkem768x25519-sha256, then one offering only sntrup761x25519-sha512, logs in
- **THEN** each runs its command
