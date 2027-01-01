# Spec Delta

## ADDED Requirements

### Requirement: No other process taken for the server
`ksmbd.mountd` and its tools SHALL recognize the running server by the kernel lock it holds on its PID file, never by the PID alone. A PID left in the file by a server that has ended SHALL neither keep the next one from starting nor have another process signaled.

#### Scenario: Its PID another process's
- **WHEN** the SMB service is stopped, its PID file names an unrelated process, and an administrator updates a share user and starts the service
- **THEN** the unrelated process runs on untouched, and the service starts and offers the shares
