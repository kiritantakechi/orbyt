# ops/config-push Specification

## Purpose
Define how runtime router configuration and secrets are stored, validated, pushed, and applied: secrets live encrypted in a private repository, payloads are validated before mutating device state, failed or severed pushes roll back automatically, and pushed configuration persists across A/B firmware upgrades.

## Requirements

### Requirement: Secrets committed encrypted
Secrets in the private config repository—PPPoE credentials, proxy model files (subscriptions, nodes, API token), WireGuard keys, Tailscale auth key, SMB credentials, Cloudflare tokens—and Pod declarations SHALL be committed SOPS-encrypted, ignoring all files unused by `config-push`. Plaintext SHALL exist transiently only in workstation RAM or private temp directories (never `ORBYT_WORKDIR`) and root-only router paths.

#### Scenario: Scan the private repository
- **WHEN** the full git history of the private configuration repository is scanned for secrets
- **THEN** zero plaintext secrets are detected

#### Scenario: A Pod in plain text
- **WHEN** an unencrypted Pod declaration exists in the private repository
- **THEN** `config-push` aborts before modifying the router and names the file that must be encrypted

#### Scenario: The proxy's model in plain text
- **WHEN** an unencrypted proxy model file exists in the private repository
- **THEN** `config-push` aborts before modifying the router and names the file that must be encrypted

### Requirement: A post-quantum key for the secrets
`config-init` SHALL configure new private repositories to encrypt secrets to a hybrid post-quantum `age` recipient (`ML-KEM-768` + `X25519`). When no `age` key file exists at SOPS's standard lookup path (`SOPS_AGE_KEY_FILE`, `XDG_CONFIG_HOME`, or the OS default), `config-init` SHALL generate one there; when a key file exists, it SHALL select the first post-quantum identity and MUST abort before creating files if none is post-quantum.

#### Scenario: A repository without a key
- **WHEN** `config-init` initializes a repository while no SOPS `age` key file exists at any configured or default path
- **THEN** it generates a user-private (`0600`) post-quantum `age` key file, writes its recipient to `.sops.yaml`, and encrypts repository secrets decryptable by that key

#### Scenario: A key file of several keys
- **WHEN** `config-init` runs against a key file containing a classic X25519 identity followed by a post-quantum identity
- **THEN** `.sops.yaml` records exclusively the post-quantum recipient

#### Scenario: A key file without a post-quantum key
- **WHEN** `config-init` runs against an existing key file containing only classic X25519 identities
- **THEN** it aborts with an explicit error naming the missing post-quantum key and creates no repository files

### Requirement: Secrets on the device for root alone
On the router, all non-UCI secret files written during a push (staging uploads, the proxy model, and rendered proxy backend configs) SHALL have root-only permissions, and no secret SHALL ever be passed via process command-line arguments. Tailscale's auth key SHALL be deleted immediately once login succeeds, and all temporary staging files SHALL be purged before the push exits regardless of outcome.

#### Scenario: Secrets on the device
- **WHEN** a push configuring the proxy model, Tailscale login, SMB users, DDNS, ACME certificates, and Cloudflare Tunnel finishes (whether passing or failing)
- **THEN** temporary staging files had root-only permissions and are removed, proxy model and rendered backend configs remain root-only, the Tailscale auth key file is gone, no process command line ever carried the Tailscale key, SMB passwords, Cloudflare API token, or tunnel token, and SMB users authenticate with their pushed passwords

### Requirement: Repeatable push results
Pushing an identical configuration repeatedly SHALL be idempotent and MUST NOT restart services whose effective configuration did not change.

#### Scenario: Repeated push
- **WHEN** the exact same configuration is pushed twice consecutively
- **THEN** the second push restarts zero services

### Requirement: What leaves the repository leaves the device
Any SMB share user or Pod declaration created by a prior push and subsequently removed from the private repository SHALL be deleted from the router on the next push (including when the last user or Pod is removed). System accounts and Pods not managed by `config-push` SHALL remain untouched.

#### Scenario: A share user and a Pod removed
- **WHEN** a prior push created two SMB users and one Pod, and a follow-up push retains only one SMB user
- **THEN** the removed user's system account and SMB credentials are deleted, the Pod and its declaration are removed, and built-in system accounts remain intact

### Requirement: A push the device carries out by itself
Once uploaded, the device-side apply agent SHALL execute decoupled from the workstation SSH session so network drops or client termination cannot leave a half-applied state, and SHALL purge uploaded staging payloads on exit under all failure modes. The workstation client SHALL stream progress, reconnect across transient disconnects, and explain ongoing device recovery if it stops tracking.

