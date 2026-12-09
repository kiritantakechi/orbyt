# Spec Delta

## ADDED Requirements

### Requirement: The network and honk pushed first
A push SHALL apply the network's configuration before any other service's, and honk's next, then the others; after the network's, it SHALL wait up to a minute for the WAN to come up, so that every service after them reaches the internet over the WAN and through honk, as it will after the push. A WAN that does not come up SHALL be reported, and SHALL NOT fail the push.

#### Scenario: A push of every service
- **WHEN** a configuration is pushed to a router that has had none pushed, so that every service's is applied, a certificate's among them
- **THEN** the network's configuration is applied first and honk's second, the others after them, the WAN is up for them, and the certificate is issued

## MODIFIED Requirements

### Requirement: Every reloaded service checked
Every service the push reloads SHALL be checked for having come back, and staying back, including that no service that ran before the push stopped. One that has not SHALL be handled as a service that failed to reload. A daemon that stops, starts or restarts by itself in the seconds before the push changes anything SHALL be named, and SHALL NOT count against any service.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push changes a configuration other than the network's, honk's or Tailscale's, and a service that ran before the push no longer runs once the configuration is applied, however long the system takes to apply it
- **THEN** that configuration is restored, the service runs again, and the push tool exits nonzero and states the reason

#### Scenario: A daemon that restarts by itself
- **WHEN** a daemon keeps ending and being started again, and a push changes honk's configuration
- **THEN** honk's new configuration stays, the push tool names the daemon and exits zero
