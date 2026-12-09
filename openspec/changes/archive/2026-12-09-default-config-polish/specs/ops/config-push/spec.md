## MODIFIED Requirements

### Requirement: SSH key authentication only
Pushes SHALL connect to the device with SSH key authentication and MUST NOT use password authentication.

#### Scenario: No SSH key configured
- **WHEN** a push is attempted while the push public key is not deployed on the device
- **THEN** the push aborts on the authentication failure and does not fall back to password login

#### Scenario: A push that restarts the SSH server
- **WHEN** a push changes a setting of the device's SSH server that restarts it, while another SSH session to the device is open
- **THEN** the push goes on in its own session and pushes every service after the SSH server's, and the other session stays open
