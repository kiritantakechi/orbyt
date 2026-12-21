# Spec Delta

## ADDED Requirements

### Requirement: The image's own theme on a fresh install
The image SHALL ship its own LuCI theme and use it as LuCI's theme on a fresh install. An administrator's choice of theme SHALL survive upgrades. LuCI's stock theme SHALL stay installed and selectable.

#### Scenario: Fresh install
- **WHEN** a freshly installed router's management interface is opened
- **THEN** the page is drawn by the image's theme

#### Scenario: An administrator's choice across an upgrade
- **WHEN** an administrator has chosen the stock theme and a configuration-preserving upgrade follows
- **THEN** LuCI still uses the stock theme

## REMOVED Requirements

### Requirement: The image's own theme by default
**Reason**: An upgrade that brings the theme happens on no router: the first release has it.
**Migration**: "The image's own theme on a fresh install" keeps the rest.
