# ops/config-push Specification

## Purpose
Defines how runtime configuration and secrets are stored, and how they are pushed to the device and applied: secrets are kept encrypted in a private repository, configuration is validated before a push, a failure rolls back, and configuration persists across A/B upgrades.

## Requirements

### Requirement: Secrets committed encrypted
Secrets in the private config repository (PPPoE credentials, the proxy's model with its subscriptions, nodes and API token, WireGuard keys, the Tailscale auth key, SMB credentials, Cloudflare's tokens) and the Pods' declarations SHALL be committed encrypted, and the repository SHALL ignore every file the push does not read. Plaintext SHALL appear only for a while, in memory or a temporary directory of the workstation that pushes, never on its work volume, and on the device.

#### Scenario: Scan the private repository
- **WHEN** the full history of the private config repository is checked with a secret scanner
- **THEN** no plaintext secrets are found

#### Scenario: A Pod in plain text
- **WHEN** a Pod's declaration is in the private repository unencrypted
- **THEN** the push stops before it changes the device, naming the file to encrypt

#### Scenario: The proxy's model in plain text
- **WHEN** a file of the proxy's model is in the private repository unencrypted
- **THEN** the push stops before it changes the device, naming the file to encrypt

### Requirement: A post-quantum key for the secrets
config-init SHALL encrypt a new repository's secrets to a post-quantum age recipient, the hybrid of ML-KEM-768 and X25519, making the key, when there is none, where sops reads it on the workstation's system. Of a key file's keys it SHALL take the first post-quantum one, and it SHALL refuse a key file without one before it makes anything.

#### Scenario: A repository without a key
- **WHEN** config-init makes a repository and no key file is where sops reads it, through SOPS_AGE_KEY_FILE, XDG_CONFIG_HOME or the system's default place
- **THEN** it makes a post-quantum key there, readable by its user alone, and the repository's secrets decrypt with it, `.sops.yaml` naming its recipient

#### Scenario: A key file of several keys
- **WHEN** config-init makes a repository with a key file that holds an X25519 key and then a post-quantum one
- **THEN** `.sops.yaml` names the post-quantum key's recipient alone

#### Scenario: A key file without a post-quantum key
- **WHEN** config-init runs with a key file that holds an X25519 key alone where sops reads it
- **THEN** it fails, says that the file holds no post-quantum key, and makes no repository

### Requirement: Secrets on the device for root alone
On the device, the files a push writes for a secret outside the uci configuration (its upload, the proxy's model, its backends' configuration) SHALL be readable by root alone, and no secret SHALL appear on a command line. Tailscale's auth key SHALL be gone once its login succeeded, and the push's temporary files once the push ends, however it ends.

#### Scenario: Secrets on the device
- **WHEN** a push with a proxy model, a Tailscale login, SMB users, a dynamic DNS service, a certificate and a tunnel has ended, successfully or not
- **THEN** the push's temporary files were readable by root alone while they were there and are gone, the proxy's model and its backends' rendered configuration are readable by root alone, Tailscale's auth key is gone, no process was started with the Tailscale auth key, an SMB user's password, the Cloudflare API token or the tunnel's token among its arguments, the certificate's issuance and the tunnel's connector included, and each SMB user logs in with the password pushed

### Requirement: Repeatable push results
Pushing the same configuration repeatedly SHALL produce the same result, and MUST NOT restart services whose configuration has not changed.

#### Scenario: Repeated push
- **WHEN** the same configuration is pushed twice in a row
- **THEN** the second push restarts no services

### Requirement: What leaves the repository leaves the device
A share user or a Pod that an earlier push made and the repository no longer holds SHALL be removed by the next push, the last one too. Users and Pods that no push made SHALL stay.

#### Scenario: A share user and a Pod removed
- **WHEN** a push follows one that made two share users and a Pod, and the repository now holds one of the users alone
- **THEN** the other user has no account and no SMB password, the Pod is gone with its declaration, and the system's accounts are as they were

### Requirement: A push the device carries out by itself
Once uploaded, a push SHALL run on the device apart from the connection that brought it, whatever becomes of that connection or of the workstation. However it ends, the device SHALL remove what it was sent. The push tool SHALL report the push as it goes, try a lost connection again, and say what the device does when it stops following.

#### Scenario: The workstation gone while a service changes
- **WHEN** the push tool ends while the device changes a service
- **THEN** the device puts that service back, ends the push, keeps what the push said, and holds none of the secrets it was sent

#### Scenario: The workstation gone before anything changes
- **WHEN** the push tool is interrupted while the device validates the configuration
- **THEN** the push ends with the device unchanged, and nothing of it is left there

### Requirement: One push at a time
The device SHALL carry out one push at a time, and refuse another at its upload, naming whose push it is at. An upload that did not arrive whole MUST be refused.

#### Scenario: A second push
- **WHEN** a push is made while the device carries out another
- **THEN** the second is refused, naming the address the first came from, and the first goes on to its end

#### Scenario: An upload cut off
- **WHEN** the connection ends before the upload is complete
- **THEN** the device refuses it and is unchanged

