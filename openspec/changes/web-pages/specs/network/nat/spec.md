# Spec Delta

## ADDED Requirements

### Requirement: The NAT in the web interface
The web interface SHALL show whether einat runs and whether it sits on the WAN interface, with its public port range and inbound mark, and SHALL offer its interface and port range as settings, refusing a range that overlaps the local ephemeral ports. The mark SHALL be shown and not changed: the firewall's rules and the mark allocation table name it.

#### Scenario: The NAT's page
- **WHEN** a logged-in administrator opens the NAT's page while the WAN is connected
- **THEN** it shows einat running and attached to the WAN interface, with its port range and mark

#### Scenario: A range over the ephemeral ports
- **WHEN** the administrator enters, on the NAT's page, a port range that overlaps the local ephemeral ports
- **THEN** the page refuses to save it
