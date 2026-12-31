# Spec Delta

## ADDED Requirements

### Requirement: Nodes keep the protection their links ask for
`orbyt-proxy` SHALL render a node with TLS or REALITY whenever its link asks for it, by `security`, by a `tls` flag, or by REALITY's settings alone, and SHALL have the certificate checked for the link's `sni`, else for its `host`. It MUST leave out, with the reason, a node whose TLS settings contradict each other or cannot be read, and one with a certificate pin or ECH that the selected backend cannot apply.

#### Scenario: TLS asked for in another way
- **WHEN** one link asks for TLS by `tls=1`, one for REALITY by its public key alone, and one names its server by `host` alone
- **THEN** both backends dial the first over TLS, the second over REALITY, and check the third's certificate for that host

#### Scenario: A protection that cannot be applied
- **WHEN** links pin a certificate, set ECH, or set `tls=0` beside `security=tls`
- **THEN** each backend that cannot apply the setting leaves the node out and names the setting
