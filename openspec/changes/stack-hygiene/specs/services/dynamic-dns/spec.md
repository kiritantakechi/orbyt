# Spec Delta

## MODIFIED Requirements

### Requirement: Dynamic DNS in the web interface
The web interface SHALL offer the dynamic DNS services under Services, in Simplified Chinese when that is the interface's language, with each configured service's state.

#### Scenario: The services' state
- **WHEN** the page's backend is asked for the services' state
- **THEN** it lists each configured service, the enabled one with the address its record holds, and the page is in the menu under Services, with its Simplified Chinese strings
