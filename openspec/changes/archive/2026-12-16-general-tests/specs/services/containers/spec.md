# Spec Delta

## MODIFIED Requirements

### Requirement: The Pods in the web interface
The web interface SHALL show each declared Pod, whether it runs, its containers with their images and states, and its address. It SHALL start, stop and restart a Pod, show its containers' recent logs, and play the declarations again as their mount does. It SHALL show a Pod's declaration and MUST NOT change it: the declarations are the configuration push's.

#### Scenario: The containers' page
- **WHEN** a logged-in administrator opens the containers' page while a declared Pod runs
- **THEN** it shows the Pod running, with its containers, their images and states, and its address

#### Scenario: A Pod stopped and started from the page
- **WHEN** the administrator stops a running Pod from the page, then starts it
- **THEN** its containers stop, then run again

#### Scenario: A Pod's logs and declaration
- **WHEN** the administrator opens a Pod's logs and its declaration from the page
- **THEN** the page shows its containers' recent output and the declaration as the data disk holds it, and offers no way to change it

#### Scenario: A Pod restarted from the page
- **WHEN** the administrator restarts a running Pod from the page
- **THEN** its containers are started anew, and the Pod runs and serves again

#### Scenario: The declarations played again from the page
- **WHEN** a declared Pod was stopped outside the page, and the administrator plays the declarations again from the page
- **THEN** the Pod runs and serves again, as at the data disk's mount
