# Spec Delta

## MODIFIED Requirements

### Requirement: Fall back to direct when stopped
Whenever the active backend stops or crashes, all kernel datapath state (`tcx` programs, TUN devices, `nftables` tables, and `ip rule` entries) SHALL be removed so LAN and router traffic immediately fall back to direct kernel routing. `service stop` SHALL return once process and datapath are gone, also when the daemon hangs, while crashes SHALL respawn every 5 seconds without a give-up limit.

#### Scenario: Stop the proxy
- **WHEN** the active proxy service is stopped
- **THEN** both the daemon and its kernel datapath are gone before `stop` returns, and LAN plus router traffic flow direct over WAN

#### Scenario: sing-box killed
- **WHEN** `sing-box` is killed with `SIGKILL`
- **THEN** its TUN interface, `nftables` table, and policy routes clean up within 5 seconds, and `procd` respawn installs a single clean set of routing rules without duplicates

#### Scenario: sing-box that does not end
- **WHEN** `sing-box` is held still so that it ignores its stop signal, and its service is stopped
- **THEN** `procd` kills it once its time to end is over, and `stop` returns with its TUN interface, `nftables` tables, and policy routes removed and router traffic flowing direct over WAN

#### Scenario: A backend that ends again and again
- **WHEN** `procd`'s registered respawn settings for the running proxy backend are inspected
- **THEN** `procd` is configured to respawn 5 seconds after exit with unlimited retries
