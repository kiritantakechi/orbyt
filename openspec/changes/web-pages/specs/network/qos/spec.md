# Spec Delta

## ADDED Requirements

### Requirement: QoS in the web interface
The web interface SHALL show qosify's state and its classes' counters and offer its configuration, and SHALL draw each traffic class in a color of its own, in light and in dark.

#### Scenario: The QoS page
- **WHEN** a logged-in administrator opens the QoS page while the WAN is shaped
- **THEN** the page's sources report the WAN's egress shaped by cake, as the status command does

#### Scenario: Classes told apart
- **WHEN** the colors the image's theme gives the QoS page's classes are compared, in light and in dark
- **THEN** no two classes share a color
