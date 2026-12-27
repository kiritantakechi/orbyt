# Spec Delta

## ADDED Requirements

### Requirement: No secret in what is committed
`just check` SHALL scan the repository's history, and every file about to be committed, for secrets. It SHALL fail when it finds one, and when it could not scan them all.

#### Scenario: A secret in a new file
- **WHEN** a file that is neither committed nor ignored holds a secret
- **THEN** `just check` fails and names the file, without printing the secret

#### Scenario: Files that cannot be scanned
- **WHEN** the files about to be committed cannot be read or copied for the scan
- **THEN** `just check` fails

#### Scenario: A history that cannot be read
- **WHEN** a commit of the history is missing from the repository
- **THEN** `just check` fails

### Requirement: Documents name files that exist
A file of the repository that the README, the documents, the specs or the register of scenarios verified elsewhere name SHALL be in the repository. `just check` SHALL fail on one that is not. The supply-chain reviews, which name their upstreams' files, are exempt.

#### Scenario: A document that names a file that is gone
- **WHEN** a document names a test module that has been split into others
- **THEN** `just check` fails and names the document, the line and the path