### Requirement: A service that fails put back as it was
After the configuration is written, if a service's files cannot all be written or the service fails to reload, the push tool SHALL restore that service's pre-push configuration, reload it again, and then report the failure. The restored configuration SHALL include every file the push changed for that service, its login state and its start-at-boot switch among them, and a service the switch had off SHALL be stopped again.

#### Scenario: Service reload fails
- **WHEN** the new configuration passes validation but the corresponding service fails to reload
- **THEN** the service is restored to its pre-push configuration and runs normally, and the push tool exits nonzero and states the reason

#### Scenario: Tailscale login fails
- **WHEN** Tailscale is logged in, and a push with a Tailscale login that the control server refuses is made
- **THEN** Tailscale is logged in again as before the push, and the push tool exits nonzero and states the reason

#### Scenario: The proxy off before a failed push
- **WHEN** the proxy is off, neither running nor starting at boot, and a push with a proxy model after which it does not come back is made
- **THEN** the proxy's previous model and its backend's previous configuration are back, the proxy is off again, and the push tool exits nonzero and states the reason

### Requirement: Put back what was there and nothing more
A service put back SHALL have again what it had before the push, and lose what the push gave it: a file that was not there before SHALL be gone. Changes made on the device meanwhile to anything the service's push does not change SHALL stay.

#### Scenario: A service that had no file before
- **WHEN** a push gives the device its first Pod, and the Pod does not come up
- **THEN** its declaration is gone again, and the services after it are pushed

### Requirement: Every reloaded service checked
Every service the push reloads SHALL be checked for having come back, and staying back, including that no service that ran before the push stopped, unless the pushed configuration switches it off. One that has not SHALL be handled as a service that failed to reload. A daemon that stops, starts or restarts by itself in the seconds before the push changes anything SHALL be named, and SHALL NOT count against any service.

#### Scenario: A service that stops with its new configuration
- **WHEN** a push changes a configuration other than the network's, the proxy's or Tailscale's, and a service that ran before the push no longer runs once the configuration is applied, however long the system takes to apply it
- **THEN** that configuration is restored, the service runs again, and the push tool exits nonzero and states the reason

#### Scenario: A daemon that restarts by itself
- **WHEN** a daemon keeps ending and being started again, and a push changes the proxy's model
- **THEN** the proxy's new model stays, the push tool names the daemon and exits zero

#### Scenario: A service switched off
- **WHEN** a push switches a running service off in its configuration, and it stops
- **THEN** the new configuration stays and the push tool exits zero

### Requirement: The device reachable after each service
A service that came back SHALL stay pushed only once the push tool has reached the device over a connection opened since. Without one within a minute, the device SHALL put the service back and end the push. A push told the address the device moves to SHALL go on at that address.

#### Scenario: A push that cuts the device off
- **WHEN** a push's configuration lets every service run but no new SSH connection reach the device from the workstation
- **THEN** the device puts that configuration back within minutes, the workstation reaches it again, and the push tool exits nonzero and states the reason

#### Scenario: A push that moves the device
- **WHEN** a push gives the device another LAN address, and the push tool is told it
- **THEN** the push goes on at the new address and pushes every service after the network's

### Requirement: A push cut short undone
A push that is cut short, as by a loss of power, MUST NOT leave a service half pushed. The device SHALL put back the service it was at as it boots, before any service starts, or, where a file lies on a disk that is not mounted by then, at the next push.

#### Scenario: The power cut while a service changes
- **WHEN** the device loses its power once a push has given a service a configuration that keeps the workstation out, and before the push is over
- **THEN** the device boots with the service's previous configuration, and the workstation reaches it

### Requirement: Configuration persists across A/B upgrades
Configuration and secrets pushed to the device SHALL be included in the configuration backup taken during an upgrade, and SHALL still be present after the slot switch.

#### Scenario: Upgrade to the other slot
- **WHEN** a config-preserving upgrade is performed after a configuration push
- **THEN** the PPPoE configuration, the proxy's model, and the WireGuard, Tailscale and SMB configuration are all still present in the new slot

### Requirement: Proxy user config cannot set the firmware's settings
The push tool MUST reject a proxy model that sets the firmware's settings, such as `lan_interface`, `wan_interface` or `data_dir`: the interfaces the proxy binds, and the directory of its state, which follows the data disk. The model has no key for them, and refuses each as a key it does not know.

#### Scenario: User config sets lan_interface
- **WHEN** a proxy model that sets `lan_interface` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: User config sets data_dir
- **WHEN** a proxy model that sets `data_dir` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

### Requirement: SSH key authentication only
Pushes SHALL connect to the device with SSH key authentication and MUST NOT use password authentication.

#### Scenario: No SSH key configured
- **WHEN** a push is attempted while the push public key is not deployed on the device
- **THEN** the push aborts on the authentication failure and does not fall back to password login

#### Scenario: A push that restarts the SSH server
- **WHEN** a push changes a setting of the device's SSH server that restarts it, while another SSH session to the device is open
- **THEN** the push goes on in its own session and pushes every service after the SSH server's, and the other session stays open

