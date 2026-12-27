# firmware/base-system Specification

## Purpose
Define factory-default system behavior and operator ergonomics—default LAN addressing, LuCI web stack and localization, interactive shell environment, `zram` swap, password policy, Orbyt branding, `procd` daemon supervision, and explicitly excluded legacy packages.

## Requirements

### Requirement: Default LAN address
On a fresh installation without preserved configuration, `br-lan` SHALL default to `10.0.0.1/24`, and failsafe mode SHALL likewise listen on `10.0.0.1`. Config-preserving upgrades MUST preserve any custom LAN IP address configured by the administrator.

#### Scenario: Fresh install
- **WHEN** the router boots for the first time from a factory image without preserved configuration
- **THEN** `br-lan` is assigned `10.0.0.1/24`

#### Scenario: Enter failsafe mode
- **WHEN** the router boots into OpenWrt failsafe mode
- **THEN** it is reachable at `10.0.0.1`

#### Scenario: Config-preserving upgrade
- **WHEN** an administrator changes the LAN subnet and subsequently runs a config-preserving upgrade
- **THEN** the custom LAN IP address remains configured after booting the new slot

### Requirement: Web management interface
LuCI SHALL be served by `uhttpd` using `ucode` templates and SHALL include the Simplified Chinese (`zh-cn`) translation pack while keeping LuCI's language setting at `auto` so UI localization follows browser preferences. Neither `nginx` nor `uwsgi` MUST be installed in the firmware image.

#### Scenario: Open the management interface
- **WHEN** a browser advertising Simplified Chinese (`zh-CN`) requests `http://10.0.0.1` on the LAN
- **THEN** `uhttpd` serves LuCI rendered in Simplified Chinese

#### Scenario: No nginx or uwsgi
- **WHEN** installed packages in the firmware image are enumerated
- **THEN** neither `nginx` nor `uwsgi` is present

### Requirement: Interactive shell
Root's `/etc/passwd` login shell SHALL remain `/bin/ash`. Interactive TTY login sessions SHALL exec `zsh` automatically (loading `zsh-autosuggestions` and `zsh-syntax-highlighting`) whenever `/usr/bin/zsh` is executable, falling back cleanly to `ash` otherwise. Non-interactive SSH commands MUST remain in `ash` without launching `zsh`. The image SHALL also include `bash` for manual invocation, and interactive `bash -l` sessions MUST NOT auto-switch into `zsh`.

#### Scenario: Interactive SSH login
- **WHEN** `root` opens an interactive PTY login session over SSH
- **THEN** `zsh` starts automatically with both autosuggestions and syntax highlighting loaded

#### Scenario: Non-interactive command
- **WHEN** a remote command executes over SSH without PTY allocation
- **THEN** `/bin/ash` runs the command directly without invoking `zsh`

#### Scenario: zsh unavailable
- **WHEN** the `zsh` binary is absent or non-executable during an interactive login
- **THEN** login succeeds cleanly and drops into `ash`

#### Scenario: Enter bash manually
- **WHEN** a user invokes `bash -l` from an interactive shell
- **THEN** `bash` runs as requested without redirecting back into `zsh`

### Requirement: Compressed memory swap
The system SHALL configure a `1 GiB` in-memory `zram` swap device compressed with `zstd`.

#### Scenario: Check swap device
- **WHEN** active swap devices are inspected after boot completes
- **THEN** a `1 GiB` `zram` swap device using `zstd` compression is active

### Requirement: No preset password
Shipped firmware images MUST NOT embed a preset `root` password hash in `/etc/shadow`; administrators SHALL configure credentials upon initial setup.

#### Scenario: Check shadow file
- **WHEN** `/etc/shadow` inside the built rootfs image is inspected
- **THEN** the `root` account entry contains no preset password hash

### Requirement: Excluded components
Firmware images MUST NOT include UPX-packed binaries, LRNG, `urngd`, `shortcut-fe`, `natflow`, `libpcre` (PCRE1), `opkg`, or any `/etc/opkg` directory.

#### Scenario: Check installed packages and executables
- **WHEN** installed packages, filesystem paths, and ELF binaries in the built image are scanned
- **THEN** none of the excluded components or `/etc/opkg` paths exists and zero binaries carry UPX headers

### Requirement: The image's ucode programs compile
Every `ucode` script, module, and template shipped in the rootfs image SHALL compile cleanly under the image's own `ucode` interpreter in its corresponding execution mode (script, module, or template) so syntax or bytecode incompatibilities fail tests prior to release.

#### Scenario: Compile the image's ucode files
- **WHEN** every `ucode` file in the booted image is compiled with the router's `ucode` binary using template mode for templates, module mode for modules, and script mode for programs
- **THEN** every file compiles with zero errors

### Requirement: The image's name
The firmware SHALL identify itself as `Orbyt` across `/etc/os-release`, `/etc/openwrt_release`, the login banner, and LuCI branding—and on fresh configurations SHALL default the system hostname to `orbyt` and the SMB server description to `Orbyt`—while crediting LuCI and OpenWrt as the underlying platform in the web footer.

#### Scenario: A fresh install's name
- **WHEN** hostname, SMB server description, release metadata files, and `/etc/banner` are inspected on a freshly flashed router
- **THEN** the hostname is `orbyt`, the SMB server description is `Orbyt`, `/etc/os-release` and `/etc/openwrt_release` name `Orbyt` as the distribution, and the login banner displays `Orbyt`

### Requirement: Every service started again when it ends
`procd` SHALL enable automatic respawn on every persistent daemon (excluding `ubusd` itself, whose clients bind once at startup) so an unexpected process exit restarts the daemon and restores all listening sockets and `ubus` objects; one-shot sync or health-check tasks MAY remain exited upon completion. Signals delivered while a service or `ujail` instance is still initializing (such as concurrent reload signals) MUST NOT prevent startup.

#### Scenario: Every running service killed
- **WHEN** every persistent supervised daemon on an online router (with transparent proxy, data disk, and a Pod active) is terminated one by one with `SIGKILL`
- **THEN** `procd` respawns each daemon automatically and restores all of its listening ports and registered `ubus` objects

#### Scenario: A service signalled while it starts
- **WHEN** `dnsmasq` (running inside `ujail`) is restarted and sent repeated reload signals while its jail is still initializing
- **THEN** `dnsmasq` finishes starting cleanly, binds its configured ports, and registers its `ubus` objects

#### Scenario: A jail signalled while it waits for the message bus
- **WHEN** a `ujail` instance receives a signal while waiting for `ubusd` to respond during early startup and `ubusd` subsequently answers
- **THEN** `ujail` completes initialization and launches the jailed binary

### Requirement: A service runs as it was last configured
`procd` SHALL run every supervised instance under its latest registered definition: any modification to an instance's specification—even a single character change in an environment variable—SHALL restart that instance with the updated specification, whereas re-registering an identical specification SHALL leave the running process undisturbed. Explicitly starting a service previously halted after exceeding `procd`'s crash-respawn threshold SHALL reset its respawn counter.

#### Scenario: A change of a value's last character
- **WHEN** a supervised service is re-registered first with an identical instance definition and then with an environment value differing only in its final character
- **THEN** the first update leaves the existing PID running while the second restarts the process with the updated environment variable

#### Scenario: A service started again after its crashes
- **WHEN** an immediately crashing service exhausts `procd`'s respawn limit, enters the halted state, and is then explicitly started again
- **THEN** `procd` resets its crash counter and retries respawning the full configured number of attempts
