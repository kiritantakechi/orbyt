# Spec Delta

## ADDED Requirements

### Requirement: No certificate asked for until configured
The image SHALL start with no certificate configured: the examples its package ships SHALL be gone, and the router SHALL ask no certificate authority for anything until one is configured.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted
- **THEN** its certificate configuration holds no certificate

## REMOVED Requirements

### Requirement: No certificate until configured
**Reason**: An upgrade that brings certificates happens on no router: the first release has them.
**Migration**: "No certificate asked for until configured" keeps its fresh install.