### Requirement: Only the router whose host key is pinned
The push tool SHALL connect to the router only when it presents the SSH host key pinned in the private repository. With another key, or with none pinned, the push MUST stop before it sends anything, and without a pinned key it SHALL name the command that pins one.

#### Scenario: A router whose host key is not the pinned one
- **WHEN** a push runs with a host key pinned other than the router's
- **THEN** it stops before it sends anything, and the device is unchanged

#### Scenario: No host key pinned
- **WHEN** a push runs with no host key pinned
- **THEN** it stops before it connects, naming `just config-trust` with the router's address

### Requirement: The proxy's native API only with a token
The push tool MUST reject a proxy model whose API takes a password login or configuration writes, which the model has no key for, and one that sets a blank token: the API runs in static-token mode alone.

#### Scenario: Native API with password login
- **WHEN** a proxy model whose API sets password login is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: Native API with configuration writes
- **WHEN** a proxy model whose API sets configuration writes is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: Native API with a blank token
- **WHEN** a proxy model whose API token is blank is pushed
- **THEN** the push fails during validation and reports the blank token

### Requirement: A push commits only its own changes
A push SHALL commit only the UCI packages its batches change, and of them only its own changes. When the device holds uncommitted changes to such a package, on the command line or in a session of the web interface, the push MUST refuse before it modifies the device, and name the package. Uncommitted changes to any other package SHALL stay as they are, uncommitted. However the push ends, it MUST leave no change of its own uncommitted.

#### Scenario: Uncommitted change to a pushed package
- **WHEN** the device holds an uncommitted change to a UCI package the push's batches change, and a push is made
- **THEN** the push aborts before modifying the device, names the package, and the change is still uncommitted

#### Scenario: Uncommitted change to another package
- **WHEN** the device holds an uncommitted change to a UCI package no batch changes, and a push applies a changed batch
- **THEN** that change is still uncommitted and its package's committed configuration is as before, and no change of the push is left uncommitted

#### Scenario: Uncommitted change in the web interface
- **WHEN** a session of the web interface holds a change it has yet to apply to a UCI package the push's batches change, and a push is made
- **THEN** the push aborts before modifying the device and names the package and where the change is

### Requirement: Validate before changing the device
The push tool SHALL validate everything it is about to push before it modifies the device: the proxy's model with the engine's check and with the selected backend's own check of what it renders, as the backend's service would run it, and each UCI batch. Validation itself MUST NOT change the device, whether the configuration passes or not: it MUST leave no uncommitted UCI change behind. When validation fails, the device MUST NOT be changed in any way.

#### Scenario: Syntax error in the proxy config
- **WHEN** a proxy model with a syntax error is pushed
- **THEN** the push aborts before modifying the device, naming the file, and the device's existing configuration and services remain unchanged

#### Scenario: Configuration the proxy would refuse
- **WHEN** a proxy model that parses but that the engine refuses to render, such as one routing to a group that does not exist, is pushed
- **THEN** the push aborts before modifying the device and reports the engine's reason

#### Scenario: A configuration that validates
- **WHEN** a configuration with UCI changes, its secrets among them, validates, and the push is refused for another service's
- **THEN** the device holds no uncommitted UCI change, and none of the pushed secrets is in a file of the device's UCI change directory

#### Scenario: Pods without the data disk
- **WHEN** a Pod's declaration is pushed while no data disk is mounted
- **THEN** the push aborts before modifying the device and names the missing disk

### Requirement: Values for a shell or an account in their form
Before it changes the device, the push tool SHALL refuse a value that reaches a shell or an account unless it has its form: Tailscale's login server an `https` URL of letters, digits and `.:/_~-`, a share user's name a system user name, and each password a single non-empty line.

#### Scenario: A value that would reach a shell or an account
- **WHEN** a push names a login server with a shell's characters, a share user whose name is no user name, or a password over two lines
- **THEN** it stops before it changes the device, naming the value's form

### Requirement: Share users are accounts of their own
A share user SHALL be an account of its own, with the shares' user and group ID. A push that names an existing account of the system, such as a service's, as a share user MUST refuse before it modifies the device, naming the account. A share user's password SHALL be stored as the repository holds it, blanks at its ends included.

#### Scenario: A share user named as a system account
- **WHEN** a push names a system account, such as `network`, as an SMB user
- **THEN** the push aborts before modifying the device, naming the account

#### Scenario: A password that ends in a blank
- **WHEN** a push names a share user whose password holds blanks, its last character one of them
- **THEN** that password is the user's, blanks included

### Requirement: The network and the proxy pushed first
A push SHALL apply the network's configuration before any other service's, and the proxy's next, then the others; after the network's, it SHALL wait up to a minute for the WAN to come up, so that every service after them reaches the internet over the WAN and through the proxy, as it will after the push. A WAN that does not come up SHALL be reported, and SHALL NOT fail the push.

#### Scenario: A push of every service
- **WHEN** a configuration is pushed to a router that has had none pushed, so that every service's is applied, a certificate's among them
- **THEN** the network's configuration is applied first and the proxy's second, the others after them, the WAN is up for them, and the certificate is issued
