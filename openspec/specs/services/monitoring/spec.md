# services/monitoring Specification

## Purpose
Export runtime router telemetry in Prometheus text exposition format exclusively on the LAN interface for scraping by external monitoring systems, independent of external data-disk availability.

## Requirements

### Requirement: Metrics exported on the LAN
The router SHALL serve Prometheus text-format metrics at `http://<lan-ip>:9101/metrics` covering at least CPU, memory, network interfaces, filesystems, and hardware thermal sensors (`hwmon`), and port `9101` MUST NOT be reachable from WAN.

#### Scenario: Scrape from the LAN
- **WHEN** a LAN host sends an HTTP GET request to `http://10.0.0.1:9101/metrics`
- **THEN** the endpoint returns valid Prometheus metrics covering CPU, memory, network interfaces, and filesystems

#### Scenario: Temperature metrics
- **WHEN** `/metrics` is scraped from the LAN
- **THEN** the `hwmon` collector succeeds and the kernel registers `rockchip-thermal` to expose SoC thermal zones via `hwmon` on physical boards

#### Scenario: Access from the WAN
- **WHEN** an external host on WAN attempts to connect to TCP port `9101` on the router
- **THEN** the connection is refused or dropped

### Requirement: Independent of the data disk
Prometheus metrics export SHALL remain fully operational even when no external data disk is attached.

#### Scenario: No data disk attached
- **WHEN** `/metrics` is scraped from the LAN while no USB data disk is mounted
- **THEN** the exporter responds normally including filesystem metrics for boot-disk mounts
