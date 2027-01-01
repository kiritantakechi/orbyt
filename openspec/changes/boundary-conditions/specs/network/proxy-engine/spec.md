# Spec Delta

## ADDED Requirements

### Requirement: Links that add nothing to the configuration
Whatever a share link holds—in the clear, percent-encoded, or in base64—SHALL reach the rendered configuration as part of that node's own entry alone. `orbyt-proxy` SHALL encode it or omit the node, so that no link can end its quotes, start a line, or add a setting of its own.

#### Scenario: A quote within a link
- **WHEN** a subscription's links carry quotes, backslashes, or line breaks, percent-encoded in a parameter or within a base64 server part
- **THEN** each parameter is written percent-encoded, and each node whose server holds such a character is omitted with the reason

### Requirement: Interim responses passed over
A subscription's fetch SHALL skip the interim (`1xx`) HTTP responses that a server sends ahead of its final response, and SHALL judge the fetch by the final response alone. A `101` that no request asked for SHALL fail the fetch.

#### Scenario: Early hints ahead of the list
- **WHEN** a subscription server sends `103 Early Hints` and `100 Continue` before a `200` response with the list
- **THEN** `orbyt-proxy` reads the list from the `200` response
