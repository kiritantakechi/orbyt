# Spec Delta

## ADDED Requirements

### Requirement: One LuCI app for each software
The image's own pages SHALL come as LuCI apps built as LuCI's own are: one package for each software they drive, `luci-app-<software>`, with that software's pages alone, and one, `luci-app-orbyt`, for Orbyt's own tools. Each app SHALL hold its own menu entries, access grant, backend, views and Simplified Chinese catalogue, each named after its software, and MUST NOT use another app's module, backend or grant.

#### Scenario: The apps in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** each app is named after one software, its menu entries, access grant, backend, views and catalogue carry that name, and none of its files names another app's module, backend or grant

## MODIFIED Requirements

### Requirement: Simplified Chinese
Every string the image's own pages show SHALL have a Simplified Chinese translation in its app's catalogue in the image, shown when that is the web interface's language.

#### Scenario: Every string translated
- **WHEN** the strings of each app's views and menu entries are compared with the app's Simplified Chinese catalogue
- **THEN** each has a translation, and the router holds each app's catalogue

### Requirement: Fixed operations for a logged-in administrator
Each app's pages SHALL reach the router through the fixed operations of the app's own backend and the configurations of its own software alone, each granted to a logged-in administrator alone. They MUST NOT be granted a command to run or a file to write.

#### Scenario: Without a session
- **WHEN** each operation of each app's backend is called without a logged-in session
- **THEN** each is refused

#### Scenario: The grants
- **WHEN** the access each app is granted is read on the router
- **THEN** it names the app's own backend's operations and its software's configurations, and no command and no file to write