#### Scenario: The workstation gone while a service changes
- **WHEN** the workstation `config-push` client disconnects or terminates mid-apply while a service is updating
- **THEN** the router rolls that service back on connectivity timeout, finalizes the push log, and purges all uploaded staging secrets

#### Scenario: The workstation gone before anything changes
- **WHEN** the workstation client is interrupted while the router is still running pre-apply validation
- **THEN** validation finishes or aborts without mutating device state and all staged upload files are deleted

### Requirement: One push at a time
The router SHALL serialize configuration pushes so at most one runs at any moment, rejecting concurrent upload attempts with a message identifying the active push's client address. Incomplete or truncated uploads MUST be rejected before execution.

#### Scenario: A second push
- **WHEN** a second `config-push` starts while an earlier push is still executing on the router
- **THEN** the second push is rejected with the first client's source address while the first push runs to completion

#### Scenario: An upload cut off
- **WHEN** the SSH transport drops before the configuration bundle upload finishes
- **THEN** the router rejects and cleans up the partial upload without modifying any configuration

### Requirement: A service that fails put back as it was
If writing a service's configuration files or reloading the service fails during apply, the router SHALL restore that service's complete pre-push state—including all modified files, authentication/login state, and boot-enable switch (stopping the service again if it was previously disabled)—reload it, and report failure.

#### Scenario: Service reload fails
- **WHEN** a service's new configuration passes static validation but fails to reload at apply time
- **THEN** the router restores the service's pre-push configuration so it runs normally again, and `config-push` exits nonzero reporting the failure reason

#### Scenario: Tailscale login fails
- **WHEN** Tailscale is already authenticated and a push supplies new login parameters rejected by the control server
- **THEN** Tailscale is restored to its prior authenticated session and `config-push` exits nonzero explaining the login error

#### Scenario: The proxy off before a failed push
- **WHEN** the proxy is disabled (stopped and not enabled at boot) and a pushed proxy model fails to start cleanly
- **THEN** the previous proxy model and rendered backend configuration are restored, the proxy returns to its stopped/disabled state, and `config-push` exits nonzero

### Requirement: Put back what was there and nothing more
Rolling back a failed service SHALL restore every file that existed before the push, delete any file newly created by the failed step, and preserve concurrent on-device edits outside the files managed by that service step.

#### Scenario: A service that had no file before
- **WHEN** a push introduces the router's first Pod declaration and that Pod fails to start
- **THEN** the newly written Pod declaration is deleted during rollback while subsequent independent services in the push still proceed

### Requirement: Every reloaded service checked
After reloading a service, the router SHALL verify that it comes up and stays running, and that no previously running service unexpectedly stopped (unless explicitly disabled by the pushed config). Any service failing this health check SHALL trigger automatic per-service rollback. Background daemons already crash-looping before the push began SHALL be reported as warnings without failing unrelated service updates.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push updates a service (outside network, proxy, or Tailscale) and a previously running service stops after apply settles
- **THEN** the updated configuration rolls back, the stopped service recovers, and `config-push` exits nonzero with the failure reason

#### Scenario: A daemon that restarts by itself
- **WHEN** an unrelated daemon is already crash-looping before `config-push` starts and a push updates the proxy model
- **THEN** the new proxy model remains applied, `config-push` logs the unstable daemon by name, and the command exits zero

#### Scenario: A service switched off
- **WHEN** a push explicitly disables a currently running service in configuration and the service stops
- **THEN** the change succeeds without rollback and `config-push` exits zero

### Requirement: The device reachable after each service
Each applied service step SHALL be committed permanently only after the workstation confirms reachability over a fresh SSH connection opened after the reload. If no confirmation connection arrives within one minute, the router SHALL automatically roll back that service and terminate the push. When told a new router LAN address, `config-push` SHALL reconnect at that updated address.

#### Scenario: A push that cuts the device off
- **WHEN** a pushed configuration leaves local services running but blocks new workstation SSH connections
- **THEN** the router automatically reverts that service after the confirmation timeout, workstation SSH connectivity returns, and `config-push` exits nonzero reporting the lockout rollback

#### Scenario: A push that moves the device
- **WHEN** a push changes the router's LAN IP address and `config-push` is given the target address
- **THEN** `config-push` confirms reachability at the new LAN address and continues applying all remaining services

