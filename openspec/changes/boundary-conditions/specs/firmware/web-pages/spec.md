# Spec Delta

## ADDED Requirements

### Requirement: A state that calls for attention
A custom page SHALL show a state that needs the administrator's attention in the warning tone, never in the tone of a state that is well, and SHALL offer each action that applies to it.

#### Scenario: A data disk almost full
- **WHEN** an administrator opens the Data disk page while less than a twentieth of the mounted data disk is available
- **THEN** the page says that the disk is almost full, and shows both the summary and the usage bar in the warning tone

#### Scenario: A Pod that is partly up
- **WHEN** an administrator opens the Containers page while some containers of a Pod run and others have exited
- **THEN** the Pod is marked as degraded and can be started, stopped, or restarted
