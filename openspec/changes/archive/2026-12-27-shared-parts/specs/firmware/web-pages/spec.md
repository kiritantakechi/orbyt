# Spec Delta

## ADDED Requirements

### Requirement: One library for what the apps share
What more than one of the image's own apps needs SHALL be in one library package, `luci-lib-page`, as LuCI's own apps share `luci-lib-*`: a module for the views and one for the rpcd backends, with no page, backend or grant of its own. Each app SHALL depend on it, and draw its pages and answer their operations with it.

#### Scenario: The library in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** it holds one library with the two modules and their Simplified Chinese catalogue, and each app depends on it and uses both

### Requirement: A failed operation says so
An operation started in a page that fails SHALL show in that page what failed and, where a command ran, what the command said, however it failed: the command itself, the call, or a router that no longer answers it.

#### Scenario: An operation that fails
- **WHEN** an operation whose command is missing on the router is started in a page, and one while rpcd is stopped
- **THEN** the page shows for each that it failed, with the command's message or the call's error

## MODIFIED Requirements

### Requirement: Simplified Chinese
Every string the image's own pages show SHALL have a Simplified Chinese translation in the image, in the catalogue of the package that holds the string, an app or the apps' library, shown when that is the web interface's language.

#### Scenario: Every string translated
- **WHEN** the strings of each app's views and menu entries, and those of the apps' library, are compared with the package's Simplified Chinese catalogue
- **THEN** each has a translation, and the router holds each package's catalogue
