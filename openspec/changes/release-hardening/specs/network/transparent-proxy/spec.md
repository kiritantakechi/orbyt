# Spec Delta

## MODIFIED Requirements

### Requirement: A start that needs nothing from the internet
Proxy backends SHALL start immediately and attach their kernel datapath even when remote rule-set lists are unreachable (such as at early boot before WAN dial-up). An unfetched list SHALL match nothing while background retries poll at least once per minute until it is fetched; a rule that names it SHALL still apply to the domains and addresses it names itself.

#### Scenario: A list that cannot be fetched
- **WHEN** routing rules reference a remote rule list whose download endpoint is unreachable and the backend starts
- **THEN** the backend attaches its datapath immediately and routes non-list proxied destinations through the proxy node

#### Scenario: A domain beside a list that cannot be fetched
- **WHEN** a `direct` rule names both a domain and a list whose download endpoint is unreachable, all other traffic is proxied, and a LAN client requests that domain
- **THEN** the connection goes direct
