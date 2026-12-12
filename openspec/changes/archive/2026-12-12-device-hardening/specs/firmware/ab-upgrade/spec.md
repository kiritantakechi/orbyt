# Spec Delta

## ADDED Requirements

### Requirement: No forcing past the image signature
An upgrade image without a valid signature of a key the system trusts SHALL be refused also when the upgrade is forced (`sysupgrade -F`, the web interface's forced upgrade): the image check SHALL report it as one that cannot be forced.

#### Scenario: A forced upgrade with an unsigned image
- **WHEN** `sysupgrade -F` is run with an upgrade image whose signature was removed
- **THEN** the upgrade is refused, naming the missing signature, and neither slot is written
