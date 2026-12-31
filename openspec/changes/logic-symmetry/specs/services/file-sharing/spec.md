# Spec Delta

## MODIFIED Requirements

### Requirement: The router's name in mDNS
`orbyt-discovery` SHALL answer each probe for its `.local` mDNS hostname that comes 250 ms or more after its last answer, and SHALL retain that name unless a peer explicitly defends it on standard mDNS port `5353` during probing, in which case it SHALL advance to the next numbered candidate (`<host>-2`, etc.). If every candidate name is defended simultaneously, it SHALL back off and retry from the base name while keeping WS-Discovery active uninterrupted.

#### Scenario: Another host leaves the name
- **WHEN** a LAN peer sends an mDNS goodbye packet for the router's `.local` name or sends spoofed replies from a non-`5353` source port
- **THEN** `orbyt-discovery` retains its current `.local` hostname

#### Scenario: Another host claims the name
- **WHEN** another LAN host answers on port `5353` claiming the router's active `.local` hostname
- **THEN** `orbyt-discovery` re-probes the name and switches to the next numbered fallback strictly if the peer defends it again

#### Scenario: Every name taken
- **WHEN** LAN peers defend every numbered fallback hostname tried by `orbyt-discovery`
- **THEN** `orbyt-discovery` pauses before retrying the sequence from the base name while keeping WS-Discovery active

#### Scenario: Another host probes for the name
- **WHEN** a LAN host probes for the router's active `.local` hostname less than a second after `orbyt-discovery` last multicast it
- **THEN** `orbyt-discovery` defends the name before the host's third probe has gone unanswered
