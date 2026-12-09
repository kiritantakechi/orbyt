# Spec Delta

## MODIFIED Requirements

### Requirement: The image's name
The image SHALL present itself as Orbyt: Orbyt as its distribution name in its release files and in LuCI, a login banner with Orbyt's name, and, on a fresh configuration, the hostname `orbyt` and Orbyt as the SMB server's description. LuCI SHALL credit LuCI and OpenWrt as the base the system runs on.

#### Scenario: A fresh install's name
- **WHEN** a freshly installed router is asked its hostname, its SMB server's description, its release and its login banner
- **THEN** its hostname is `orbyt`, its SMB server's description is Orbyt, `/etc/os-release` and `/etc/openwrt_release` name Orbyt as the distribution, and the banner shows Orbyt
