# Spec Delta

## MODIFIED Requirements

### Requirement: Port mapping in the web interface
The web interface SHALL offer a page for port mapping, in Simplified Chinese when that is the interface's language, with its configuration and the mappings in force. Deleting one of them there SHALL close its port and leave every other mapping, whatever hosts have renewed since.

#### Scenario: The page and its mappings
- **WHEN** a logged-in administrator opens the page while a mapping exists
- **THEN** the page is there, and its source lists the mapping with its ports and the host's address

#### Scenario: A mapping deleted
- **WHEN** a LAN host has mapped two ports and then renewed the first, and the administrator deletes the first
- **THEN** a host on the internet still reaches the LAN host at the second port, and no longer at the first
