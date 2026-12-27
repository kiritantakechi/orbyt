# Spec Delta

## ADDED Requirements

### Requirement: A service runs as it was last configured
procd SHALL run a service with the configuration it was last given: an instance whose configuration changed, in any part and by however little, SHALL run again with the new one, and one whose configuration did not change SHALL run on. A service that procd gave up after repeated crashes and that is then started again SHALL be started again after a crash as often as one started for the first time.

#### Scenario: A change of a value's last character
- **WHEN** a service is given again with the same configuration, and then with one whose environment differs in the last character of a value
- **THEN** its process runs on the first time, and a new process runs with the new value the second time

#### Scenario: A service started again after its crashes
- **WHEN** a service that ends at once is given up, and is then started again
- **THEN** procd starts it again as often as it did the first time before it gives it up
