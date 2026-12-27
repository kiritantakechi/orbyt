# Spec Delta

## MODIFIED Requirements

### Requirement: Every service started again when it ends
procd SHALL start every service that runs for good again when its process ends, and the service SHALL then listen on every port and offer every ubus object it did before. The message bus itself is left out: its clients connect to it once. A service that ends by design, a sync or a check, MAY stay ended. A signal that reaches a service while it starts, as a reload sends, SHALL NOT keep it from running.

#### Scenario: Every running service killed
- **WHEN** each running instance of every service that runs for good is killed with SIGKILL, one at a time, on a router online with the transparent proxy, the data disk and a Pod
- **THEN** procd starts each again, and each listens on every port and offers every ubus object it did before

#### Scenario: A service signalled while it starts
- **WHEN** dnsmasq, which runs in a jail, is restarted and signalled repeatedly while the jail is set up
- **THEN** it listens on every port and offers every ubus object it did before

#### Scenario: A jail signalled while it waits for the message bus
- **WHEN** a jail starts while the message bus does not answer, gets a signal, and the bus then answers
- **THEN** the jail's program runs
