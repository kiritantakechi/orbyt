# firmware/web-pages Specification

## Purpose

Defines the image's own pages in the web interface: one LuCI app for each software they drive, one order of state, operations and settings drawn in LuCI's widgets alone, Simplified Chinese for every string, each app's backend of fixed operations granted to a logged-in administrator alone, and confirmation before what cannot be undone.

## Requirements

### Requirement: LuCI's widgets alone
The image's own pages SHALL draw everything they show with LuCI's own widgets and markup: they MUST NOT carry a stylesheet, a style element or a style attribute of their own, so that every theme the image carries draws them as it draws LuCI's own pages.

#### Scenario: The pages' files
- **WHEN** the files of the image's own pages are searched for a stylesheet, a style element or a style attribute
- **THEN** none is found

### Requirement: One order on every page
Each of the image's own pages SHALL show its state first, then the operations it offers, then its settings, and SHALL keep its state current while it is open.

#### Scenario: The pages in a browser
- **WHEN** each page is opened in a browser, in the image's theme and in the stock theme, light and dark, at a desktop's width and at a phone's
- **THEN** it shows its state, its operations and its settings in that order, drawn as LuCI's own pages are, and its state follows a change made over SSH within ten seconds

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

### Requirement: Asked before what cannot be undone
An operation of the pages that reboots the router, upgrades it or erases a disk SHALL run only once the administrator confirmed it in the page. Cancelled, it MUST NOT run.

#### Scenario: Asked first
- **WHEN** a switch of slot, an upgrade or an erase is started in a page, and cancelled
- **THEN** the page asked for confirmation first, and nothing ran

### Requirement: A reboot followed
A page that reboots the router SHALL wait for it to go down and come back, at its address or, after an upgrade without the settings, at the image's own, and SHALL then load again. A router that does not go down within three minutes did not reboot: the page SHALL say so, and show what its tool said.

#### Scenario: A reboot that does not come
- **WHEN** an upgrade started from the page ends before the reboot
- **THEN** the page says that the router did not reboot, and shows the upgrade's messages

### Requirement: One LuCI app for each software
The image's own pages SHALL come as LuCI apps built as LuCI's own are: one package for each software they drive, `luci-app-<software>`, with that software's pages alone, and one, `luci-app-orbyt`, for Orbyt's own tools. Each app SHALL hold its own menu entries, access grant, backend, views and Simplified Chinese catalogue, each named after its software, and MUST NOT use another app's module, backend or grant.

#### Scenario: The apps in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** each app is named after one software, its menu entries, access grant, backend, views and catalogue carry that name, and none of its files names another app's module, backend or grant
