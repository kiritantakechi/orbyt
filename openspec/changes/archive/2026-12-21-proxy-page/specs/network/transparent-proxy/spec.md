# Spec Delta

## MODIFIED Requirements

### Requirement: Configuration from the proxy's model
The selected backend SHALL run the configuration the proxy engine renders for it from the proxy's model, and a changed model SHALL reload it without ending its process. The full model (subscriptions, nodes and the API token) MUST NOT be preinstalled in the firmware image; its canonical copy lives in the private config repository. The backend SHALL start at boot only while its start-at-boot switch is on, and the image SHALL ship every backend off.

#### Scenario: A changed model
- **WHEN** the proxy's model is changed on the router and the engine's update runs
- **THEN** the backend reloads to apply it, the same process keeps running, and direct traffic is not interrupted during the reload

#### Scenario: Inspect the image
- **WHEN** the proxy's model in the firmware image is inspected
- **THEN** it is a template alone, without subscriptions, nodes or an API token, it leaves the API off, the backend's check of what the engine renders from it, as the backend's service would run it, passes, and no backend starts at boot

#### Scenario: Turn the proxy off
- **WHEN** the backend runs, it is stopped on the proxy's page, and its start-at-boot switch is turned off there
- **THEN** it stops, its datapath is gone, and it does not start at the next boot
