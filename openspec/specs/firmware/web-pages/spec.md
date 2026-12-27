# firmware/web-pages Specification

## Purpose

Defines the image's own pages in the web interface: one LuCI app for each software they drive, the library the apps share, one order of state, operations and settings, drawn with LuCI's widgets and the library's one stylesheet, Simplified Chinese for every string, each app's backend of fixed operations granted to a logged-in administrator alone, confirmation before what cannot be undone, and what a page says when an operation fails or its state cannot be read.

## Requirements

### Requirement: One order on every page
Each of the image's own pages SHALL say its state first, in a sentence, with the operations on the whole beside it, then show each thing it drives with the operations on that thing, then its settings. It SHALL keep its state current while it is open, and its tools' messages folded until the reader opens them or an operation fails for a reason only they hold.

#### Scenario: The pages in a browser
- **WHEN** each page is opened in a browser, in the image's theme and in the stock theme, light and dark, at a desktop's width and at a phone's
- **THEN** it says its state, shows what it drives with the operations on each, and its settings in that order, and its state follows a change made over SSH within ten seconds

### Requirement: One stylesheet in the theme's colors
The image's own pages SHALL draw with LuCI's own widgets and markup, and one stylesheet of the apps' library, which a page's menu entry names, SHALL lay their parts out. It MUST take every color from variables that both LuCI's stock theme and the image's own set. A page MUST NOT carry a style of its own but a progress bar's width; the terminal's page names its emulator's stylesheet instead, which draws the terminal's cells alone.

#### Scenario: The pages' files
- **WHEN** the files of the image's own pages and of their library are searched for a stylesheet, a style element or a style attribute
- **THEN** none is found but the library's one stylesheet and a progress bar's width

#### Scenario: The menu's links
- **WHEN** the menu entries of the image's own pages are read
- **THEN** each names the library's stylesheet, but the terminal's, which names its emulator's

#### Scenario: Colors of both themes
- **WHEN** the stylesheet is compared with those of the image's theme and of LuCI's stock theme, as the router serves them
- **THEN** it names no color, and both themes set every variable it takes from outside

### Requirement: Simplified Chinese
Every string the image's own pages show SHALL have a Simplified Chinese translation in the image, in the catalogue of the package that holds the string, an app or the apps' library, shown when that is the web interface's language.

#### Scenario: Every string translated
- **WHEN** the strings of each app's views and menu entries, and those of the apps' library, are compared with the package's Simplified Chinese catalogue
- **THEN** each has a translation, and the router holds each package's catalogue

### Requirement: Fixed operations for a logged-in administrator
Each app's pages SHALL reach the router through the fixed operations of the app's own backend, of its own software's daemons, and the configurations of its own software alone, each granted to a logged-in administrator alone. They MUST NOT be granted a command to run or a file to write; the terminal's page alone reaches a shell, through its daemon's operations.

#### Scenario: Without a session
- **WHEN** each operation of each app's backend and daemons is called without a logged-in session
- **THEN** each is refused

#### Scenario: The grants
- **WHEN** the access each app is granted is read on the router
- **THEN** it names the operations of the app's own backend and of its software's daemons, and its software's configurations, and no command and no file to write

### Requirement: Asked before what cannot be undone
An operation of the pages that reboots the router, upgrades it or erases a disk SHALL run only once the administrator confirmed it in the page. Cancelled, it MUST NOT run.

#### Scenario: Asked first
- **WHEN** a switch of slot, an upgrade or an erase is started in a page, and cancelled
- **THEN** the page asked for confirmation first, and nothing ran

### Requirement: A failed operation says so
An operation started in a page that fails SHALL show in that page what failed and, where a command ran, what the command said, however it failed: the command itself, the call, or a router that no longer answers it.

#### Scenario: An operation that fails
- **WHEN** an operation whose command is missing on the router is started in a page, and one while rpcd is stopped
- **THEN** the page shows for each that it failed, with the command's message or the call's error

### Requirement: A page answers while a command runs
A command that a page's operation runs SHALL hold up nothing but that operation: the web interface SHALL answer every other call meanwhile, and calls for the same operation SHALL share one run of its command.

#### Scenario: A command that hangs
- **WHEN** the command behind the slots' page hangs, two pages ask for it and another page asks for its own state
- **THEN** the other page is answered, and the command runs once

### Requirement: A page whose state cannot be read
A page SHALL be drawn before its state is known. While it has not read any state yet and a reading fails, it SHALL say that the state cannot be read, and why, and SHALL keep trying; a state read before SHALL stay on the page.

#### Scenario: A first reading that fails
- **WHEN** a page is opened whose first readings of its state fail, and a later one succeeds
- **THEN** the page says that its state cannot be read, and then shows the state

### Requirement: A reboot followed
A page that reboots the router SHALL wait for it to go down and come back, at its address or, after an upgrade without the settings, at the image's own, and SHALL then load again. The router is back once it no longer knows the page's session; an answer that fails or is late says nothing of it. An upgrade that ended, or a router that answers on for three minutes after a switch, did not reboot: the page SHALL say so, and show what its tool said.

#### Scenario: A reboot that does not come
- **WHEN** an upgrade started from the page ends before the reboot
- **THEN** the page says that the router did not reboot, and shows the upgrade's messages

#### Scenario: A router busy, then back
- **WHEN** answers fail while the router works on what will reboot it, and it then no longer knows the page's session
- **THEN** the page goes on waiting for the reboot, and then loads again

### Requirement: One LuCI app for each software
The image's own pages SHALL come as LuCI apps built as LuCI's own are: one package for each software they drive, `luci-app-<software>`, with that software's pages alone, one, `luci-app-orbyt`, for Orbyt's own tools, and one, `luci-app-orbyt-proxy`, for the proxy's engine, whichever backend runs the proxy. Each app SHALL hold its own menu entries, access grant, backend, views and Simplified Chinese catalogue, each named after its software, and MUST NOT use another app's module, backend or grant.

#### Scenario: The apps in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** each app is named after one software, its menu entries, access grant, backend, views and catalogue carry that name, and none of its files names another app's module, backend or grant

### Requirement: One library for what the apps share
What more than one of the image's own apps needs SHALL be in one library package, `luci-lib-page`, as LuCI's own apps share `luci-lib-*`: a module for the views and one for the rpcd backends, with no page, backend or grant of its own. Each app SHALL depend on it, and draw its pages and answer their operations with it.

#### Scenario: The library in the feed
- **WHEN** the image's feed of LuCI apps is read
- **THEN** it holds one library with the two modules and their Simplified Chinese catalogue, and each app depends on it and uses both

### Requirement: A menu in one case
Every entry of the image's web interface menu, those of its own apps and those of the apps it takes from LuCI and its feeds, SHALL start with a capital letter, as LuCI's own do: a page named after its software, such as Tailscale, takes the name with a capital, and a page named after a daemon may take the name of what it does instead, as qosify's takes QoS.

#### Scenario: The menu's entries
- **WHEN** the menu entries the image installs are read
- **THEN** each title starts with a capital letter or a character that has no case

### Requirement: Every operation of the pages tested
Every operation an app's grant names SHALL have a system test that calls it as the app's pages call it, with a logged-in administrator's session.

#### Scenario: An operation no test calls
- **WHEN** the operations the apps' grants name are compared with the operations the tests call as a page does
- **THEN** each granted operation is called by a test
