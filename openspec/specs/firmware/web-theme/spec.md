# firmware/web-theme Specification

## Purpose
Defines how the web interface looks and behaves across devices: the image's own LuCI theme as the default, light and dark modes, phone-width use, coverage of every widget LuCI's applications use, LuCI's own icons and colors in the theme's style, and independence from anything outside the router.

## Requirements

### Requirement: The image's own theme on a fresh install
The image SHALL ship its own LuCI theme and use it as LuCI's theme on a fresh install. An administrator's choice of theme SHALL survive upgrades. LuCI's stock theme SHALL stay installed and selectable.

#### Scenario: Fresh install
- **WHEN** a freshly installed router's management interface is opened
- **THEN** the page is drawn by the image's theme

#### Scenario: An administrator's choice across an upgrade
- **WHEN** an administrator has chosen the stock theme and a configuration-preserving upgrade follows
- **THEN** LuCI still uses the stock theme

### Requirement: Light and dark
The theme SHALL follow the browser's light or dark preference, and SHALL let the user pin light or dark from every page; a pinned choice SHALL hold in that browser across pages and sessions. The dark mode SHALL be signalled the way LuCI's own modules read it, so that their pages turn dark with it.

#### Scenario: A browser that prefers dark
- **WHEN** a browser that prefers a dark color scheme opens a page, with nothing pinned
- **THEN** the page is dark, and LuCI's modules see dark mode

#### Scenario: Dark pinned in a light browser
- **WHEN** the user pins dark in a browser that prefers light, and opens another page
- **THEN** that page is dark too

### Requirement: Usable at phone width
At the width of a phone the theme SHALL keep every page usable: the menu SHALL open and close as a drawer, forms SHALL stack their labels over their fields, and only wide tables MAY scroll sideways, each within its own box, never the page.

#### Scenario: A page at phone width
- **WHEN** a page is opened in a browser 375 pixels wide
- **THEN** the menu is a drawer that opens and closes, and the page does not scroll sideways

### Requirement: Every widget styled
The theme SHALL style every widget LuCI's applications draw: every class that LuCI's stock theme styles SHALL be styled by it too, except where a reviewed list names a class with its reason.

#### Scenario: Compare with the stock theme
- **WHEN** the classes the stock theme's stylesheet styles are compared with the theme's
- **THEN** every class is styled by the theme or named in the reviewed list

### Requirement: A menu to find a page in
The theme SHALL show LuCI's menu in groups that fold: the group of the page shown is open, and any other is as the reader left it in that browser, closed at first. A filter over the menu SHALL show the pages whose name, or whose group's name, holds what is typed, and Enter SHALL open the first of them.

#### Scenario: A page found by its name
- **WHEN** part of a page's name is typed into the menu's filter, and Enter pressed
- **THEN** the menu shows that page and no other, and the page opens

#### Scenario: A group left open
- **WHEN** the reader opens another group than the page's own, and goes to a page of a third
- **THEN** the group is still open there

### Requirement: The overview in rows of cards
The theme SHALL draw LuCI's overview as rows of cards, whose first and last cards end at the page's edges and whose cards are of one height, at every width of the window and whichever sections the router has. The storage SHALL show the system's space and each disk once, and no filesystem that is in memory or stacked on another.

#### Scenario: Cards side by side
- **WHEN** the overview is opened at a desktop's width and at a phone's
- **THEN** every row reaches both edges of the page, its cards end at one height, and two cards share a row at the desktop's width alone

#### Scenario: The disks alone
- **WHEN** the overview is opened on a router with its data disk mounted, or without one
- **THEN** the storage shows the disk space, the temporary space and the data disk where there is one, and nothing else

### Requirement: Words and pairs whole
Wherever a table's columns stand side by side, the theme SHALL break the lines in its cells between words, in Chinese too, and a table wider than its card SHALL scroll in it. A value that LuCI or the image's own pages give in several items, a state, names with their values, SHALL break between the items, and within one only where a line has no room for it.

#### Scenario: Lines broken between words
- **WHEN** the overview and LuCI's pages of processes, routes and firewall rules are opened at a desktop's width and at a tablet's
- **THEN** no cell cuts a word but a process's command, which LuCI breaks itself, and every name is on the line where its value starts

### Requirement: LuCI's icons and colors in the theme's style
The theme SHALL draw the icons LuCI ships for its pages (devices, ports, signal strength, loading, the file browser) in an icon set of its own, and SHALL give LuCI's realtime graphs, firewall zone colors and the colors LuCI's views set inline for a state the theme's palette, in light and in dark. An icon SHALL keep what it tells: a device up or down, a port with or without link, a signal's strength. The theme SHALL do so without changing LuCI's views.

#### Scenario: Every icon has its glyph
- **WHEN** the icons LuCI installs on the router are compared with the icons the theme draws
- **THEN** each has a glyph of the theme's own, and the theme names no icon LuCI no longer ships

#### Scenario: A device up and one down
- **WHEN** a page shows a device that is up and one that is down, in light or in dark
- **THEN** both icons are the theme's glyphs, the first in the accent color and the second faint

#### Scenario: A realtime graph
- **WHEN** a realtime graph is shown in light or in dark
- **THEN** its box, grid and labels take the mode's colors, and each line has the series color its legend shows

### Requirement: Nothing from outside the router
The theme MUST NOT load anything from outside the router: no font, stylesheet, script or image from another host.

#### Scenario: The theme's files
- **WHEN** the theme's files are searched for references that load something from another host
- **THEN** none is found

#### Scenario: The login page
- **WHEN** the login page the router serves, and the stylesheet it links, are searched the same way
- **THEN** none is found

### Requirement: Orbyt's mark
The web interface SHALL carry Orbyt's mark: at the head of every page, on the login page, and as the browser's icon for the router's pages, in the colors of the light or dark mode, loaded from the router itself.

#### Scenario: The mark on the pages
- **WHEN** the login page and a page after logging in are served
- **THEN** both show the mark, and both name the theme's own icon as the page's icon

### Requirement: Every page of the menu drawn in a browser
Every page that LuCI's menu shows a logged-in administrator SHALL draw in the image's theme without a script error, and SHALL be no wider than the window, with every button within its card and with its whole label, at a desktop's width in light and at a phone's width in dark.

#### Scenario: Every page of the menu in a browser
- **WHEN** each page the menu shows is opened in a browser at 1280 pixels in light and at 375 pixels in dark
- **THEN** each draws its view, raises no script error, is no wider than the window and cuts no button
