# firmware/web-pages Specification

## Purpose

Defines the image's own pages in the web interface: one order of state, operations and settings drawn in LuCI's widgets alone, Simplified Chinese for every string, a backend of fixed operations granted to a logged-in administrator alone, and confirmation before what cannot be undone.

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
Every string the image's own pages show SHALL have a Simplified Chinese translation in the image, shown when that is the web interface's language.

#### Scenario: Every string translated
- **WHEN** the strings of the pages' views and menu entries are compared with the pages' Simplified Chinese catalogue
- **THEN** each has a translation, and the router holds the catalogue

### Requirement: Fixed operations for a logged-in administrator
The image's own pages SHALL reach the router through the fixed operations of their own backend and the configurations of their own services alone, each granted to a logged-in administrator alone. They MUST NOT be granted a command to run or a file to write.

#### Scenario: Without a session
- **WHEN** each of the backend's operations is called without a logged-in session
- **THEN** each is refused

#### Scenario: The grants
- **WHEN** the access the pages are granted is read on the router
- **THEN** it names the backend's operations and the pages' services' configurations, and no command and no file to write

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
