# Spec Delta

## MODIFIED Requirements

### Requirement: Secrets on the device for root alone
On the device, the files a push writes for a secret outside the uci configuration (its upload, the proxy's model, its backends' configuration) SHALL be readable by root alone, and no secret SHALL appear on a command line. Tailscale's auth key SHALL be gone once its login succeeded, and the push's temporary files once the push ends, however it ends.

#### Scenario: Secrets on the device
- **WHEN** a push with a proxy model, a Tailscale login, SMB users, a dynamic DNS service, a certificate and a tunnel has ended, successfully or not
- **THEN** the push's temporary files were readable by root alone while they were there and are gone, the proxy's model and its backends' rendered configuration are readable by root alone, Tailscale's auth key is gone, no process was started with the Tailscale auth key, an SMB user's password, the Cloudflare API token or the tunnel's token among its arguments, the certificate's issuance and the tunnel's connector included, and each SMB user logs in with the password pushed

### Requirement: Proxy user config cannot set the firmware's settings
The push tool MUST reject a proxy model that sets the firmware's settings, such as `lan_interface`, `wan_interface` or `data_dir`: the interfaces the proxy binds, and the directory of its state, which follows the data disk. The model has no key for them, and refuses each as a key it does not know.

#### Scenario: User config sets lan_interface
- **WHEN** a proxy model that sets `lan_interface` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

#### Scenario: User config sets data_dir
- **WHEN** a proxy model that sets `data_dir` is pushed
- **THEN** the push fails during validation and reports the key as one the model does not know, naming its file

## REMOVED Requirements

### Requirement: A failed service's configuration restored
**Reason**: One of its scenarios names honk, one of the proxy's two backends, as the proxy (sing-box-default D3).
**Migration**: "A service that fails put back as it was", below, holds for either backend.

## ADDED Requirements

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
