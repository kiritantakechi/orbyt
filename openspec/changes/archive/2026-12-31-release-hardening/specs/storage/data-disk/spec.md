# Spec Delta

## ADDED Requirements

### Requirement: Pruning leaves other snapshots alone
Pruning SHALL count and delete only snapshots of `containers` and `shares` named by the UTC time the snapshot command gives them, and SHALL leave everything else under `.snapshots` in place.

#### Scenario: A snapshot an administrator took under a name of their own
- **WHEN** an administrator keeps a snapshot under a name of their own beside more than 7 days of daily snapshots, and pruning runs
- **THEN** their snapshot stays, and the 7 most recent days of daily snapshots stay beside it

### Requirement: A starting proxy follows the data disk
A proxy backend that is still starting SHALL react to a mount or an unmount of the data disk as a running one does, and SHALL choose its state directory anew when the disk takes it away meanwhile.

#### Scenario: Data disk gone for a moment as the proxy starts
- **WHEN** the data disk drops out and remounts at once while the proxy backend starts
- **THEN** the backend ends up running with its state on the mounted data disk
