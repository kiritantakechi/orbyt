# Spec Delta

## ADDED Requirements

### Requirement: The containers follow the data disk
When the data disk is unmounted while the system runs, every container SHALL end, as at a power cut, and nothing of what ran SHALL stay behind. Once the disk is mounted again, the declared containers SHALL start from it as after a boot, without a reboot, whatever the container runtime was doing when the disk went.

#### Scenario: Data disk pulled out while a Pod runs
- **WHEN** the data disk is pulled out while a declared Pod runs, and plugged in again later
- **THEN** the Pod's containers end while the disk is out, and the Pod runs and serves its files from the disk once it is back

#### Scenario: Data disk pulled out while a Pod starts
- **WHEN** the data disk is pulled out once the container runtime has given a starting Pod its address and before it has recorded so on the disk, and is plugged in again
- **THEN** the Pod runs and serves its files from the disk
