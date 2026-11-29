# Spec Delta

## ADDED Requirements

### Requirement: A client never gets a connection its target has closed
honk MAY connect to a proxied target ahead of the client the connection is for. A connection made ahead that its target has closed SHALL NOT be given to a client, whatever the target sent on it before closing: the client's connection SHALL then be made anew. A connection made ahead whose target has sent bytes and keeps it open MAY be given to a client, with those bytes.

#### Scenario: Connect repeatedly to a target that answers and closes
- **WHEN** a LAN client connects again and again, seconds apart, to a proxied target that answers each connection at once and closes it
- **THEN** no answer the client reads was made more than a second before the client connected
