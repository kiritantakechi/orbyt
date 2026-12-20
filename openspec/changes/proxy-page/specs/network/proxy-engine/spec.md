# Spec Delta

## ADDED Requirements

### Requirement: The proxy in the web interface
The proxy SHALL have one page in the web interface, whichever backend runs it. It SHALL show the selected backend and each backend's service, honk marked experimental, the model's subscriptions with their nodes and last fetch, the nodes each backend leaves out and where the API and its web UI listen, nothing secret among them. From it an administrator SHALL start, stop and restart the proxy, turn its start at boot on and off, fetch every subscription now, and switch the backend.

#### Scenario: The proxy's state
- **WHEN** the proxy runs with a subscription fetched and the API on, and its page is read
- **THEN** it shows the selected backend running, enabled and holding the proxy's traffic, the other installed and off, honk marked experimental, the subscription's nodes and when it was fetched, the node neither backend dials as left out by each, and the API's address, allowed host and web UI path, without the subscription's address, a share link or the API's token

#### Scenario: Update from the page
- **WHEN** a subscription was fetched within its interval and the page's update runs
- **THEN** the subscription is fetched again, the engine's lines are among the page's recent messages, and the proxied traffic goes through the subscription's node

#### Scenario: Switch from the page
- **WHEN** the page switches the proxy to a backend the firmware lacks, then to the other backend, and the engine switches it back
- **THEN** the first is refused and changes nothing, the second selects the other backend, which the page shows enabled and holding the proxy's traffic while the first is disabled, the proxied traffic goes through the node, and the switch back restores the first

#### Scenario: The proxy's service from the page
- **WHEN** the page restarts the proxy, stops it, starts it, and turns its start at boot off and on
- **THEN** a new process of the backend takes over at the restart, the stop leaves no process and no datapath, which the page shows, the start brings the proxy back holding its traffic, and the backend's start at boot follows the switch

### Requirement: One run of the engine at a time
The engine's runs that fetch or switch SHALL run one at a time, each waiting for the one before. While one runs, or the backend's service starts, stops or restarts, the proxy's page SHALL show the proxy busy and refuse to start, stop, restart, update or switch it, saying why; its start at boot SHALL stay open.

#### Scenario: An operation while another runs
- **WHEN** an update of the engine waits for the lock another run holds, and the page is asked to start, stop, restart, update and switch
- **THEN** the page shows the proxy busy and refuses each, and once the lock is let go the waiting update runs and the page is no longer busy