### Requirement: A push cut short undone
An interrupted apply—such as an unexpected power loss mid-service—MUST NOT leave a partially applied service configuration. On next boot, before starting services, the router SHALL roll back the interrupted service from its journal and SHALL roll back files on the data disk once it is mounted, before any Pod starts, or else at the next push.

#### Scenario: The power cut while a service changes
- **WHEN** power is cut after a push writes a lockout service configuration but before workstation confirmation completes
- **THEN** the router restores the service's pre-push configuration during early boot and comes up reachable over SSH

#### Scenario: The data disk back after the boot
- **WHEN** power is cut while a push changes the Pods, the router boots without its data disk, and the disk is mounted later
- **THEN** the Pods' previous declarations are back before any Pod starts

### Requirement: Configuration persists across A/B upgrades
All runtime configurations and secrets deployed via `config-push` SHALL be included in sysupgrade configuration archives and preserved intact across A/B slot upgrades.

#### Scenario: Upgrade to the other slot
- **WHEN** a config-preserving A/B upgrade switches to the alternate slot after a configuration push
- **THEN** PPPoE credentials, the proxy model, WireGuard keys, Tailscale state, and SMB user accounts remain active in the newly booted slot

### Requirement: Proxy user config cannot set the firmware's settings
`config-push` validation MUST reject any user proxy model that attempts to set firmware-owned topology or storage fields (such as `lan_interface`, `wan_interface`, or `data_dir`), treating them as unknown schema keys because interface bindings and data-disk paths are managed exclusively by firmware.

#### Scenario: User config sets lan_interface
- **WHEN** a pushed proxy model specifies `lan_interface`
- **THEN** validation aborts before modifying the device and reports `lan_interface` as an unknown key alongside its source file

#### Scenario: User config sets data_dir
- **WHEN** a pushed proxy model specifies `data_dir`
- **THEN** validation aborts before modifying the device and reports `data_dir` as an unknown key alongside its source file

### Requirement: The proxy's backend switched on the router alone
`config-push` SHALL refuse a UCI template of the proxy's backend selection and name `orbyt-proxy use`, which stops one backend and starts the other. A pushed selection would do neither and leave no backend running after the next boot.

#### Scenario: A template of the proxy's selection
- **WHEN** the private repository holds `uci/orbyt-proxy.uci.tmpl` and a push runs
- **THEN** the push aborts before connecting and names the command that switches the backend

### Requirement: SSH key authentication only
`config-push` SHALL authenticate to the router strictly via SSH public-key authentication and MUST NOT fall back to interactive or password authentication.

#### Scenario: No SSH key configured
- **WHEN** `config-push` connects to a router that does not authorize the workstation's SSH public key
- **THEN** the push aborts immediately on SSH authentication failure without prompting for or attempting a password

#### Scenario: A push that restarts the SSH server
- **WHEN** a push modifies Dropbear SSH server settings (triggering a daemon reload) while an unrelated SSH session is connected
- **THEN** `config-push` completes all remaining service steps and the existing SSH session stays connected

### Requirement: Only the router whose host key is pinned
`config-push` SHALL connect exclusively when the router presents the exact SSH host public key pinned in the private configuration repository. If the presented host key mismatches or no host key is pinned yet, `config-push` MUST abort before transmitting data—and when unpinned, SHALL print the exact `just config-trust` command to pin it.

#### Scenario: A router whose host key is not the pinned one
- **WHEN** `config-push` connects to a host presenting an SSH host key different from the repository's pinned key
- **THEN** it aborts before uploading any payload and leaves the router untouched

#### Scenario: No host key pinned
- **WHEN** `config-push` runs from a private repository with no pinned SSH host key
- **THEN** it aborts before connecting and instructs the operator to run `just config-trust` with the router's address

### Requirement: The proxy's native API only with a token
`config-push` MUST reject any proxy model attempting to enable password login or runtime configuration writes on the proxy's native HTTP API (keys absent from the schema), as well as any model supplying an empty/whitespace API token; the native API operates strictly in read-only static-token mode.

#### Scenario: Native API with password login
- **WHEN** a pushed proxy model sets a password-login field under the API section
- **THEN** validation fails before modifying the router and reports the unknown schema key and file

#### Scenario: Native API with configuration writes
- **WHEN** a pushed proxy model sets a configuration-write toggle under the API section
- **THEN** validation fails before modifying the router and reports the unknown schema key and file

#### Scenario: Native API with a blank token
- **WHEN** a pushed proxy model configures a blank API token
- **THEN** validation fails before modifying the router and reports the empty token error

