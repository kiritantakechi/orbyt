# Spec Delta

## MODIFIED Requirements

### Requirement: One backend at a time
One backend, sing-box or honk, SHALL run the proxy at a time: the router's selection, sing-box unless changed, names it, and only it MAY start. A backend not selected SHALL refuse to start, logging why. A switch SHALL render the model for the new backend first, and change nothing when that fails; otherwise it SHALL select the new backend, and, if the proxy was on, stop and disable the old one before it enables and starts the new.

#### Scenario: Switch the backend
- **WHEN** the proxy runs and the engine switches it to the other backend, and later back
- **THEN** the selection names the other backend, the one that ran is stopped, disabled and its datapath gone, the other is enabled and holds the proxy's traffic, which goes through the node, the backend not selected refuses to start, logging why, and the switch back restores the first

#### Scenario: Switch to a backend the model does not render for
- **WHEN** the model routes to a group it does not declare and the engine switches to the other backend
- **THEN** the switch exits nonzero with the engine's reason, the selection is unchanged, the running backend's process runs on, and the other stays disabled

### Requirement: The proxy in the web interface
The proxy SHALL have one page in the web interface, whichever backend runs it. It SHALL show the selected backend, each backend's service, the model's subscriptions with their nodes and last fetch, the nodes each backend leaves out and where the API and its web UI listen, nothing secret among them, and the last messages of the engine and, apart, of the backend. There an administrator SHALL start, stop and restart the proxy, set its start at boot, fetch every subscription and switch the backend.

#### Scenario: The proxy's state
- **WHEN** the proxy runs with a subscription fetched and the API on, and its page is read
- **THEN** it shows the selected backend running, enabled and holding the proxy's traffic, the other installed and off, the subscription's nodes and when it was fetched, the node neither backend dials as left out by each, and the API's address, allowed host and web UI path, without the subscription's address, a share link or the API's token

#### Scenario: Update from the page
- **WHEN** a subscription was fetched within its interval and the page's update runs
- **THEN** the subscription is fetched again, the proxied traffic goes through the subscription's node, and the engine's lines are among the page's recent messages, whatever the backend has logged since, whose own lines are apart

#### Scenario: Switch from the page
- **WHEN** the page switches the proxy to a backend the firmware lacks, then to the other backend, and the engine switches it back
- **THEN** the first is refused and changes nothing, the second selects the other backend, which the page shows enabled and holding the proxy's traffic while the first is disabled, the proxied traffic goes through the node, and the switch back restores the first

#### Scenario: The proxy's service from the page
- **WHEN** the page restarts the proxy, stops it, starts it, and turns its start at boot off and on
- **THEN** a new process of the backend takes over at the restart, the stop leaves no process and no datapath, which the page shows, the start brings the proxy back holding its traffic, and the backend's start at boot follows the switch
