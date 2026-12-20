# Spec Delta

## REMOVED Requirements

### Requirement: Configuration management
**Reason**: honk's configuration is no longer edited, in LuCI or elsewhere: the proxy engine renders it from the proxy's model (proxy-engine D5), which config-push pushes, and the image carries a template model in place of honk's template.
**Migration**: "Configuration from the proxy's model", below; the model is edited in the private config repository (`docs/ops.md`), and network/proxy-engine covers its rendering.

## ADDED Requirements

### Requirement: Configuration from the proxy's model
honk SHALL run the configuration the proxy engine renders from the proxy's model, and a changed model SHALL hot-reload honk without ending the honk process. The full model (subscriptions, nodes and the API token) MUST NOT be preinstalled in the firmware image; its canonical copy lives in the private config repository. honk SHALL start at boot only while its start-at-boot switch is on.

#### Scenario: A changed model
- **WHEN** the proxy's model is changed on the router and the engine's update runs
- **THEN** honk hot-reloads to apply it, the same honk process keeps running, and direct traffic is not interrupted during the reload

#### Scenario: Inspect the image
- **WHEN** the proxy's model in the firmware image is inspected
- **THEN** it is a template alone, without subscriptions, nodes or an API token, it leaves the API off, and honk's check of what the engine renders from it, as honk's service would run it, passes

#### Scenario: Turn the proxy off
- **WHEN** honk runs, it is stopped in LuCI, and its start-at-boot switch is turned off there
- **THEN** honk stops, no honk programs remain on the bound interfaces, and honk does not start at the next boot
