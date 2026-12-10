# Spec Delta

## ADDED Requirements

### Requirement: The work volume only where a job makes it
A job of the workflows SHALL name the work volume (`ORBYT_WORKDIR`, `ORBYT_TESTDIR`) only when it prepares its runner, which makes the volume. A job that does not, such as signing and publishing, SHALL keep its scripts' scratch files in the runner's temporary directory.

#### Scenario: A job that does not prepare its runner
- **WHEN** the workflows' jobs are inspected
- **THEN** a job names the work volume exactly when it prepares its runner, and no workflow names it for all its jobs
