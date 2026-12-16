# Spec Delta

## REMOVED Requirements

### Requirement: A terminal on the LAN alone
**Reason**: The terminal has no port of its own (rust-daemons D3): the web server serves it, wherever and to whomever it serves the web interface, behind the interface's login.
**Migration**: "The shell behind the web interface's login", below; the web interface's own exposure, the firewall's and Cloudflare Access's, is the terminal's.

### Requirement: The system's login before the shell
**Reason**: The web interface's login, root's password, is the terminal's: a terminal opens only for a logged-in administrator's session, and its shell starts without a second login (rust-daemons D3).
**Migration**: "The shell behind the web interface's login", below.

### Requirement: Served as the web interface is
**Reason**: The terminal is served by the web server itself, over the page's own scheme and certificate (rust-daemons D2, D3): there is no instance to give a certificate, and no page that cannot show its terminal.
**Migration**: None. A template that configured a ttyd instance (`uci/ttyd.uci.tmpl`) is no longer read.

## ADDED Requirements

### Requirement: The shell behind the web interface's login
The web interface SHALL give a logged-in administrator the router's shell, as root, through the web server's own endpoint, with no port and no login of its own. A terminal SHALL be opened, typed into, resized, followed or closed only in a logged-in session, and typed into, resized or closed only in the session that opened it.

#### Scenario: A shell for a logged-in administrator
- **WHEN** a LAN host logs in to the web interface, opens a terminal and types a command
- **THEN** the command runs as root, and its output streams back

#### Scenario: Without a session
- **WHEN** a terminal is opened, typed into, resized, acknowledged, closed or followed without a logged-in session
- **THEN** each is refused

#### Scenario: Another session's terminal
- **WHEN** a session types into, resizes or closes a terminal another session opened
- **THEN** each is refused, and the terminal runs on

#### Scenario: No port of its own
- **WHEN** the router's listening sockets are read while terminals run
- **THEN** the terminal's daemon holds none

### Requirement: Output paced by the page
A terminal SHALL send its output only while a page follows it, and no more than 260 KiB past what the page acknowledged drawing (a 256 KiB window and the one read past it), so that a page that stops drawing holds the shell's output back instead of the router's memory filling.

#### Scenario: A page that stops drawing
- **WHEN** a shell writes a megabyte while its page acknowledges nothing
- **THEN** the page receives no more than 260 KiB, and the rest once it acknowledges

### Requirement: A terminal ends with its shell or its page
A terminal SHALL end when its shell exits, when its page closes it, and when no page has followed it for 30 seconds. Its page SHALL be told when the shell exits, and the shell of a terminal that ends otherwise SHALL be hung up, then killed.

#### Scenario: The shell exits
- **WHEN** the shell of a terminal a page follows exits
- **THEN** the page is told that the terminal ended, and the terminal is gone

#### Scenario: The page goes
- **WHEN** a page closes its terminal, and when a page stops following its terminal for 30 seconds
- **THEN** the terminal is gone, and so is its shell

## MODIFIED Requirements

### Requirement: The terminal restarted when it ends
The router SHALL start the terminal's daemon again when it ends unexpectedly, without a restart by hand.

#### Scenario: The server killed
- **WHEN** the terminal's daemon is killed
- **THEN** a terminal can be opened from the web interface again

### Requirement: The terminal in the web interface
The web interface SHALL offer a page with the terminal, in Simplified Chinese when that is the interface's language.

#### Scenario: The pages
- **WHEN** a logged-in administrator looks for the terminal in the web interface
- **THEN** its page is there, with its Simplified Chinese strings