### Requirement: A push commits only its own changes
`config-push` SHALL commit only the UCI packages modified by its own batches, and strictly its own deltas. If the router already has uncommitted CLI or LuCI session changes pending against any UCI package targeted by the push, `config-push` MUST abort before modifying the device and identify the conflicting package. Uncommitted changes to unrelated UCI packages SHALL remain untouched and uncommitted, while `config-push` MUST leave zero uncommitted changes of its own on exit.

#### Scenario: Uncommitted change to a pushed package
- **WHEN** an uncommitted CLI delta exists on a UCI package targeted by `config-push`
- **THEN** `config-push` aborts before modifying the device, names the conflicting UCI package, and leaves the pending delta intact

#### Scenario: Uncommitted change to another package
- **WHEN** an uncommitted delta exists on a UCI package untouched by `config-push` while pushed batches modify other packages
- **THEN** the push commits its own packages cleanly, leaves zero uncommitted deltas of its own, and preserves the unrelated package's uncommitted delta

#### Scenario: Uncommitted change in the web interface
- **WHEN** an active LuCI web session holds unsaved/unapplied UCI changes for a package targeted by `config-push`
- **THEN** `config-push` aborts before modifying the device and reports both the conflicting UCI package and its LuCI session origin

### Requirement: Validate before changing the device
`config-push` SHALL validate the entire payload on the device before mutating live state—checking the proxy model through both `orbyt-proxy` schema validation and the active backend binary's config check (matching service execution), alongside every UCI batch and prerequisite mount. Validation MUST be side-effect-free (leaving zero uncommitted UCI deltas or secret files), and any validation error MUST abort the push with zero changes to live configuration or services.

#### Scenario: Syntax error in the proxy config
- **WHEN** a proxy model containing a TOML/JSON syntax error is pushed
- **THEN** validation aborts naming the offending file while leaving existing device configuration and running services untouched

#### Scenario: Configuration the proxy would refuse
- **WHEN** a syntactically valid proxy model fails semantic validation (such as referencing a nonexistent outbound group)
- **THEN** validation aborts before modifying the device and reports the proxy engine's diagnostic

#### Scenario: A configuration that validates
- **WHEN** UCI batches (including secrets) pass validation before a later service's validation step aborts the push
- **THEN** zero uncommitted UCI deltas or staged secret files remain in the device's UCI delta directories

#### Scenario: Pods without the data disk
- **WHEN** a push includes Pod declarations while no data disk is mounted on the router
- **THEN** validation aborts before modifying the device and reports the unmounted data disk

### Requirement: Values for a shell or an account in their form
Before mutating device state, `config-push` SHALL validate the lexical format of every field interpolated into shell contexts or system account databases: Tailscale login-server URLs MUST be `https` URLs restricted to ASCII alphanumerics plus `.:/_~-`, SMB share usernames MUST conform to POSIX system username syntax, and every password MUST be a single non-empty line without embedded newlines.

#### Scenario: A value that would reach a shell or an account
- **WHEN** a push supplies a login server URL containing shell metacharacters, an invalid SMB username, or a multiline password
- **THEN** validation aborts before modifying the device and reports the expected format for the offending field

### Requirement: Share users are accounts of their own
Each SMB share user SHALL be provisioned as a dedicated account mapped to the shared data-disk UID/GID. If a pushed SMB username collides with an existing built-in or service system account (such as `root` or `network`), `config-push` MUST abort before modifying the device and name the reserved account. Leading and trailing spaces in pushed SMB passwords SHALL be preserved verbatim.

#### Scenario: A share user named as a system account
- **WHEN** a push declares a built-in system account such as `network` as an SMB share user
- **THEN** validation aborts before modifying the device and names the conflicting system account

#### Scenario: A password that ends in a blank
- **WHEN** a push configures an SMB share user whose password contains leading or trailing space characters
- **THEN** the exact password including all boundary spaces is set for that user

### Requirement: The network and the proxy pushed first
`config-push` SHALL apply network configuration first and proxy configuration second before applying remaining services, waiting up to 60 seconds after network reload for WAN connectivity so downstream steps (such as ACME issuance or container pulls) traverse the live WAN and proxy path. If WAN connectivity does not come up within the timeout, `config-push` SHALL log a warning and continue rather than failing the push.

#### Scenario: A push of every service
- **WHEN** a full configuration bundle (including network, proxy, and ACME certificate issuance) is pushed to an unconfigured router
- **THEN** network configuration applies first, proxy configuration applies second once WAN comes up, and subsequent services obtain connectivity to complete certificate issuance
