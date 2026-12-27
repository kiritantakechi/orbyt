# firmware/base-system Specification

## Purpose
Define the firmware's factory defaults and basic user experience: management address, web management interface, interface language, interactive shell, memory compression, and password policy, plus the components that are explicitly excluded.

## Requirements

### Requirement: Default LAN address
Without preserved configuration, the default LAN address SHALL be 10.0.0.1/24, and the address in failsafe mode SHALL also be 10.0.0.1. A config-preserving upgrade MUST NOT overwrite a LAN address the user has set.

#### Scenario: Fresh install
- **WHEN** the router boots for the first time after flashing, with no preserved configuration
- **THEN** the address of br-lan is 10.0.0.1/24

#### Scenario: Enter failsafe mode
- **WHEN** the router enters failsafe mode
- **THEN** the router is reachable at 10.0.0.1

#### Scenario: Config-preserving upgrade
- **WHEN** the user changes the LAN address to a different address and then performs a config-preserving upgrade
- **THEN** after the upgrade, the LAN address is still the one the user set

### Requirement: Web management interface
LuCI SHALL be served by uhttpd with ucode and ship the Simplified Chinese language pack; the interface language SHALL stay at LuCI's default `auto` and follow the browser's language setting. The image MUST NOT contain nginx or uwsgi.

#### Scenario: Open the management interface
- **WHEN** a browser whose language is set to Simplified Chinese opens `http://10.0.0.1` on the LAN
- **THEN** uhttpd returns the LuCI page, and the interface language is Simplified Chinese

#### Scenario: No nginx or uwsgi
- **WHEN** the packages installed in the image are listed
- **THEN** neither nginx nor uwsgi is among them

### Requirement: Interactive shell
The root login shell SHALL be `/bin/ash`. An interactive login session SHALL switch to zsh automatically when zsh is available, loading the autosuggestions and syntax-highlighting plugins; when zsh is unavailable, it MUST stay in ash. Non-interactive command execution MUST NOT start zsh. The image SHALL also provide bash, which the user can enter manually; bash started as a login shell MUST NOT be switched to zsh.

#### Scenario: Interactive SSH login
- **WHEN** root logs in interactively over SSH
- **THEN** a zsh session starts with both plugins loaded

#### Scenario: Non-interactive command
- **WHEN** a command is run remotely over SSH without allocating a terminal
- **THEN** ash runs the command, and zsh is not started

#### Scenario: zsh unavailable
- **WHEN** the zsh executable does not exist or cannot be executed
- **THEN** the interactive login still succeeds and stays in ash

#### Scenario: Enter bash manually
- **WHEN** `bash -l` is run after login
- **THEN** a bash session starts and is not switched to zsh

### Requirement: Compressed memory swap
The system SHALL provide a 1 GiB zram swap device compressed with zstd.

#### Scenario: Check swap device
- **WHEN** the swap devices are inspected after boot completes
- **THEN** there is a 1 GiB zram swap device whose compression algorithm is zstd

### Requirement: No preset password
The image MUST NOT contain any preset root password hash. The administrator SHALL set the password on first use.

#### Scenario: Check shadow file
- **WHEN** `/etc/shadow` in the image is inspected
- **THEN** the root entry has no password hash

### Requirement: Excluded components
The image MUST NOT contain the following components: UPX-compressed executables, LRNG, urngd, shortcut-fe, natflow, the PCRE1 library, opkg, nor any `/etc/opkg` directory.

#### Scenario: Check installed packages and executables
- **WHEN** the packages in the image are listed and its executables are scanned
- **THEN** none of the components above are present, no executable carries a UPX marker, and there is no `/etc/opkg`

### Requirement: The image's ucode programs compile
Every ucode script, module and template the image ships SHALL compile with the image's own ucode, each as ucode loads it, so that a program a newer ucode no longer accepts is found when the image is tested, not when it fails to start on the router.

#### Scenario: Compile the image's ucode files
- **WHEN** every ucode file of the image is compiled on the router with the image's ucode: templates as templates, modules as modules, scripts as scripts
- **THEN** every one compiles

### Requirement: The image's name
The image SHALL present itself as Orbyt: Orbyt as its distribution name in its release files and in LuCI, a login banner with Orbyt's name, and, on a fresh configuration, the hostname `orbyt` and Orbyt as the SMB server's description. LuCI SHALL credit LuCI and OpenWrt as the base the system runs on.

#### Scenario: A fresh install's name
- **WHEN** a freshly installed router is asked its hostname, its SMB server's description, its release and its login banner
- **THEN** its hostname is `orbyt`, its SMB server's description is Orbyt, `/etc/os-release` and `/etc/openwrt_release` name Orbyt as the distribution, and the banner shows Orbyt

### Requirement: Every service started again when it ends
procd SHALL start every service that runs for good again when its process ends, and the service SHALL then listen on every port and offer every ubus object it did before. The message bus itself is left out: its clients connect to it once. A service that ends by design, a sync or a check, MAY stay ended. A signal that reaches a service while it starts, as a reload sends, SHALL NOT keep it from running.

#### Scenario: Every running service killed
- **WHEN** each running instance of every service that runs for good is killed with SIGKILL, one at a time, on a router online with the transparent proxy, the data disk and a Pod
- **THEN** procd starts each again, and each listens on every port and offers every ubus object it did before

#### Scenario: A service signalled while it starts
- **WHEN** dnsmasq, which runs in a jail, is restarted and signalled repeatedly while the jail is set up
- **THEN** it listens on every port and offers every ubus object it did before

#### Scenario: A jail signalled while it waits for the message bus
- **WHEN** a jail starts while the message bus does not answer, gets a signal, and the bus then answers
- **THEN** the jail's program runs

### Requirement: A service runs as it was last configured
procd SHALL run a service with the configuration it was last given: an instance whose configuration changed, in any part and by however little, SHALL run again with the new one, and one whose configuration did not change SHALL run on. A service that procd gave up after repeated crashes and that is then started again SHALL be started again after a crash as often as one started for the first time.

#### Scenario: A change of a value's last character
- **WHEN** a service is given again with the same configuration, and then with one whose environment differs in the last character of a value
- **THEN** its process runs on the first time, and a new process runs with the new value the second time

#### Scenario: A service started again after its crashes
- **WHEN** a service that ends at once is given up, and is then started again
- **THEN** procd starts it again as often as it did the first time before it gives it up
