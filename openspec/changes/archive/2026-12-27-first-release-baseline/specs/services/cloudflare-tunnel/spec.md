# Spec Delta

## MODIFIED Requirements

### Requirement: No tunnel until configured
The image SHALL start with no tunnel: the connector SHALL NOT run and the router SHALL ask Cloudflare's edge for nothing until a tunnel is configured and enabled.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted and dialed in
- **THEN** its tunnel configuration is off and holds no token, no connector runs, and Cloudflare's edge has been dialed by no one
