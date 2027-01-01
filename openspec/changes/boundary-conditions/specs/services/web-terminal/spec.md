# Spec Delta

## MODIFIED Requirements

### Requirement: The terminal in the web interface
LuCI SHALL expose the interactive web terminal page in the administrator menu with complete Simplified Chinese (`zh-cn`) translations. Each shell SHALL have the size of the terminal drawn for it, whether the page has just opened, returned to a shell after a reconnection, or started a shell after another ended.

#### Scenario: The pages
- **WHEN** an authenticated administrator navigates LuCI's menu in Simplified Chinese
- **THEN** the web terminal entry and view render with localized Simplified Chinese strings

#### Scenario: A shell after another
- **WHEN** a shell exits and an administrator opens a new terminal on the same page
- **THEN** the new shell's number of rows is the number that the page draws
