# Spec Delta

## ADDED Requirements

### Requirement: A menu in one case
Every entry of the image's web interface menu, those of its own apps and those of the apps it takes from LuCI and its feeds, SHALL start with a capital letter, as LuCI's own do: a page named after its software, such as honk, takes the name with a capital, and a page named after a daemon may take the name of what it does instead, as qosify's takes QoS.

#### Scenario: The menu's entries
- **WHEN** the menu entries the image installs are read
- **THEN** each title starts with a capital letter or a character that has no case
