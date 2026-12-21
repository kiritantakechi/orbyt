# Spec Delta

## MODIFIED Requirements

### Requirement: No port mapping until enabled
The image SHALL start with port mapping off: the router SHALL answer no UPnP, NAT-PMP or PCP request and open no port on one until the administrator enables it.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted and dialed in, and a LAN host looks for an IGD and asks for a port by NAT-PMP
- **THEN** nothing answers, and no mapping daemon runs
