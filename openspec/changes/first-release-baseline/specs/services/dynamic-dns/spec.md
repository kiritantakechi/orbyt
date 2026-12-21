# Spec Delta

## ADDED Requirements

### Requirement: No dynamic DNS until configured
The image SHALL start with no dynamic DNS service: the examples its package ships SHALL be gone.

#### Scenario: A fresh install
- **WHEN** a freshly installed router has booted
- **THEN** its dynamic DNS configuration holds no service

## REMOVED Requirements

### Requirement: No service until configured
**Reason**: An upgrade that brings dynamic DNS happens on no router: the first release has it.
**Migration**: "No dynamic DNS until configured" keeps its fresh install.
