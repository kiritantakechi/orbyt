# Spec Delta

## MODIFIED Requirements

### Requirement: LuCI's widgets alone
The image's own pages SHALL draw everything they show with LuCI's own widgets and markup: they MUST NOT carry a stylesheet, a style element or a style attribute of their own, so that every theme the image carries draws them as it draws LuCI's own pages. The terminal's page alone SHALL link its emulator's stylesheet, which draws the terminal's cells and nothing else.

#### Scenario: The pages' files
- **WHEN** the files of the image's own pages are searched for a stylesheet, a style element or a style attribute
- **THEN** none is found but the terminal page's link to its emulator's stylesheet

### Requirement: Fixed operations for a logged-in administrator
Each app's pages SHALL reach the router through the fixed operations of the app's own backend, of its own software's daemons, and the configurations of its own software alone, each granted to a logged-in administrator alone. They MUST NOT be granted a command to run or a file to write; the terminal's page alone reaches a shell, through its daemon's operations.

#### Scenario: Without a session
- **WHEN** each operation of each app's backend and daemons is called without a logged-in session
- **THEN** each is refused

#### Scenario: The grants
- **WHEN** the access each app is granted is read on the router
- **THEN** it names the operations of the app's own backend and of its software's daemons, and its software's configurations, and no command and no file to write
