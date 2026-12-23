# Spec Delta

## ADDED Requirements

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
