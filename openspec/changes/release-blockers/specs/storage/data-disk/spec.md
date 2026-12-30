# Spec Delta

## MODIFIED Requirements

### Requirement: The proxy's state follows the data disk
The active proxy backend SHALL store its runtime data directory (`honk` state DB and geodata; `sing-box` cache DB) on the data disk whenever it is mounted and takes writes, falling back to `tmpfs` RAM otherwise and never touching the boot disk. Mounting or unmounting the data disk SHALL restart a running proxy backend onto the updated storage path, while respecting any explicit `stop` issued before, during, or after hotplug transitions.

#### Scenario: Boot without the data disk
- **WHEN** the router boots without a data disk while the transparent proxy is enabled
- **THEN** the proxy runs normally using `tmpfs` RAM for state and writes nothing to the internal boot disk

#### Scenario: Data disk mounted and unmounted
- **WHEN** the data disk is hot-mounted while the proxy runs, subsequently unmounted, and mounted a second time
- **THEN** the proxy backend migrates its state directory onto the data disk, back to RAM, and back onto the data disk with zero boot-disk writes

#### Scenario: Proxy stopped as the data disk goes
- **WHEN** the data disk unmounts while the proxy runs and an administrator stops the proxy before hotplug restart completes
- **THEN** the proxy backend remains stopped rather than being restarted by the hotplug event

#### Scenario: Data disk that takes no writes
- **WHEN** an enabled proxy backend restarts while the mounted data disk refuses writes, and reloads after the disk accepts them again
- **THEN** the backend first runs normally with its state in RAM, then with its state on the data disk
