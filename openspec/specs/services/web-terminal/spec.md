# services/web-terminal Specification

## Purpose

Defines the terminal for the router's shell in the web interface: where it is served, its login, the scheme and certificate it is served with, its restart when it ends, and its page.

## Requirements

### Requirement: A terminal on the LAN alone
The router SHALL serve a terminal for its shell to browsers on the LAN, from the first boot, after each boot and after the LAN's interface was set up anew. The terminal MUST NOT be reachable from the WAN.

#### Scenario: Served to the LAN
- **WHEN** a LAN host opens the terminal's port on the router's LAN address
- **THEN** the terminal's page is returned, and a session can be opened

#### Scenario: Refused from the WAN
- **WHEN** the terminal's ports are accessed from the WAN side
- **THEN** the connections are refused

#### Scenario: After the LAN was set up anew
- **WHEN** the LAN's interface has been restarted
- **THEN** the terminal is served to the LAN again, with no restart by hand

### Requirement: The system's login before the shell
A session of the terminal SHALL begin at the system's login, as a session over SSH does: with a password set for root, a shell SHALL be given only after that password.

#### Scenario: Root logs in
- **WHEN** a session is opened and root logs in
- **THEN** the session runs root's shell

#### Scenario: A wrong password
- **WHEN** root has a password, a session is opened and another password is given
- **THEN** the session gets no shell

### Requirement: Served as the web interface is
The terminal SHALL be served over plain HTTP, and over TLS by an instance that is given a certificate. The web interface's page SHALL show the terminal that is served over the scheme the page itself was opened with; where a page opened over HTTPS has none, it SHALL say so and offer the plain terminal in a tab of its own, not a frame the browser leaves empty. A certificate issued or renewed for an instance's files SHALL be served by the terminal without a restart by hand.

#### Scenario: Over TLS with the web server's certificate
- **WHEN** an instance is configured with the web server's certificate and key, and a LAN host opens its port
- **THEN** the certificate served is the one the web interface serves

#### Scenario: The page follows its scheme
- **WHEN** a logged-in administrator opens the terminal's page while a plain instance and a TLS instance run, in a web interface opened over HTTPS and in one opened over HTTP
- **THEN** the page shows the TLS instance's terminal in the first and the plain instance's in the second

#### Scenario: No terminal over the page's scheme
- **WHEN** the terminal's page is opened in a web interface opened over HTTPS while only a plain instance runs
- **THEN** the page says that it cannot show that terminal, and links to it

#### Scenario: A new certificate
- **WHEN** the certificate of a TLS instance is replaced and the certificate's issuance announced
- **THEN** the instance's port serves the new certificate

### Requirement: The terminal restarted when it ends
The router SHALL start the terminal's server again when it ends unexpectedly, without a restart by hand.

#### Scenario: The server killed
- **WHEN** the terminal's server is killed
- **THEN** the terminal is served to the LAN again

### Requirement: The terminal in the web interface
The web interface SHALL offer a page with the terminal and one with its configuration, in Simplified Chinese when that is the interface's language.

#### Scenario: The pages
- **WHEN** a logged-in administrator looks for the terminal in the web interface
- **THEN** its pages are there, with their Simplified Chinese strings
