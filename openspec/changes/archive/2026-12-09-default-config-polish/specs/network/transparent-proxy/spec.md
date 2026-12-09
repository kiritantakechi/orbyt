# Spec Delta

## MODIFIED Requirements

### Requirement: The router's lifelines go direct
Whatever the configuration's rules say, the traffic of the router's DHCP clients, its time sync, its DNS forwarder, its Tailscale daemon and its Cloudflare tunnel's connector SHALL go direct, and so SHALL the traffic from the UDP port each WireGuard interface of the network configuration listens on, so that the router stays online, on time, resolving names and reachable while the proxy is not.

#### Scenario: Lifelines under a configuration that proxies everything
- **WHEN** honk runs with rules that send every target through the proxy, and each lifeline's process, and the WireGuard interface's listen port, reach an external target
- **THEN** the target sees the router's WAN address as the source of each

#### Scenario: A WireGuard listen port changed
- **WHEN** the WireGuard interface's listen port is changed in the network configuration while honk runs with rules that send every target through the proxy
- **THEN** traffic from the new port goes direct

### Requirement: Configuration management
honk's configuration SHALL be editable in LuCI, and saving it SHALL hot-reload honk without ending the honk process. The full configuration (subscriptions, node information and the native API token) MUST NOT be preinstalled in the firmware image; its canonical copy lives in the private config repository. honk SHALL start at boot only while its start-at-boot switch is on.

#### Scenario: Save config in LuCI
- **WHEN** the honk config is modified and saved in LuCI
- **THEN** honk hot-reloads to apply it, the same honk process keeps running, and direct traffic is not interrupted during the reload

#### Scenario: Inspect the image
- **WHEN** the honk config in the firmware image is inspected
- **THEN** it contains only a template without subscriptions, node information or a native API token, the template leaves the native API off, and honk's check of the template, as its service would run it, passes

#### Scenario: Turn the proxy off
- **WHEN** honk runs, it is stopped in LuCI, and its start-at-boot switch is turned off there
- **THEN** honk stops, no honk programs remain on the bound interfaces, and honk does not start at the next boot
